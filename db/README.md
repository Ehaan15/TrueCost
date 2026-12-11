# Database (Phase 2)

Hand-written PostgreSQL. No ORM (object-relational mapper), so every table,
key and rule here is deliberate and readable.

| File | What it does |
|---|---|
| `schema.sql` | Creates the 7 tables, their rules and indexes |
| `seed.sql` | Loads 3 sample leases and 2 saved comparisons |
| `checks.sql` | Proves the seed loaded, that bad rows are rejected, and that deletes leave no orphans |

Run them in that order against an empty database:

```
psql -d truecost -f db/schema.sql
psql -d truecost -f db/seed.sql
psql -d truecost -f db/checks.sql
```

## Entity-relationship diagram

```mermaid
erDiagram
    lease_option ||--|{ escalation : "grows by (base + additional rent)"
    escalation ||--o{ escalation_rate : "year-by-year rates (explicit type only)"
    lease_option ||--o{ free_rent_period : "has"
    lease_option ||--o{ one_time_cost : "has"
    scenario ||--|{ scenario_option : "compares"
    lease_option ||--o{ scenario_option : "appears in"

    lease_option {
        bigint lease_option_id PK
        text label
        char currency
        int term_months
        smallint periods_per_year
        numeric face_rent_per_sqft_yr
        numeric rentable_area
        numeric usable_area
        text additional_rent_structure
        numeric ti_amount_per_sqft "optional clause"
        int early_termination_earliest_month "optional clause"
        int lock_in_months "optional clause"
        numeric deposit_amount "optional clause"
    }
    escalation {
        bigint escalation_id PK
        bigint lease_option_id FK
        text applies_to "base_rent or additional_rent"
        text escalation_type "fixed_percent, fixed_step, explicit"
        numeric annual_rate
        numeric annual_increase_per_sqft
    }
    escalation_rate {
        bigint escalation_id PK, FK
        smallint year_index PK
        numeric rate
    }
    free_rent_period {
        bigint free_rent_period_id PK
        bigint lease_option_id FK
        int start_month
        int duration_months
        text abates "base or gross"
    }
    one_time_cost {
        bigint one_time_cost_id PK
        bigint lease_option_id FK
        int month
        numeric amount
        text label
    }
    scenario {
        bigint scenario_id PK
        text name
        numeric discount_rate
        int horizon_months "NULL = full term"
        numeric mitigation_recovery_rate
    }
    scenario_option {
        bigint scenario_id PK, FK
        bigint lease_option_id PK, FK
    }
```

`lease_option` shows only its key columns; see `schema.sql` for all of them.

## Design decisions, and the alternative rejected each time

**1. Money, areas and rates are `NUMERIC`, never `FLOAT`.**
`FLOAT` stores numbers in binary and cannot hold 0.10 exactly, so rent
totals would drift by cents. `NUMERIC` is exact, matching the `Decimal`
type the Python model uses. *Rejected: `FLOAT`.*

**2. Area, additional rent and the optional clauses are columns on
`lease_option`, not separate tables.**
Every lease has exactly one area and one additional-rent structure, and at
most one TI (tenant improvement) allowance, break clause, lock-in and deposit.
None of these has an identity of its own, so a separate table would only add
a join. Each optional clause is a group of nullable columns with an
"all or nothing" `CHECK`, so a clause can never be half filled in.
*Rejected: four extra one-to-one tables.*

**3. `CHECK` constraints must test `IS NOT NULL` explicitly.**
A `CHECK` only rejects a row when its condition is FALSE. Any comparison
with `NULL` (for example `NULL >= 0`) is UNKNOWN, and `CHECK` lets UNKNOWN
through. Without the explicit tests, a half-filled clause slips in. Testing
caught exactly this bug in the first draft.

**4. One `escalation` table with a type column, not one table per type.**
The three escalation types (fixed percent, fixed dollar step, explicit
per-year) share almost everything. A `CHECK` keeps each type's own column
filled and the others empty. *Rejected: three tables, which would turn
"load this lease's escalations" into a three-way `UNION`.*

**5. Year-by-year rates get their own table, not an array column.**
A list inside one cell breaks first normal form (1NF) and makes questions
like "which leases escalate more than 4% in any year?" awkward.
*Rejected: a `NUMERIC[]` array column.*

**6. A composite foreign key enforces a rule that spans two tables.**
Year-by-year rates may only belong to an *explicit* escalation. A `CHECK`
can only see one row, so instead `escalation_rate` carries a type column
fixed to `'explicit'`, and its foreign key matches `(escalation_id,
escalation_type)` together. A rate can therefore only attach to an
escalation whose type really is explicit.

**7. `scenario_option` is a junction table.**
One lease can appear in many comparisons and one comparison holds many
leases: a many-to-many relationship. *Rejected: a `scenario_id` column on
`lease_option`, which would limit each lease to one comparison.*

**8. Scenario assumptions live on `scenario`, not on `lease_option`.**
The discount rate, exit month and sublet recovery rate are the analyst's
assumptions, not facts in the lease. Keeping them apart means the same lease
can be judged under different assumptions without copying it.

**9. Computed results (NPV, rankings) are not stored.**
NPV (net present value) and rankings are derived data: stored, they go stale
the moment a lease term is edited, and they take milliseconds to recompute.
*Rejected: a results cache, until there is a real performance problem.*

**10. Foreign keys are indexed by hand.**
PostgreSQL automatically indexes primary keys and `UNIQUE` columns, but not
foreign keys. Without an index, looking up a lease's free-rent periods, and
every cascading delete, scans the whole table.

**11. `ON DELETE CASCADE` on every child table.**
Deleting a lease deletes its escalations, rates, free-rent periods, costs and
scenario links with it, so no orphan rows are left behind. `checks.sql`
proves this.

## Rules the database deliberately does not enforce

Some rules depend on several rows at once, which a `CHECK` cannot see. The
Phase 4 code that loads leases will check these instead:

- Every lease has **both** a base-rent and an additional-rent escalation
  (the database guarantees at most one of each, not at least one).
- Explicit year-by-year rates have no gaps (years 1, 2, 3, not 1, 3).
- Free-rent periods start inside the lease term and don't overlap.
- A comparison doesn't mix currencies, because there is no currency
  conversion anywhere in the project.

Not yet included, by plan: market benchmark tables (Phase 7) and user
accounts (Phase 6).
