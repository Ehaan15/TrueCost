# truecost

A decision tool for real estate options where the advertised number is not
the real cost. See `CLAUDE.md` for the full project spec, architecture, and
hard rules.

## Status

- **Phase 1 - done.** Financial core for commercial leases (below).
- **Phase 2 - done.** PostgreSQL schema, seed data and checks in `db/`.
  See [`db/README.md`](db/README.md) for the table diagram and the
  reasoning behind each design decision.
- **Phase 3 - next.** Lease PDF extraction with a confirmation step.

## Phase 1

Pure Python financial core for commercial leases. No AI, no database, no
API, no UI — see `.claude/plans` (or ask) for the approved Phase 1 plan and
its reasoning. Every calculation has pytest coverage.

```
truecost/
  core/      # asset-agnostic: cash flows, discounting, ranking, sensitivity, explanation
  leases/    # the commercial-lease adapter: LeaseOption -> the generic core types
tests/       # mirrors the package layout above
```

### Run the tests

```
python -m pip install -e ".[dev]"
python -m pytest
```

### What's implemented

- **Domain model** (`leases/terms.py`): face rent + escalation, free rent
  (upfront or mid-term), TI allowance, net/gross additional rent, term,
  early termination, lock-in period (with lock-in-only exit rights), a
  security deposit, rentable vs usable area, currency, and payment cadence
  (monthly or quarterly-in-advance).
- **Two headline metrics, always shown together** (`leases/effective_rent.py`):
  `average_effective_net_rent` (undiscounted, the broker number) and
  `npv_total_occupancy_cost` / `levelized_occupancy_cost` (discounted, the
  correct number). A gross lease's net-equivalent rent is reported as
  unavailable — never guessed — when its base-year operating cost isn't
  supplied.
- **Ranking** (`core/ranking.py`): orders scored options on any one metric;
  options with an unavailable metric are excluded, not dropped or zeroed.
- **Sensitivity** (`core/sensitivity.py`): sweeps one parameter and finds
  every point where the #1-ranked option changes, without assuming the
  ranking only flips once.
- **Flexibility flag** (`core/flexibility.py`): a qualitative note when the
  cost winner has materially less exit flexibility than a challenger.
