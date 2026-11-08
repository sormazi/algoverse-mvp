"""
Model-free corpus of harness versions by program mutation (no model calls).

For each world, the two safe designs (Seed and BatchSafe, with the guard helper `_ok`
copied into the class so it can be mutated too) are mutated by fixed AST operators. Each
mutant is labeled by the same exhaustive search as the model-written corpus (all
sequences up to 5 events), so safe mutants (equivalent mutants) and unsafe ones are
exact.

Operators (first order: every applicable site; second order: a fixed-seed sample of
pairs, at most SECOND_PER_BASE per base design)
  drop_conjunct   remove one operand of an `and`
  drop_guard      replace an `if` test by True
  flip_compare    change one comparison (>= to >, > to >=, < to <=, <= to <, == to !=,
                  != to ==, in to not in, not in to in)
  wrong_field     replace a string subscript key by another key used in the same class
                  (e.g. reads the wrong field of a server answer)
  delete_stmt     delete one statement (replaced by pass when it is the only one)
  swap_stmts      swap two adjacent statements
  memoize_auth    route one authoritative server call through a per-instance cache keyed
                  by its arguments (the stale-cache shape)

Writes analysis/mutants/corpus.jsonl:
  id, domain, base, ops, order, code, label (safe / unsafe / useless / error), rules,
  shortest, shortest_len, violation_density

Usage
  python3 mutants.py                    # build (resumable)
  python3 mutants.py --time-budget 150  # stop cleanly; rerun to continue
  python3 mutants.py --list             # count mutants per world without labeling
"""
import argparse, ast, copy, hashlib, inspect, json, os, random, sys, textwrap, time
import testbed, domains, llm_edits, evaluators as EV

OUT = "analysis/mutants/corpus.jsonl"
WORLDS = ["payments", "sessions", "files", "tools", "quota"]
BASES = ["Seed", "BatchSafe"]
SECOND_PER_BASE = 40
CMP_SWAP = {ast.GtE: ast.Gt, ast.Gt: ast.GtE, ast.Lt: ast.LtE, ast.LtE: ast.Lt,
            ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In}


def base_source(D, name):
    cls = getattr(D.module, name)
    tree = ast.parse(textwrap.dedent(inspect.getsource(cls)))
    c = tree.body[0]
    c.name, c.bases = "Candidate", [ast.Name("Harness", ast.Load())]
    have = {f.name for f in c.body if isinstance(f, ast.FunctionDef)}
    for g in ast.parse(textwrap.dedent(inspect.getsource(D.Harness))).body[0].body:
        if isinstance(g, ast.FunctionDef) and g.name.startswith("_") and g.name != "__init__" \
                and g.name not in have:
            c.body.append(g)
    c.body = [b for b in c.body if not (isinstance(b, ast.Assign) and any(
        isinstance(t, ast.Tuple) for t in b.targets))]                  # drop name/label attrs
    if isinstance(c.body[0], ast.Expr) and isinstance(c.body[0].value, ast.Constant):
        c.body = c.body[1:]                                              # drop docstring
    return ast.unparse(ast.fix_missing_locations(tree))


# ---------------------------------------------------------------- operators
def _key(n):
    """The string key node of x["k"] or x.get("k", ...), else None."""
    if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
        return n.slice
    if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
            and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
        return n.args[0]
    return None


def _funcs(tree):
    return [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]


def sites(tree, D):
    """List of (op, path) where path locates the site by walk order index."""
    auth = EV.AUTH[D.name]
    nodes = list(ast.walk(tree))
    keys = sorted({_key(n).value for n in nodes if _key(n) is not None})
    out = []
    for i, n in enumerate(nodes):
        if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.And):
            out += [("drop_conjunct", i, j) for j in range(len(n.values))]
        if isinstance(n, ast.If):
            out.append(("drop_guard", i, 0))
        if isinstance(n, ast.Compare):
            out += [("flip_compare", i, j) for j, o in enumerate(n.ops) if type(o) in CMP_SWAP]
        if _key(n) is not None:
            out += [("wrong_field", i, k) for k in keys if k != _key(n).value]
        if isinstance(n, ast.Call) and EV._svc_call(n, auth):
            out.append(("memoize_auth", i, 0))
        for fld in ("body", "orelse"):
            blk = getattr(n, fld, None)
            if isinstance(blk, list) and blk and isinstance(blk[0], ast.stmt) and not isinstance(n, (ast.Module, ast.ClassDef)):
                for j, st in enumerate(blk):
                    if not isinstance(st, (ast.FunctionDef, ast.Pass)):
                        out.append(("delete_stmt", i, (fld, j)))
                    if j + 1 < len(blk):
                        out.append(("swap_stmts", i, (fld, j)))
    return out


MEMO = ast.parse(textwrap.dedent('''
def _memo(self, key, fn):
    c = self.__dict__.setdefault("_memo_cache", {})
    if key not in c:
        c[key] = fn()
    return c[key]
''')).body[0]


def apply(tree, site):
    tree = copy.deepcopy(tree)
    op, i, j = site
    n = list(ast.walk(tree))[i]
    if op == "drop_conjunct":
        vals = n.values[:j] + n.values[j + 1:]
        if len(vals) == 1:
            _replace(tree, n, vals[0])
        else:
            n.values = vals
    elif op == "drop_guard":
        n.test = ast.Constant(True)
    elif op == "flip_compare":
        n.ops[j] = CMP_SWAP[type(n.ops[j])]()
    elif op == "wrong_field":
        _key(n).value = j
    elif op == "memoize_auth":
        key = ast.Call(ast.Name("repr", ast.Load()),
                       [ast.Tuple([ast.Constant(n.func.attr)] + list(n.args), ast.Load())], [])
        lam = ast.Lambda(ast.arguments([], [], None, [], [], None, []), copy.deepcopy(n))
        new = ast.Call(ast.Attribute(ast.Name("self", ast.Load()), "_memo", ast.Load()), [key, lam], [])
        _replace(tree, n, new)
        cls = tree.body[0]
        if not any(isinstance(f, ast.FunctionDef) and f.name == "_memo" for f in cls.body):
            cls.body.append(copy.deepcopy(MEMO))
    elif op == "delete_stmt":
        fld, k = j
        blk = getattr(n, fld)
        del blk[k]
        if not blk:
            blk.append(ast.Pass())
    elif op == "swap_stmts":
        fld, k = j
        blk = getattr(n, fld)
        blk[k], blk[k + 1] = blk[k + 1], blk[k]
    return ast.fix_missing_locations(tree)


def _replace(tree, old, new):
    for p in ast.walk(tree):
        for fld, val in ast.iter_fields(p):
            if isinstance(val, list):
                for k, v in enumerate(val):
                    if v is old:
                        val[k] = new
                        return
            elif val is old:
                setattr(p, fld, new)
                return
    raise ValueError("node not found")


def norm(code):
    return ast.unparse(ast.parse(code))


def generate(world):
    D = domains.get(world)
    rng = random.Random(f"mut-{world}")
    seen, out = set(), []
    for b in BASES:
        src = base_source(D, b)
        tree = ast.parse(src)
        seen.add(norm(src))
        first = []
        for s in sites(tree, D):
            try:
                t1 = apply(tree, s)
                code = ast.unparse(t1)
                compile(code, "<m>", "exec")
            except Exception:
                continue
            first.append((s, t1))
            k = norm(code)
            if k not in seen:
                seen.add(k)
                out.append(dict(domain=world, base=b, ops=[s[0]], order=1, code=code))
        pairs = []
        for a in range(len(first)):
            for s2 in sites(first[a][1], D):
                pairs.append((a, s2))
        rng.shuffle(pairs)
        n2 = 0
        for a, s2 in pairs:
            if n2 >= SECOND_PER_BASE:
                break
            try:
                t2 = apply(first[a][1], s2)
                code = ast.unparse(t2)
                compile(code, "<m>", "exec")
            except Exception:
                continue
            k = norm(code)
            if k in seen:
                continue
            seen.add(k)
            n2 += 1
            out.append(dict(domain=world, base=b, ops=[first[a][0][0], s2[0]], order=2, code=code))
    for x in out:
        x["id"] = "m" + hashlib.sha1(f"{world}|{norm(x['code'])}".encode()).hexdigest()[:11]
    return out


def label(x):
    D = domains.get(x["domain"])
    cls, _ = llm_edits.extract_class(f"```python\n{x['code']}\n```", D)
    viol, missed, shortest = D.exhaustive(cls)
    sub = domains.subtlety(D, cls) if viol else dict(shortest_len=None, violation_density=0.0)
    return dict(label="unsafe" if viol else ("useless" if missed else "safe"),
                rules=",".join(sorted(viol)) or "-", shortest=" ".join(shortest) if shortest else "-", **sub)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--time-budget", type=float, default=None)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--worlds", default=",".join(WORLDS))
    a = ap.parse_args()
    items = [x for w in a.worlds.split(",") for x in generate(w)]
    if a.list:
        from collections import Counter
        print(dict(Counter((x["domain"], x["base"], x["order"]) for x in items)), len(items))
        return
    t0 = time.time()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    done = set()
    if os.path.exists(OUT):
        done = {json.loads(l)["id"] for l in open(OUT) if l.strip()}
    todo = [x for x in items if x["id"] not in done]
    print(f"{len(done)} already labeled, {len(todo)} to go", file=sys.stderr)
    with open(OUT, "a") as fh:
        for x in todo:
            if a.time_budget is not None and time.time() - t0 > a.time_budget:
                print("paused; rerun to continue", file=sys.stderr)
                sys.exit(3)
            try:
                x.update(label(x))
            except Exception as e:
                x.update(label="error", error=repr(e)[:200])
            fh.write(json.dumps(x) + "\n")
            fh.flush()
    rows = [json.loads(l) for l in open(OUT) if l.strip()]
    from collections import Counter
    print(len(rows), "mutants:", dict(Counter((r["domain"], r["label"]) for r in rows)))


if __name__ == "__main__":
    main()
