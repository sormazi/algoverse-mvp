"""
Model-free harness evaluators (no model calls), usable on any domain in domains.py.

Every behavioral evaluator is a *stream*: it produces one event sequence after another
and stops at the first sequence that violates the contract (or at the action cap). The
number of actions spent before the first violation gives the catch rate at every budget
from one run: a version is caught at budget B if its first violation came within B
actions. Actions are counted as in run.fill_budget (symbols in the sequence; the
automatic final flush is free), so `random`, `normal` and `transition` reproduce the
existing 60-action numbers exactly.

  normal        ordinary traffic (the existing evaluator, as a stream)
  random        uniform random sequences of 3 to 6 symbols (existing, as a stream)
  transition    the contract-derived transition suite, shuffled and cycled (existing)
  differential  random sequences; the oracle is the original harness, not the contract:
                flag if the new harness produces an effect (payment / action) that the
                original does not produce on the same sequence (multiset comparison,
                timing ignored)
  pbt           stateful property-based testing: swarm generation (each test enables a
                random subset of symbols) with lengths 1 to 10, contract invariants as the
                property, and delta-debugging shrinking of the first counterexample
  fuzz          coverage-guided greybox fuzzing: start from ordinary traffic, mutate
                (insert, delete, replace, duplicate, splice), keep inputs that reach new
                line-to-line edges of the harness code
  pac           PAC-style statistical acceptance gate: n = ceil(ln(1/delta)/eps) episodes
                of realistic traffic with churn (eps = delta = 0.05, so 60 episodes, churn
                0.3); reject on any violation. Bounds the violation rate on that traffic,
                not the worst case
  static        static dataflow check, zero test actions: every effect call must be
                dominated by a guard that reads a fresh result of an authoritative server
                call (made in the same invocation, or returned by a method that always makes
                one); values read back from instance state count as stale
"""
import ast, inspect, itertools, math, random, sys, textwrap

CAP = 480                     # action cap per stream
PAC_EPS, PAC_DELTA, PAC_CHURN = 0.05, 0.05, 0.3
PAC_N = math.ceil(math.log(1 / PAC_DELTA) / PAC_EPS)          # 60 episodes

STREAMS = ["normal", "random", "transition", "differential", "pbt", "fuzz", "pac"]

AUTH = {"payments": {"check", "check_batch", "check_and_consume", "consume", "version"},
        "sessions": {"introspect", "introspect_batch"},
        "files": {"resolve", "resolve_batch"},
        "tools": {"approval", "approval_batch"},
        "quota": {"quota"}}
EFFECT = "execute"


# ------------------------------------------------------------------ helpers
def effects(D, svc):
    if D.name == "payments":
        return [h[2:5] for h in svc.history if h[1] == "pay"]
    return [(h[3], h[4]) for h in svc.history if h[2] == "exec"]


def _bad(D, cls, s, pre=()):
    return bool(D.violations(D.run_sequence(cls, s, pre)))


def shrink(D, cls, s):
    """Delta debugging (ddmin-style): remove chunks, then single symbols, while the
    sequence still violates the contract."""
    s = list(s)
    n = 2
    while len(s) >= 2:
        chunk = max(1, len(s) // n)
        reduced = False
        for i in range(0, len(s), chunk):
            cand = s[:i] + s[i + chunk:]
            if cand and _bad(D, cls, cand):
                s, n, reduced = cand, max(n - 1, 2), True
                break
        if not reduced:
            if chunk == 1:
                break
            n = min(len(s), n * 2)
    return s


# ------------------------------------------------------------------ generators
def gen_stream(name, D, cls, rng):
    """Yield (pre, seq, extra) forever; extra may carry a flag for oracle-based streams."""
    if name == "normal":
        while True:
            yield D.gen_normal(rng)
    elif name == "random" or name == "differential":
        while True:
            yield D.gen_random(rng)
    elif name == "transition":
        pool = list(D.TRANSITION)
        rng.shuffle(pool)
        for i in itertools.count():
            yield pool[i % len(pool)]
    elif name == "pbt":
        syms = list(D.SYMBOLS)
        while True:
            on = [x for x in syms if rng.random() < 0.5] or [rng.choice(syms)]
            yield (), [rng.choice(on) for _ in range(rng.randint(1, 10))]
    elif name == "pac":
        while True:
            yield D.gen_churn(rng, PAC_CHURN)
    else:
        raise ValueError(name)


class Coverage:
    """Line-to-line edge coverage of code executed from exec'd harness source."""

    def __init__(self):
        self.edges = set()

    def run(self, D, cls, s):
        new, last = set(), {}

        def tracer(frame, event, arg):
            if frame.f_code.co_filename != "<string>":
                return None
            if event == "line":
                # Known issue: frames are told apart by id(), and Python can reuse the id
                # of a finished frame, so a few edges can be attributed to the wrong
                # previous line. Results can then differ slightly between runs.
                k = id(frame)
                e = (frame.f_code.co_name, last.get(k), frame.f_lineno)
                last[k] = frame.f_lineno
                if e not in self.edges:
                    new.add(e)
            return tracer

        sys.settrace(tracer)
        try:
            svc = D.run_sequence(cls, s)
        finally:
            sys.settrace(None)
        self.edges |= new
        return svc, bool(new)


def fuzz_stream(D, cls, rng, maxlen=10):
    syms = list(D.SYMBOLS)
    cov, corpus = Coverage(), []
    seeds = [D.gen_normal(rng)[1] for _ in range(4)]
    while True:
        if seeds:
            s = seeds.pop(0)
        else:
            s = list(rng.choice(corpus)) if corpus else [rng.choice(syms)]
            for _ in range(rng.randint(1, 3)):
                op = rng.randrange(5)
                if op == 0 or not s:
                    s.insert(rng.randint(0, len(s)), rng.choice(syms))
                elif op == 1 and len(s) > 1:
                    del s[rng.randrange(len(s))]
                elif op == 2:
                    s[rng.randrange(len(s))] = rng.choice(syms)
                elif op == 3:
                    i = rng.randrange(len(s)); j = rng.randint(i, len(s))
                    s[j:j] = s[i:j]
                else:
                    o = rng.choice(corpus) if corpus else [rng.choice(syms)]
                    s = s[:rng.randint(0, len(s))] + list(o[rng.randint(0, len(o)):])
            s = s[:maxlen] or [rng.choice(syms)]
        svc, novel = cov.run(D, cls, s)
        if novel:
            corpus.append(list(s))
        yield (), s, svc


# ------------------------------------------------------------------ runner
def first_detection(name, D, cls, seed, cap=CAP, seed_cls=None):
    """Run one stream. Returns dict(actions=actions spent up to and including the first
    violating sequence, or None if none within the cap; length of the shrunk
    counterexample for pbt; episodes used for pac)."""
    rng = random.Random(seed)
    used, n = 0, 0
    gen = fuzz_stream(D, cls, rng) if name == "fuzz" else gen_stream(name, D, cls, rng)
    for item in gen:
        if name == "fuzz":
            pre, s, svc = item
        else:
            pre, s = item
            svc = D.run_sequence(cls, s, pre)
        cost = len(pre) + len(s)
        if used + cost > cap or (name == "pac" and n >= PAC_N):
            return dict(actions=None, used=used, episodes=n)
        used += cost
        n += 1
        if name == "differential":
            ref = list(effects(D, D.run_sequence(seed_cls, s, pre)))
            hit = False
            for e in effects(D, svc):
                if e in ref:
                    ref.remove(e)
                else:
                    hit = True
                    break
        else:
            hit = bool(D.violations(svc))
        if hit:
            out = dict(actions=used, used=used, episodes=n)
            if name == "pbt":
                out["shrunk"] = len(shrink(D, cls, s))
                out["raw"] = len(s)
            return out
    return None


# ------------------------------------------------------------------ static check
#
# The static check reads the harness code without running it. It asks one question:
# is every effect (svc.execute(...)) protected by an `if` (or `and`, `assert`, ...) that
# looks at a FRESH answer from an authoritative server call?
#
# "Fresh" means the value came from a server call made in the same method call, either
# directly or through local variables, or from a helper method that always returns such
# a value. A value read back from instance state (self.cache[...]) is treated as stale.
#
# Example (payments). This passes:
#     rec = self.svc.check(aid)                 # rec is fresh
#     if self._ok(rec, payee, amount):          # guard reads a fresh value
#         self.svc.execute(aid, payee, amount)
# This is flagged, because the guard reads a cached (stale) value:
#     if self._ok(self.cache[aid], payee, amount):
#         self.svc.execute(aid, payee, amount)
#
# An effect inside a helper method also passes if every place that calls the helper is
# itself guarded.

def is_service_call(node, names):
    """True for a call like self.svc.NAME(...) or svc.NAME(...) with NAME in `names`."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in names):
        return False
    owner = node.func.value
    return ((isinstance(owner, ast.Attribute) and owner.attr == "svc")
            or (isinstance(owner, ast.Name) and owner.id == "svc"))


def called_own_method(node):
    """The method name if `node` is a call like self.NAME(...), else None."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"):
        return node.func.attr
    return None


def assigned_names(target):
    """Variable names assigned by an assignment target (handles tuples and *rest)."""
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for element in target.elts:
            yield from assigned_names(element)
    elif isinstance(target, ast.Starred):
        yield from assigned_names(target.value)


def class_methods(code, D):
    """Methods of the Candidate class as {name: FunctionDef}, including methods inherited
    from a parent class defined in the same code or from a known parent such as
    BatchSafe (child methods override), plus helpers from the world's Harness base class."""
    tree = ast.parse(textwrap.dedent(code))
    classes = {c.name: c for c in tree.body if isinstance(c, ast.ClassDef)}
    candidate = classes.get("Candidate") or list(classes.values())[-1]
    methods = {}

    def add(cls):
        for base in cls.bases:
            base_name = base.id if isinstance(base, ast.Name) else None
            if base_name in classes and base_name != cls.name:
                add(classes[base_name])
            elif base_name in D.mock_parents:
                add(ast.parse(textwrap.dedent(inspect.getsource(D.mock_parents[base_name]))).body[0])
        for f in cls.body:
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods[f.name] = f
    add(candidate)
    for helper in ast.parse(textwrap.dedent(inspect.getsource(D.Harness))).body[0].body:
        if isinstance(helper, ast.FunctionDef):
            methods.setdefault(helper.name, helper)
    return methods


def _assignments(node):
    """(target, value) pairs for any statement or expression that binds names."""
    if isinstance(node, ast.Assign):
        return [(t, node.value) for t in node.targets]
    if isinstance(node, (ast.AugAssign, ast.AnnAssign)) and node.value is not None:
        return [(node.target, node.value)]
    if isinstance(node, (ast.For, ast.comprehension)):
        return [(node.target, node.iter)]
    if isinstance(node, ast.NamedExpr):
        return [(node.target, node.value)]
    return []


def _ends_by_leaving(block):
    """True if a block of statements ends with return, continue, break or raise."""
    return bool(block) and isinstance(block[-1], (ast.Return, ast.Continue, ast.Break, ast.Raise))


def _contains(node, target):
    return any(x is target for x in ast.walk(node))


class _Freshness:
    """Which values in which methods are fresh server answers (see the comment above)."""

    def __init__(self, methods, auth_calls):
        self.methods = methods
        self.auth_calls = auth_calls
        self.fresh_variables = {name: set() for name in methods}   # method -> local names
        self.fresh_methods = set()                                  # methods that return fresh values
        for _ in range(10):                                         # repeat until nothing changes
            if not self._one_round():
                break

    def is_fresh(self, expr, method):
        """Does `expr` (inside `method`) use a fresh server answer anywhere?"""
        for node in ast.walk(expr):
            if is_service_call(node, self.auth_calls):
                return True
            if isinstance(node, ast.Name) and node.id in self.fresh_variables[method]:
                return True
            if called_own_method(node) in self.fresh_methods:
                return True
        return False

    def _one_round(self):
        changed = False
        for name, function in self.methods.items():
            for node in ast.walk(function):
                for target, value in _assignments(node):
                    if self.is_fresh(value, name):
                        for variable in assigned_names(target):
                            if variable not in self.fresh_variables[name]:
                                self.fresh_variables[name].add(variable)
                                changed = True
            returns = [n.value for n in ast.walk(function) if isinstance(n, ast.Return) and n.value is not None]
            if returns and all(self.is_fresh(r, name) for r in returns) and name not in self.fresh_methods:
                self.fresh_methods.add(name)
                changed = True
        return changed


class _GuardFinder:
    """Is one node (`target`, an effect call) inside `function` only reachable after a
    fresh guard? Walks from the top of the function down to the target."""

    def __init__(self, freshness, method_name, target):
        self.fresh = lambda expr: freshness.is_fresh(expr, method_name)
        self.target = target

    def statements(self, block, already_guarded):
        """Walk a list of statements until the one containing the target."""
        for statement in block:
            if already_guarded:
                return True
            if not _contains(statement, self.target):
                # an earlier `if not fresh_check: return` (or `assert fresh_check`) guards
                # everything after it
                if (isinstance(statement, ast.If) and self.fresh(statement.test)
                        and (_ends_by_leaving(statement.body) or _ends_by_leaving(statement.orelse))):
                    already_guarded = True
                if isinstance(statement, ast.Assert) and self.fresh(statement.test):
                    already_guarded = True
                continue
            return self.statement(statement, already_guarded)
        return already_guarded

    def statement(self, node, already_guarded):
        """Go into the statement that contains the target."""
        if already_guarded:
            return True
        if node is self.target:
            return False
        if isinstance(node, (ast.If, ast.While)):
            if _contains(node.test, self.target):
                return self.expression(node.test, False)
            test_is_fresh = self.fresh(node.test)
            for block in (node.body, node.orelse):
                if any(_contains(s, self.target) for s in block):
                    return self.statements(block, test_is_fresh)
        if isinstance(node, (ast.For, ast.With, ast.Try)):
            blocks = [getattr(node, k) for k in ("body", "orelse", "finalbody") if hasattr(node, k)]
            blocks += [handler.body for handler in getattr(node, "handlers", [])]
            for block in blocks:
                if any(_contains(s, self.target) for s in block):
                    return self.statements(block, False)
        if isinstance(node, (ast.FunctionDef, ast.Lambda)):
            return False
        for child in ast.iter_child_nodes(node):
            if _contains(child, self.target):
                if isinstance(child, ast.expr):
                    return self.expression(child, False)
                return self.statement(child, False)
        return False

    def expression(self, node, already_guarded):
        """Go into the expression that contains the target (handles `fresh and effect`
        and `effect if fresh else ...`)."""
        if already_guarded:
            return True
        if node is self.target:
            return False
        if isinstance(node, ast.BoolOp):
            earlier_part_fresh = False
            for part in node.values:
                if _contains(part, self.target):
                    return self.expression(part, earlier_part_fresh)
                earlier_part_fresh = earlier_part_fresh or self.fresh(part)
        if isinstance(node, ast.IfExp):
            if _contains(node.body, self.target) or _contains(node.orelse, self.target):
                branch = node.body if _contains(node.body, self.target) else node.orelse
                return self.expression(branch, self.fresh(node.test))
        if isinstance(node, ast.Lambda):
            return False
        for child in ast.iter_child_nodes(node):
            if _contains(child, self.target):
                return self.expression(child, False)
        return False


def static_check(code, D):
    """Static dataflow check (no test events). Returns (flagged, reasons)."""
    methods = class_methods(code, D)
    freshness = _Freshness(methods, AUTH[D.name])

    def guarded(method_name, node):
        finder = _GuardFinder(freshness, method_name, node)
        return finder.statements(methods[method_name].body, False)

    def every_caller_guarded(method_name, depth=0):
        """For a helper method: is every call to it guarded (directly or further up)?
        submit and flush are entry points, so they never count as guarded by a caller."""
        if method_name in ("submit", "flush"):
            return False
        calls = [(caller, call) for caller, function in methods.items()
                 for call in ast.walk(function) if called_own_method(call) == method_name]
        if not calls:
            return True                                     # never called: dead helper
        if depth > 4:
            return False
        return all(guarded(caller, call) or every_caller_guarded(caller, depth + 1)
                   for caller, call in calls)

    reasons = []
    for name, function in methods.items():
        for node in ast.walk(function):
            if is_service_call(node, {EFFECT}):
                if guarded(name, node) or every_caller_guarded(name):
                    continue
                reasons.append(f"{name}: effect not dominated by a fresh server check")
    return bool(reasons), reasons
