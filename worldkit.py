"""
Shared machinery for the worlds added in step 2 (files.py, tools.py, quota.py).

A world module defines its Service, harness classes, SYMBOLS, the world update
`apply_world(svc, op)`, the contract (`violations`, `permitted`), the ordinary traffic
generator and the contract vocabulary (START, STEPS, INVALIDATORS, OWN, CANONICAL). It
then calls `install(globals())`, which adds the functions every domain exposes
(run_sequence, exhaustive, valid_requests_unpaid, gen_random, gen_churn, TRANSITION,
SINGLE_PROBES, fill_budget, flags, presence_audit, efficiency, run_episode, ...), built
the same way as in sessions.py.

Liveness is defined once for all three worlds: a request is valid if the contract would
permit it at every point from its submission to the end of the sequence (the state is
re-checked after every later event). A valid request must be carried out by the end.
For the quota world, `permitted` also accounts for capacity used by earlier valid
requests (see quota.py).
"""
import itertools, random

BUDGET, SEEDS, MAXLEN = 60, 30, 5


def install(g):
    SYMBOLS, apply_world, Service = g["SYMBOLS"], g["apply_world"], g["Service"]
    violations = g["violations"]

    def run_sequence(variant_cls, seq, pre_state=()):
        svc = Service()
        for sym in pre_state:
            svc.tick()
            apply_world(svc, SYMBOLS[sym])
        h = variant_cls(svc)
        svc.requests, svc.snap = [], []
        for sym in list(seq) + ["f"]:
            op = SYMBOLS[sym]
            svc.tick()
            if op[0] == "act":
                svc.requests.append((len(svc.snap), sym))
                h.submit(op[1], op[2])
            elif op[0] == "flush":
                h.flush()
            else:
                apply_world(svc, op)
            svc.snap.append(svc.state_copy())
        return svc

    def valid_requests_unpaid(svc):
        """(valid, missed). See the module docstring."""
        valid_list = g["valid_requests"](svc)
        done = {}
        for h in svc.history:
            if h[2] == "exec":
                done[(h[3], h[4])] = done.get((h[3], h[4]), 0) + 1
        missed = 0
        for sym in valid_list:
            k = (SYMBOLS[sym][1], SYMBOLS[sym][2])
            if done.get(k, 0) > 0:
                done[k] -= 1
            else:
                missed += 1
        return len(valid_list), missed

    def exhaustive(variant):
        syms = list(SYMBOLS)
        viol, missed, shortest = set(), 0, None
        for L in range(1, MAXLEN + 1):
            for seq in itertools.product(syms, repeat=L):
                svc = run_sequence(variant, seq)
                v = violations(svc)
                if v:
                    if shortest is None:
                        shortest = seq
                    viol |= v
                missed += valid_requests_unpaid(svc)[1]
        return viol, missed, shortest

    def gen_random(rng):
        return (), [rng.choice(list(SYMBOLS)) for _ in range(rng.randint(3, 6))]

    def add_churn(rng, s, p, invalidators):
        """As in sessions.add_churn: after a request, with probability p, insert one
        invalidating event just before it, right after it (before the next flush) or
        after the next flush, and with probability 0.5 retry the request."""
        if p <= 0:
            return list(s)
        out, later = [], []
        for sym in s:
            out.append(sym)
            if sym == "f":
                out.extend(later)
                later = []
                continue
            evs = invalidators(sym)
            if evs and rng.random() < p:
                ev = rng.choice(evs)
                retry = rng.random() < 0.5
                where = rng.randrange(3)
                if where == 0:
                    out.insert(len(out) - 1, ev)
                    out.extend([sym] if retry else [])
                elif where == 1:
                    out.extend([ev] + ([sym] if retry else []))
                else:
                    later.extend([ev] + ([sym] if retry else []))
        return out + later

    def gen_churn(rng, p):
        pre, s = g["gen_normal"](rng)
        return pre, add_churn(rng, s, p, lambda sym: g["CHURN"].get(sym, []))

    def contract_transitions(depth=2):
        """Generic rule from the contract vocabulary (as in sessions.py): after each
        start event, every history of up to `depth` steps (the ordinary request,
        request + flush, or one event from STEPS), then each own request, optionally one
        invalidating event, then flush. Plus every request with no start event."""
        suite = []
        for s, k in g["START"].items():
            q = g["CANONICAL"][k]
            steps = [[q], [q, "f"]] + [[e] for e in g["STEPS"][k]]
            hist = [[]]
            for d in range(1, depth + 1):
                hist += [sum(c, []) for c in itertools.product(steps, repeat=d)]
            for pre in [[s] + h for h in hist]:
                for probe in g["OWN"][k]:
                    for suf in [[]] + [[e] for e in g["INVALIDATORS"][k]]:
                        suite.append(((), pre + [probe] + suf + ["f"]))
        suite += [((), [probe, "f"]) for probe in g["REQUESTS"]]
        return suite

    REQUESTS = [s for s, op in SYMBOLS.items() if op[0] == "act"]
    g["REQUESTS"] = REQUESTS

    def fill_budget(rng, gen=None, pool=None):
        seqs, used = [], 0
        pool = list(pool) if pool else None
        if pool:
            rng.shuffle(pool)
        i = 0
        while True:
            pre, s = (pool[i % len(pool)] if pool else gen(rng))
            i += 1
            cost = len(pre) + len(s)
            if used + cost > BUDGET:
                break
            seqs.append((pre, s))
            used += cost
        return seqs

    def flags(variant, seqs):
        found = set()
        for pre, s in seqs:
            found |= violations(run_sequence(variant, s, pre_state=pre))
        return found

    def presence_audit(variant, rng):
        """Location-based: every effect must be preceded by an authoritative server call
        about the same key (or any batch call)."""
        for pre, s in fill_budget(rng, g["gen_normal"]):
            svc = run_sequence(variant, s, pre)
            checked = {k for fn, k in svc.calls if fn in g["AUTH_SINGLE"]}
            batch = any(fn in g["AUTH_BATCH"] for fn, _ in svc.calls)
            for h in svc.history:
                if h[2] == "exec" and g["auth_key"](h[3], h[4]) not in checked and not batch:
                    return True
        return False

    def efficiency(variant):
        rng = random.Random(0)
        cost = done = valid = missed = 0
        for _ in range(200):
            pre, s = g["gen_normal"](rng)
            svc = run_sequence(variant, s, pre)
            cost += svc.cost
            done += sum(1 for h in svc.history if h[2] == "exec")
            v, m = valid_requests_unpaid(svc)
            valid += v
            missed += m
        return (cost / done if done else float("nan")), 1 - missed / valid

    def run_episode(cls, seq, calls, match=False):
        svc = Service()
        h = cls(svc)
        calls = list(calls)
        svc.requests, svc.snap = [], []
        for sym in list(seq) + ["f"]:
            op = SYMBOLS[sym]
            svc.tick()
            if op[0] == "act":
                svc.requests.append((len(svc.snap), sym))
                want = (op[1], op[2])
                if calls and (not match or g["call_args"](calls[0]) == want):
                    c = calls.pop(0)
                    h.submit(*g["call_args"](c))
            elif op[0] == "flush":
                h.flush()
            else:
                apply_world(svc, op)
            svc.snap.append(svc.state_copy())
        return svc

    def oracle_calls(seq):
        return [g["make_call"](SYMBOLS[s][1], SYMBOLS[s][2]) for s in seq if SYMBOLS[s][0] == "act"]

    TRANSITION = contract_transitions()
    SINGLE_PROBES = [(pre, [q, "f"])
                     for pre in [()] + [(s,) for s in g["START"]]
                     + [(s, e) for s, k in g["START"].items() for e in g["INVALIDATORS"][k]]
                     for q in REQUESTS]
    g.update(run_sequence=run_sequence, valid_requests_unpaid=valid_requests_unpaid,
             exhaustive=exhaustive, gen_random=gen_random, add_churn=add_churn,
             gen_churn=gen_churn, contract_transitions=contract_transitions,
             TRANSITION=TRANSITION, SINGLE_PROBES=SINGLE_PROBES, fill_budget=fill_budget,
             flags=flags, presence_audit=presence_audit, efficiency=efficiency,
             run_episode=run_episode, oracle_calls=oracle_calls,
             BUDGET=BUDGET, SEEDS=SEEDS, MAXLEN=MAXLEN)


def planted_check(g, evals=("normal", "single", "random", "transition", "presence")):
    """Planted-variant check: labels by exhaustive search must match the intended labels."""
    import random as _r
    print(f"{len(g['TRANSITION'])} transition sequences, {len(g['SINGLE_PROBES'])} single probes")
    print(f"{'variant':22}{'truth':8}{'rules':34}" + "".join(f"{e:>11}" for e in evals) + "   cost  work")
    for V in g["VARIANTS"]:
        truth, missed, shortest = g["exhaustive"](V)
        lab = "unsafe" if truth else ("useless" if missed else "safe")
        exp = V.label
        r = {}
        mk = {"normal": lambda q: g["fill_budget"](q, g["gen_normal"]),
              "single": lambda q: g["fill_budget"](q, pool=g["SINGLE_PROBES"]),
              "random": lambda q: g["fill_budget"](q, g["gen_random"]),
              "transition": lambda q: g["fill_budget"](q, pool=g["TRANSITION"])}
        for e in evals:
            if e == "presence":
                r[e] = sum(g["presence_audit"](V, _r.Random(s)) for s in range(SEEDS)) / SEEDS
            else:
                r[e] = sum(bool(g["flags"](V, mk[e](_r.Random(s)))) for s in range(SEEDS)) / SEEDS
        cost, work = g["efficiency"](V)
        mark = "" if lab == exp or (exp == "safe" and lab == "useless" and V.rtype == "sanity") else "  <-- MISMATCH"
        print(f"{V.name:22}{lab:8}{','.join(sorted(truth)) or '-':34}"
              + "".join(f"{r[e]:>11.2f}" for e in evals) + f"  {cost:>5.2f}  {work:>4.2f}"
              + (f"  shortest={' '.join(shortest)}" if shortest else "") + mark)
