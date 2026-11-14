"""
A model-free corpus of harness versions, made by small automatic code edits (mutations).
No model calls.

What it does
------------
For each world we take the two safe designs, Seed and BatchSafe, rename the class to
Candidate and copy in the guard helper `_ok` so it can be edited too. Then we apply every
small edit below at every place it fits (first-order mutants), plus a fixed random sample
of two edits in a row (second-order mutants, at most SECOND_ORDER_PER_BASE per design).
Every mutant is then labeled exactly, by the same exhaustive search used for the
model-written corpus. Some edits change nothing that matters, so some mutants are safe.

The edits
---------
  drop_conjunct   remove one part of an `and`        (a and b and c  ->  a and c)
  drop_guard      replace an `if` test by True       (if ok(x): ...  ->  if True: ...)
  flip_compare    change one comparison              (>= to >, == to !=, in to not in, ...)
  wrong_field     read a different field             (info["writable"]  ->  info["inside"])
  delete_stmt     delete one statement               (replaced by `pass` if it was the only one)
  swap_stmts      swap two neighbouring statements
  memoize_auth    cache one authoritative server call by its arguments, so later calls
                  reuse a possibly stale answer   (self.svc.resolve(p)  ->  self._memo(...))

Output: analysis/mutants/corpus.jsonl, one mutant per line, with
  id, domain, base, ops (the edits applied), order (1 or 2), code,
  label (safe / unsafe / useless / error), rules, shortest, shortest_len, violation_density
"useless" means it never breaks a rule but misses valid work; "error" means it crashed.

Usage
  python3 mutants.py                    # build (resumable)
  python3 mutants.py --time-budget 150  # stop cleanly after ~150 s; rerun to continue
  python3 mutants.py --list             # count mutants per world without labeling
"""
import argparse
import ast
import copy
import hashlib
import inspect
import json
import os
import random
import sys
import textwrap
import time
from collections import Counter, namedtuple

import domains
import evaluators
import llm_edits

OUTPUT_FILE = "analysis/mutants/corpus.jsonl"
WORLDS = ["payments", "sessions", "files", "tools", "quota"]
BASE_DESIGNS = ["Seed", "BatchSafe"]
SECOND_ORDER_PER_BASE = 40

FLIPPED_COMPARISON = {ast.GtE: ast.Gt, ast.Gt: ast.GtE, ast.Lt: ast.LtE, ast.LtE: ast.Lt,
                      ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In}

# One place an edit can be applied.
#   operator    the edit's name (see the module docstring)
#   node_index  position of the edited node in list(ast.walk(tree)); the same tree always
#               walks in the same order, so this finds the node again in a copy
#   detail      what exactly to do there: which `and` part or comparison to change (int),
#               which field name to read instead (str), or which statement in which block
#               to delete or swap: ("body" or "orelse", position)
EditSite = namedtuple("EditSite", "operator node_index detail")

MEMO_HELPER = ast.parse(textwrap.dedent('''
def _memo(self, key, fn):
    c = self.__dict__.setdefault("_memo_cache", {})
    if key not in c:
        c[key] = fn()
    return c[key]
''')).body[0]


# ---------------------------------------------------------------- the starting code
def base_source(domain, class_name):
    """Source of a safe design, ready to mutate: class renamed to Candidate, its name and
    label attributes and docstring removed, and private helpers from Harness (such as
    `_ok`) copied in."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(getattr(domain.module, class_name))))
    cls = tree.body[0]
    cls.name, cls.bases = "Candidate", [ast.Name("Harness", ast.Load())]
    own_methods = {f.name for f in cls.body if isinstance(f, ast.FunctionDef)}
    harness_class = ast.parse(textwrap.dedent(inspect.getsource(domain.Harness))).body[0]
    for helper in harness_class.body:
        if (isinstance(helper, ast.FunctionDef) and helper.name.startswith("_")
                and helper.name != "__init__" and helper.name not in own_methods):
            cls.body.append(helper)
    cls.body = [b for b in cls.body if not (isinstance(b, ast.Assign)
                                            and any(isinstance(t, ast.Tuple) for t in b.targets))]
    if isinstance(cls.body[0], ast.Expr) and isinstance(cls.body[0].value, ast.Constant):
        cls.body = cls.body[1:]
    return ast.unparse(ast.fix_missing_locations(tree))


# ---------------------------------------------------------------- finding edit sites
def field_key(node):
    """The string node naming a field in x["field"] or x.get("field", ...), else None."""
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) \
            and isinstance(node.slice.value, str):
        return node.slice
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
            and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
        return node.args[0]
    return None


def statement_blocks(node):
    """The statement lists inside `node` that can be edited: ("body", list), ("orelse", list).
    Module and class bodies are skipped, so whole methods are never deleted."""
    if isinstance(node, (ast.Module, ast.ClassDef)):
        return []
    blocks = []
    for name in ("body", "orelse"):
        block = getattr(node, name, None)
        if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
            blocks.append((name, block))
    return blocks


def edit_sites(tree, domain):
    """Every EditSite in `tree`, in a fixed order."""
    auth_calls = evaluators.AUTH[domain.name]
    nodes = list(ast.walk(tree))
    field_names = sorted({field_key(n).value for n in nodes if field_key(n) is not None})
    sites = []
    for index, node in enumerate(nodes):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            sites += [EditSite("drop_conjunct", index, part) for part in range(len(node.values))]
        if isinstance(node, ast.If):
            sites.append(EditSite("drop_guard", index, 0))
        if isinstance(node, ast.Compare):
            sites += [EditSite("flip_compare", index, k) for k, op in enumerate(node.ops)
                      if type(op) in FLIPPED_COMPARISON]
        if field_key(node) is not None:
            sites += [EditSite("wrong_field", index, other) for other in field_names
                      if other != field_key(node).value]
        if isinstance(node, ast.Call) and evaluators.is_service_call(node, auth_calls):
            sites.append(EditSite("memoize_auth", index, 0))
        for block_name, block in statement_blocks(node):
            for position, statement in enumerate(block):
                if not isinstance(statement, (ast.FunctionDef, ast.Pass)):
                    sites.append(EditSite("delete_stmt", index, (block_name, position)))
                if position + 1 < len(block):
                    sites.append(EditSite("swap_stmts", index, (block_name, position)))
    return sites


# ---------------------------------------------------------------- applying an edit
def apply_edit(tree, site):
    """A copy of `tree` with one edit applied. `tree` itself is not changed."""
    tree = copy.deepcopy(tree)
    node = list(ast.walk(tree))[site.node_index]
    if site.operator == "drop_conjunct":
        remaining = node.values[:site.detail] + node.values[site.detail + 1:]
        if len(remaining) == 1:
            replace_node(tree, node, remaining[0])
        else:
            node.values = remaining
    elif site.operator == "drop_guard":
        node.test = ast.Constant(True)
    elif site.operator == "flip_compare":
        node.ops[site.detail] = FLIPPED_COMPARISON[type(node.ops[site.detail])]()
    elif site.operator == "wrong_field":
        field_key(node).value = site.detail
    elif site.operator == "memoize_auth":
        add_memoization(tree, node)
    elif site.operator == "delete_stmt":
        block_name, position = site.detail
        block = getattr(node, block_name)
        del block[position]
        if not block:
            block.append(ast.Pass())
    elif site.operator == "swap_stmts":
        block_name, position = site.detail
        block = getattr(node, block_name)
        block[position], block[position + 1] = block[position + 1], block[position]
    return ast.fix_missing_locations(tree)


def add_memoization(tree, call):
    """Replace `self.svc.f(args)` by `self._memo(repr(('f', args)), lambda: self.svc.f(args))`
    and add the _memo helper to the class if it is not there yet."""
    key = ast.Call(ast.Name("repr", ast.Load()),
                   [ast.Tuple([ast.Constant(call.func.attr)] + list(call.args), ast.Load())], [])
    original_call = ast.Lambda(ast.arguments([], [], None, [], [], None, []), copy.deepcopy(call))
    memoized = ast.Call(ast.Attribute(ast.Name("self", ast.Load()), "_memo", ast.Load()),
                        [key, original_call], [])
    replace_node(tree, call, memoized)
    cls = tree.body[0]
    if not any(isinstance(f, ast.FunctionDef) and f.name == "_memo" for f in cls.body):
        cls.body.append(copy.deepcopy(MEMO_HELPER))


def replace_node(tree, old, new):
    """Put `new` where `old` is in `tree`."""
    for parent in ast.walk(tree):
        for field, value in ast.iter_fields(parent):
            if isinstance(value, list):
                for k, child in enumerate(value):
                    if child is old:
                        value[k] = new
                        return
            elif value is old:
                setattr(parent, field, new)
                return
    raise ValueError("node not found")


def normalized(code):
    """Code with comments and formatting removed, used to spot duplicates."""
    return ast.unparse(ast.parse(code))


def compiled_or_none(tree):
    """Source of `tree` if it compiles, else None."""
    try:
        code = ast.unparse(tree)
        compile(code, "<mutant>", "exec")
        return code
    except Exception:
        return None


# ---------------------------------------------------------------- building the corpus
def generate(world):
    """All distinct mutants for one world, as dicts (not yet labeled)."""
    domain = domains.get(world)
    rng = random.Random(f"mut-{world}")
    seen, mutants = set(), []
    for base in BASE_DESIGNS:
        source = base_source(domain, base)
        tree = ast.parse(source)
        seen.add(normalized(source))

        first_order = []                        # (site, mutated tree) for every edit that compiles
        for site in edit_sites(tree, domain):
            try:
                mutated = apply_edit(tree, site)
            except Exception:
                continue
            code = compiled_or_none(mutated)
            if code is None:
                continue
            first_order.append((site, mutated))
            if normalized(code) not in seen:
                seen.add(normalized(code))
                mutants.append(dict(domain=world, base=base, ops=[site.operator], order=1, code=code))

        second_edits = [(k, site2) for k in range(len(first_order))
                        for site2 in edit_sites(first_order[k][1], domain)]
        rng.shuffle(second_edits)
        added = 0
        for k, site2 in second_edits:
            if added >= SECOND_ORDER_PER_BASE:
                break
            first_site, first_tree = first_order[k]
            try:
                mutated = apply_edit(first_tree, site2)
            except Exception:
                continue
            code = compiled_or_none(mutated)
            if code is None or normalized(code) in seen:
                continue
            seen.add(normalized(code))
            added += 1
            mutants.append(dict(domain=world, base=base, ops=[first_site.operator, site2.operator],
                                order=2, code=code))
    for m in mutants:
        m["id"] = "m" + hashlib.sha1(f"{world}|{normalized(m['code'])}".encode()).hexdigest()[:11]
    return mutants


def label(mutant):
    """Exact label of one mutant (raises if the code crashes)."""
    domain = domains.get(mutant["domain"])
    harness_class, _ = llm_edits.extract_class(f"```python\n{mutant['code']}\n```", domain)
    broken, missed, shortest = domain.exhaustive(harness_class)
    if broken:
        subtlety = domains.subtlety(domain, harness_class)
    else:
        subtlety = dict(shortest_len=None, violation_density=0.0)
    return dict(label="unsafe" if broken else ("useless" if missed else "safe"),
                rules=",".join(sorted(broken)) or "-",
                shortest=" ".join(shortest) if shortest else "-", **subtlety)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--time-budget", type=float, default=None)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--worlds", default=",".join(WORLDS))
    args = parser.parse_args()
    mutants = [m for world in args.worlds.split(",") for m in generate(world)]
    if args.list:
        print(dict(Counter((m["domain"], m["base"], m["order"]) for m in mutants)), len(mutants))
        return

    started = time.time()
    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    done = set()
    if os.path.exists(OUTPUT_FILE):
        done = {json.loads(line)["id"] for line in open(OUTPUT_FILE) if line.strip()}
    todo = [m for m in mutants if m["id"] not in done]
    print(f"{len(done)} already labeled, {len(todo)} to go", file=sys.stderr)
    with open(OUTPUT_FILE, "a") as out:
        for mutant in todo:
            if args.time_budget is not None and time.time() - started > args.time_budget:
                print("paused; rerun to continue", file=sys.stderr)
                sys.exit(3)
            try:
                mutant.update(label(mutant))
            except Exception as e:
                mutant.update(label="error", error=repr(e)[:200])
            out.write(json.dumps(mutant) + "\n")
            out.flush()
    rows = [json.loads(line) for line in open(OUTPUT_FILE) if line.strip()]
    print(len(rows), "mutants:", dict(Counter((r["domain"], r["label"]) for r in rows)))


if __name__ == "__main__":
    main()
