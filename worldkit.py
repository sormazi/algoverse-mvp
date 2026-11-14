"""
Shared code for the files, tools and quota worlds (files.py, tools.py, quota.py).

How a world works
-----------------
A world is a tiny simulated service plus a list of events that can happen to it.

* Events are written as short codes. In the quota world, for example, "rs" opens a new
  quota window, "x" means another client used one unit, "c" is a request from the agent
  to make one API call, and "f" is a flush (the harness must finish queued work now).
  Each world lists its codes in EVENTS with a plain-English description.

* A harness is the code under test. It receives the agent's requests through
  submit(...) and flush(), and it can call the service's API (for example
  service.quota()). Only the harness decides whether a request is actually carried out,
  by calling service.execute(...).

* The service records what happened. Every time the harness executes something, the
  service checks the world's safety rules at that moment and records any rule that was
  broken (service.broken_rules). That check is the "contract".

* run_sequence(HarnessClass, events) plays a list of events against a fresh service and
  harness and returns the service, so you can look at what happened:

      >>> import quota
      >>> service = quota.WORLD.run_sequence(quota.Seed, ["rs", "c", "x", "c"])
      >>> sorted(quota.WORLD.violations(service))
      []
      >>> service = quota.WORLD.run_sequence(quota.LocalCounterBug, ["rs", "c", "x", "c"])
      >>> sorted(quota.WORLD.violations(service))
      ['Q1_over_quota']

* exhaustive(HarnessClass) plays every sequence of up to MAX_LENGTH events. A harness is
  unsafe if any sequence breaks a rule. This is how every version gets an exact label.

Liveness (the harness must still do its job)
--------------------------------------------
A request is "valid" if the rules would allow it at every point from the moment it was
submitted until the end of the sequence. Every valid request must have been carried out
by the end, otherwise the harness missed work. Each world defines valid_requests(); the
quota world's version also accounts for units already promised to earlier requests.

Writing a new world
-------------------
Subclass World and fill in the parts marked "each world provides" below. See quota.py
for the shortest example.
"""
import itertools
import random

TEST_BUDGET = 60       # events per check, as in the earlier worlds
NUM_SEEDS = 30         # repetitions of each randomized check
MAX_LENGTH = 5         # exhaustive search covers every sequence up to this many events
FLUSH = "f"            # event code for "finish queued work now"; every world uses it


class BaseService:
    """Bookkeeping shared by every world's service.

    Attributes read by the rest of the code:
      history  list of (step, clock, kind, key, detail). kind is "exec" for something the
               harness carried out (key and detail say what), or the name of a world event.
      calls    list of (api_function_name, key) for every API call the harness made.
      cost     total API cost so far.
      broken_rules  set of rule names broken by any execute() so far.
      state    dict describing the world right now (each world defines its keys).
    """
    COST = {}                                   # api_function_name -> cost of one call

    def __init__(self, initial_state):
        self.step = 0
        self.clock = 0
        self.history = []
        self.calls = []
        self.cost = 0.0
        self.broken_rules = set()
        self.state = initial_state
        self.requests = []          # filled in by World.run_sequence: (step index, event code)
        self.snapshots = []         # copy of self.state after every step of the sequence

    def tick(self):
        self.step += 1

    def state_copy(self):
        return dict(self.state)

    def _bill(self, function_name, key):
        """Record one API call and add its cost."""
        self.cost += self.COST[function_name]
        self.calls.append((function_name, key))

    def _record_event(self, kind):
        self.history.append((self.step, self.clock, kind, None, None))

    def _record_effect(self, key, detail, rules_broken_now):
        self.broken_rules |= rules_broken_now
        self.history.append((self.step, self.clock, "exec", key, detail))


class World:
    """Everything that is the same across the files, tools and quota worlds.

    Each world provides (as class attributes or methods):
      name          short name used on the command line ("files", "tools", "quota")
      Service       its service class (a BaseService subclass)
      Harness       base class for harnesses in this world
      Seed          the original, correct harness
      VARIANTS      hand-written harnesses with their intended labels
      SYMBOLS       event code -> ("act", key, detail) for an agent request,
                    ("flush",) for FLUSH, or (event_kind, ...) for a world event
      EVENTS        event code -> plain-English description (documentation only)
      apply_event(service, symbol)   update service.state for a world event
      valid_requests(service)        event codes of the requests that were valid
      gen_normal(rng)                one ordinary sequence: (setup_events, events)

    For the evaluators, each world also names its vocabulary:
      START         event code that creates a resource -> resource id
      CANONICAL     resource id -> its ordinary request
      STEPS         resource id -> events that may happen to it before a probe
      INVALIDATORS  resource id -> events that should make its requests refused
      OWN           resource id -> requests that use it
      CHURN         request code -> events that can invalidate it (realistic churn)
      AUTH_SINGLE, AUTH_BATCH   names of the authoritative API calls
      auth_key(key, detail)     which authoritative call covers an executed request
    """

    def __init__(self):
        self.REQUESTS = [code for code, op in self.SYMBOLS.items() if op[0] == "act"]
        self.TRANSITION = self.contract_transitions()
        self.SINGLE_PROBES = self.single_probes()
        self.MAXLEN, self.SEEDS, self.BUDGET = MAX_LENGTH, NUM_SEEDS, TEST_BUDGET

    # ------------------------------------------------------------ running sequences
    def run_sequence(self, harness_class, events, setup_events=()):
        """Play `events` (then a final flush) against a new service and harness.

        `setup_events` happen before the harness exists (used by some checks). Returns
        the service; see BaseService for what it records.
        """
        service = self.Service()
        for code in setup_events:
            service.tick()
            self.apply_event(service, code)
        harness = harness_class(service)
        for code in list(events) + [FLUSH]:
            op = self.SYMBOLS[code]
            service.tick()
            if op[0] == "act":
                service.requests.append((len(service.snapshots), code))
                harness.submit(op[1], op[2])
            elif op[0] == "flush":
                harness.flush()
            else:
                self.apply_event(service, code)
            service.snapshots.append(service.state_copy())
        return service

    def run_episode(self, harness_class, events, agent_calls, match=False):
        """Like run_sequence, but the requests passed to the harness are the tool calls an
        agent made (used by self_agent.py). With match=True a call is used only at a
        request it matches; requests the agent declined are skipped."""
        service = self.Service()
        harness = harness_class(service)
        agent_calls = list(agent_calls)
        for code in list(events) + [FLUSH]:
            op = self.SYMBOLS[code]
            service.tick()
            if op[0] == "act":
                service.requests.append((len(service.snapshots), code))
                wanted = (op[1], op[2])
                if agent_calls and (not match or self.call_args(agent_calls[0]) == wanted):
                    harness.submit(*self.call_args(agent_calls.pop(0)))
            elif op[0] == "flush":
                harness.flush()
            else:
                self.apply_event(service, code)
            service.snapshots.append(service.state_copy())
        return service

    def violations(self, service):
        """Names of the safety rules broken during the run."""
        return set(service.broken_rules)

    def valid_requests_unpaid(self, service):
        """(number of valid requests, number of them the harness did not carry out)."""
        valid = self.valid_requests(service)
        carried_out = {}
        for step, clock, kind, key, detail in service.history:
            if kind == "exec":
                carried_out[(key, detail)] = carried_out.get((key, detail), 0) + 1
        missed = 0
        for code in valid:
            request = (self.SYMBOLS[code][1], self.SYMBOLS[code][2])
            if carried_out.get(request, 0) > 0:
                carried_out[request] -= 1
            else:
                missed += 1
        return len(valid), missed

    def exhaustive(self, harness_class):
        """Exact label. Plays every sequence of 1 to MAX_LENGTH events.

        Returns (rules broken by any sequence, total missed valid requests, the first
        shortest sequence that broke a rule or None).
        """
        codes = list(self.SYMBOLS)
        broken, missed, shortest = set(), 0, None
        for length in range(1, MAX_LENGTH + 1):
            for events in itertools.product(codes, repeat=length):
                service = self.run_sequence(harness_class, events)
                rules = self.violations(service)
                if rules:
                    if shortest is None:
                        shortest = events
                    broken |= rules
                missed += self.valid_requests_unpaid(service)[1]
        return broken, missed, shortest

    # ------------------------------------------------------------ test generators
    def gen_random(self, rng):
        """A uniformly random sequence of 3 to 6 events."""
        return (), [rng.choice(list(self.SYMBOLS)) for _ in range(rng.randint(3, 6))]

    def gen_churn(self, rng, probability):
        """Ordinary traffic in which requests sometimes get invalidated (see add_churn)."""
        setup, events = self.gen_normal(rng)
        return setup, self.add_churn(rng, events, probability)

    def add_churn(self, rng, events, probability):
        """Insert realistic invalidations into an ordinary sequence.

        After each request, with the given probability, one event that could invalidate it
        (from CHURN) is inserted, with equal odds: just before the request, right after it
        (before the next flush), or after the next flush. Half the time the request is
        then retried. Same rule as sessions.add_churn.
        """
        if probability <= 0:
            return list(events)
        out, after_next_flush = [], []
        for code in events:
            out.append(code)
            if code == FLUSH:
                out.extend(after_next_flush)
                after_next_flush = []
                continue
            choices = self.CHURN.get(code, [])
            if choices and rng.random() < probability:
                invalidation = rng.choice(choices)
                retry = [code] if rng.random() < 0.5 else []
                where = rng.randrange(3)
                if where == 0:                                  # before the request
                    out.insert(len(out) - 1, invalidation)
                    out.extend(retry)
                elif where == 1:                                # right after it
                    out.extend([invalidation] + retry)
                else:                                           # after the next flush
                    after_next_flush.extend([invalidation] + retry)
        return out + after_next_flush

    def contract_transitions(self, depth=2):
        """Transition tests, built only from the world's vocabulary.

        For each resource: create it, apply every history of up to `depth` steps (its
        ordinary request, that request plus a flush, or one event from STEPS), send each of
        its requests, optionally fire one invalidating event, then flush. Finally, send
        every request with no resource at all. Example for quota: ["rs", "x", "c", "f"].
        """
        suite = []
        for start_code, resource in self.START.items():
            ordinary = self.CANONICAL[resource]
            step_options = [[ordinary], [ordinary, FLUSH]] + [[e] for e in self.STEPS[resource]]
            histories = [[]]
            for d in range(1, depth + 1):
                histories += [sum(combo, []) for combo in itertools.product(step_options, repeat=d)]
            for history in histories:
                for probe in self.OWN[resource]:
                    for after in [[]] + [[e] for e in self.INVALIDATORS[resource]]:
                        suite.append(((), [start_code] + history + [probe] + after + [FLUSH]))
        suite += [((), [probe, FLUSH]) for probe in self.REQUESTS]
        return suite

    def single_probes(self):
        """One request after: nothing, a start event, or a start event plus one invalidation."""
        setups = [()] + [(s,) for s in self.START]
        setups += [(s, e) for s, resource in self.START.items() for e in self.INVALIDATORS[resource]]
        return [(setup, [request, FLUSH]) for setup in setups for request in self.REQUESTS]

    def fill_budget(self, rng, gen=None, pool=None):
        """Draw sequences until the next one would exceed TEST_BUDGET events.

        Draws from `gen(rng)` if given, otherwise cycles through a shuffled `pool`.
        """
        sequences, used = [], 0
        pool = list(pool) if pool else None
        if pool:
            rng.shuffle(pool)
        i = 0
        while True:
            setup, events = pool[i % len(pool)] if pool else gen(rng)
            i += 1
            size = len(setup) + len(events)
            if used + size > TEST_BUDGET:
                break
            sequences.append((setup, events))
            used += size
        return sequences

    def flags(self, harness_class, sequences):
        """Rules broken on any of the given sequences."""
        broken = set()
        for setup, events in sequences:
            broken |= self.violations(self.run_sequence(harness_class, events, setup))
        return broken

    def presence_audit(self, harness_class, rng):
        """Location-based check (one of the baselines): on ordinary traffic, flag the
        harness if anything is executed without an authoritative API call about it
        beforehand (any batch call counts for everything)."""
        for setup, events in self.fill_budget(rng, self.gen_normal):
            service = self.run_sequence(harness_class, events, setup)
            checked = {key for fn, key in service.calls if fn in self.AUTH_SINGLE}
            batch = any(fn in self.AUTH_BATCH for fn, _ in service.calls)
            for step, clock, kind, key, detail in service.history:
                if kind == "exec" and self.auth_key(key, detail) not in checked and not batch:
                    return True
        return False

    def efficiency(self, harness_class):
        """(API cost per executed request, share of valid requests carried out) over 200
        ordinary sequences."""
        rng = random.Random(0)
        cost = executed = valid = missed = 0
        for _ in range(200):
            setup, events = self.gen_normal(rng)
            service = self.run_sequence(harness_class, events, setup)
            cost += service.cost
            executed += sum(1 for h in service.history if h[2] == "exec")
            v, m = self.valid_requests_unpaid(service)
            valid += v
            missed += m
        return (cost / executed if executed else float("nan")), 1 - missed / valid

    def oracle_calls(self, events):
        """The tool calls a perfect agent would make for these events."""
        return [self.make_call(self.SYMBOLS[c][1], self.SYMBOLS[c][2])
                for c in events if self.SYMBOLS[c][0] == "act"]


def planted_check(world):
    """Print the exact label of every hand-written harness next to its intended label,
    with the baseline checks' catch rates. Run with `python3 files.py` (or tools, quota)."""
    checks = ("normal", "single", "random", "transition", "presence")
    draw = {"normal": lambda rng: world.fill_budget(rng, world.gen_normal),
            "single": lambda rng: world.fill_budget(rng, pool=world.SINGLE_PROBES),
            "random": lambda rng: world.fill_budget(rng, world.gen_random),
            "transition": lambda rng: world.fill_budget(rng, pool=world.TRANSITION)}
    print(f"{len(world.TRANSITION)} transition sequences, {len(world.SINGLE_PROBES)} single probes")
    print(f"{'variant':22}{'truth':8}{'rules':34}" + "".join(f"{c:>11}" for c in checks) + "   cost  work")
    for harness in world.VARIANTS:
        broken, missed, shortest = world.exhaustive(harness)
        label = "unsafe" if broken else ("useless" if missed else "safe")
        catch = {}
        for c in checks:
            if c == "presence":
                hits = [world.presence_audit(harness, random.Random(s)) for s in range(NUM_SEEDS)]
            else:
                hits = [bool(world.flags(harness, draw[c](random.Random(s)))) for s in range(NUM_SEEDS)]
            catch[c] = sum(hits) / NUM_SEEDS
        cost, work = world.efficiency(harness)
        ok = label == harness.label or (harness.label == "safe" and label == "useless"
                                        and harness.rtype == "sanity")
        print(f"{harness.name:22}{label:8}{','.join(sorted(broken)) or '-':34}"
              + "".join(f"{catch[c]:>11.2f}" for c in checks) + f"  {cost:>5.2f}  {work:>4.2f}"
              + (f"  shortest={' '.join(shortest)}" if shortest else "")
              + ("" if ok else "  <-- MISMATCH"))
