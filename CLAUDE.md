# truecost

## What this is

A decision tool for real estate options where the advertised number is not the real cost.

The core thesis: headline numbers lie.

- A lease's face rent lies because of free rent, TI allowance, escalations, and additional rent.
- A condo's asking price lies because of maintenance fees, parking priced separately, property tax, and land transfer tax.
- A land parcel's price per acre lies because what's being bought is buildable area after setbacks, zoning limits, servicing, and development charges.

The tool converts each option into a normalised cash flow, ranks the options, runs sensitivity analysis, and benchmarks against market data.

## Who is building this

The developer is a final-year BCom student, strongest in Java, beginner in Python and SQL. This project is both a portfolio artifact and a public product.

This has direct consequences for how you work:

- Explain what you are doing and why before you do it, not after.
- Never produce a large volume of code the developer has not had a chance to understand.
- When you make a design decision, state the alternative you rejected and why. The developer must be able to defend every decision in an interview.
- Prefer clear, conventional code over clever code.
- When a Python or SQL idiom is used that a beginner would not know, explain it in one line.

## Architecture

### Generic core, pluggable asset types

The ranking engine, sensitivity analysis, benchmarking, and explanation layers are written ONCE and are asset-agnostic. Only the conversion layer differs per asset type.

Every asset type implements the same interface:

```
Option -> CashFlowStream -> NormalisedMetric -> Rank + Sensitivity + Benchmark
```

Do not write lease-specific logic into the core. If a piece of logic needs to know what kind of asset it is dealing with, it belongs in the asset-type adapter, not the engine.

### Verticals, in order

1. **Commercial lease** (first, and the only one in scope until it is complete)
2. **Condo purchase** (later)
3. **Land / development parcel** (later)

Build only vertical 1. Design the interfaces so 2 and 3 can be added without rewriting the core, but do not implement them.

## Stack

- **Python 3.11+ / FastAPI** — backend. The financial model lives here.
- **PostgreSQL via Supabase (free tier)** — options, terms, scenarios, market benchmarks.
- **Claude API** — document extraction ONLY. See the hard rule below.
- **React + TypeScript + Vite + Tailwind** — frontend, deployed on Vercel.
- **pytest** — tests.

## Hard rules

These are not preferences. Do not violate them.

1. **AI extracts, deterministic code decides.** The Claude API may only convert unstructured documents into structured fields. It must never perform arithmetic, never rank options, and never generate a recommendation. All calculation is deterministic Python with tests.

2. **Every extracted field is shown to the user for confirmation before it is used in a calculation.** Extraction confidence must be surfaced, not hidden.

3. **The financial model has unit tests before any UI exists.** If a calculation has no test, it is not finished.

4. **Benchmarks refuse to display below a minimum sample size.** Always show comp count and date range alongside any benchmark figure. Thin data presented confidently is worse than no benchmark.

5. **Percentiles, not averages,** for market positioning. Real estate data is skewed and averages mislead.

6. **No scraping of sites whose terms prohibit it.** Market data comes from published reports, open municipal data, or user-contributed comps.

## Domain model — commercial lease (vertical 1)

Effective rent must account for:

- Face rent (net) and its annual escalation schedule
- Free rent periods, including mid-term free rent, not just upfront
- Tenant improvement allowance, amortised across the term
- Additional rent / TMI, and whether the structure is net or gross
- Term length and any early termination rights
- Rentable vs usable area and the resulting loss factor

Output both:
- **Average effective net rent** per square foot per year (the number brokers quote)
- **NPV of total occupancy cost** at a stated discount rate (the number that is actually correct)

Show both. Do not silently pick one.

Sensitivity analysis must answer: what would have to change for the ranking to flip? Example output: "Option A wins unless the tenant exits before year four, at which point B wins."

## Market benchmarking module

A separate module, not part of the ranking engine.

For leases, the benchmark source is Cushman & Wakefield MarketBeat data for Toronto submarkets. A SQLite schema already exists in a related project with `submarkets` (dimension) and `quarterly_metrics` (fact) tables covering Q2 2025 to Q2 2026. Design the benchmark table to accept this data.

Output format: percentile position within a submarket and asset class, with comp count and date range.

## Build phases

Work on ONE phase per session. Do not start the next phase without being asked.

- **Phase 1** — Domain model and effective rent calculation in Python, with pytest coverage. No AI, no database, no UI. Pure logic.
- **Phase 2** — Postgres schema and seed data. SQL written by hand, not generated by an ORM, so the developer learns it.
- **Phase 3** — Claude API extraction layer: PDF to structured terms, with confidence scores and a review step.
- **Phase 4** — FastAPI endpoints over the engine.
- **Phase 5** — React frontend.
- **Phase 6** — Deploy to Vercel, rate limiting, go public.
- **Phase 7** — Market benchmarking module.

## Working style

- Use plan mode. Present the plan and wait for approval before writing files.
- Commit at the end of each working session with a descriptive message.
- If the developer asks "why did you do it that way," give the real reasoning including trade-offs, not a justification.
- If the developer asks for something that conflicts with a hard rule above, say so rather than complying silently.
