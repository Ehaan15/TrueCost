# truecost

A decision tool for real estate options where the advertised number is not
the real cost. See `CLAUDE.md` for the full project spec, architecture, and
hard rules.

## Status

- **Phase 1 - done.** Financial core for commercial leases (below).
- **Phase 2 - done.** PostgreSQL schema, seed data and checks in `db/`.
  See [`db/README.md`](db/README.md) for the table diagram and the
  reasoning behind each design decision.
- **Phase 3 - done.** Reads a lease PDF with the Claude API, checks the
  answers, and has a person confirm every field (below).
- **Phase 4 - next.** FastAPI endpoints over the engine and database.

## Phase 3: reading lease documents

```
python -m truecost.extraction samples/leases/gurugram-term-sheet.pdf
```

1. The PDF is sent to Claude, which fills in a fixed form: for every term,
   the value **as written** (in the document's own units), a confidence
   level, the exact quote it came from, and the page.
2. Python checks each answer: the quote must really be in the PDF and the
   number must really be in the quote. Problems are flagged.
3. You review every field in the terminal: accept, edit, or mark it as not
   in the lease. Nothing is calculated until every field is confirmed;
   `convert.py` refuses otherwise.
4. Python does every conversion (monthly to annual rent, years to months,
   "6 months' rent" to an amount) and shows both headline numbers.

The AI only copies; it never calculates, ranks or recommends (hard rule 1).

**Setup:** create an API key at console.anthropic.com, then make a file
called `.env` in the project folder containing
`ANTHROPIC_API_KEY=sk-ant-...`. `.env` is in `.gitignore`, so the key never
reaches GitHub.

**Samples:** `samples/leases/` holds three fictional documents (Toronto
net, Toronto gross, Gurugram) plus a scanned copy, and `expected.json`,
the correct answer for every field. Rebuild them with
`python samples/make_samples.py`.

**Accuracy check** (calls the real API, costs a few cents):
`python -m truecost.extraction.evaluate` scores the AI field by field
against the answer key. The unit tests never call the API.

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
