-- =============================================================================
-- truecost database schema (PostgreSQL)
--
-- Mirrors the Python domain model in truecost/leases/terms.py. Column names
-- match the Python field names so the Phase 4 code that maps rows to
-- LeaseOption objects is a straight copy, not a translation.
--
-- Money, areas and rates are NUMERIC, never FLOAT - same reason the Python
-- uses Decimal: FLOAT cannot store 0.10 exactly.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- lease_option: one commercial lease being considered.
--
-- Area and additional rent are columns here, not separate tables: every lease
-- has exactly one of each and they have no identity of their own.
--
-- The optional clauses (TI allowance, early termination, lock-in, deposit) are
-- groups of nullable columns. Each group has an "all or nothing" CHECK so a
-- clause can never be half filled in.
--
-- Escalations, free-rent periods and one-time costs can repeat, so they live
-- in their own tables (defined below) pointing back here.
-- -----------------------------------------------------------------------------
CREATE TABLE lease_option (
    lease_option_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label                   TEXT        NOT NULL,
    currency                CHAR(3)     NOT NULL,
    term_months             INTEGER     NOT NULL,
    periods_per_year        SMALLINT    NOT NULL DEFAULT 12,
    face_rent_per_sqft_yr   NUMERIC(12,4) NOT NULL,

    -- Area (Python: Area). Unit is display-only; no conversion happens.
    rentable_area           NUMERIC(14,2) NOT NULL,
    usable_area             NUMERIC(14,2) NOT NULL,
    area_unit               TEXT        NOT NULL DEFAULT 'sqft',

    -- Additional rent / TMI (Python: AdditionalRent). Its escalation is a row
    -- in the escalation table with applies_to = 'additional_rent'.
    additional_rent_structure   TEXT    NOT NULL,
    additional_rent_initial_per_sqft NUMERIC(12,4) NOT NULL DEFAULT 0,
    base_year_opex_per_sqft     NUMERIC(12,4),   -- gross leases only; NULL = not supplied

    -- Tenant improvement allowance (Python: TenantImprovementAllowance)
    ti_amount_per_sqft      NUMERIC(12,4),
    ti_draw_month           INTEGER,

    -- Early termination / break clause (Python: EarlyTermination)
    early_termination_earliest_month INTEGER,
    early_termination_penalty        NUMERIC(16,2),

    -- Lock-in period (Python: LockInPeriod)
    lock_in_months          INTEGER,
    lock_in_notice_months   INTEGER,

    -- Security deposit (Python: SecurityDeposit)
    deposit_amount          NUMERIC(16,2),
    deposit_refundable      BOOLEAN,
    deposit_months_held     INTEGER,

    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- ---- Basic sanity rules -------------------------------------------------
    CONSTRAINT currency_is_iso_code     CHECK (currency ~ '^[A-Z]{3}$'),
    CONSTRAINT term_is_positive         CHECK (term_months > 0),
    -- Same list cashflow_builder._months_per_period accepts: any cadence that
    -- divides evenly into 12 months (annual, semi-annual, ..., monthly).
    CONSTRAINT payment_cadence_valid    CHECK (periods_per_year IN (1, 2, 3, 4, 6, 12)),
    CONSTRAINT face_rent_not_negative   CHECK (face_rent_per_sqft_yr >= 0),

    CONSTRAINT areas_positive           CHECK (rentable_area > 0 AND usable_area > 0),
    CONSTRAINT usable_within_rentable   CHECK (usable_area <= rentable_area),
    CONSTRAINT area_unit_valid          CHECK (area_unit IN ('sqft', 'sqm')),

    CONSTRAINT structure_valid          CHECK (additional_rent_structure IN ('net', 'full_service_gross')),
    CONSTRAINT additional_rent_not_negative CHECK (additional_rent_initial_per_sqft >= 0),
    CONSTRAINT base_year_opex_gross_only CHECK (
        base_year_opex_per_sqft IS NULL
        OR (additional_rent_structure = 'full_service_gross' AND base_year_opex_per_sqft >= 0)
    ),

    -- ---- Optional clauses: all fields filled in, or none -------------------
    -- The explicit IS NOT NULL checks are required, not redundant: a CHECK
    -- only rejects a row when its condition is FALSE. A comparison with NULL
    -- (e.g. NULL >= 0) is UNKNOWN, and FALSE OR UNKNOWN is UNKNOWN - which
    -- CHECK lets through. Without them, a half-filled clause slips in.
    CONSTRAINT ti_all_or_nothing CHECK (
        (ti_amount_per_sqft IS NULL AND ti_draw_month IS NULL)
        OR (ti_amount_per_sqft IS NOT NULL AND ti_draw_month IS NOT NULL
            AND ti_amount_per_sqft >= 0 AND ti_draw_month BETWEEN 0 AND term_months - 1)
    ),
    CONSTRAINT early_termination_all_or_nothing CHECK (
        (early_termination_earliest_month IS NULL AND early_termination_penalty IS NULL)
        OR (early_termination_earliest_month IS NOT NULL AND early_termination_penalty IS NOT NULL
            AND early_termination_earliest_month BETWEEN 0 AND term_months - 1
            AND early_termination_penalty >= 0)
    ),
    CONSTRAINT lock_in_all_or_nothing CHECK (
        (lock_in_months IS NULL AND lock_in_notice_months IS NULL)
        OR (lock_in_months IS NOT NULL AND lock_in_notice_months IS NOT NULL
            AND lock_in_months BETWEEN 0 AND term_months AND lock_in_notice_months >= 0)
    ),
    CONSTRAINT deposit_all_or_nothing CHECK (
        (deposit_amount IS NULL AND deposit_refundable IS NULL AND deposit_months_held IS NULL)
        OR (deposit_amount IS NOT NULL AND deposit_refundable IS NOT NULL AND deposit_months_held IS NOT NULL
            AND deposit_amount >= 0 AND deposit_months_held >= 0)
    )
);


-- -----------------------------------------------------------------------------
-- escalation: how one rent figure grows (Python: EscalationSchedule and its
-- three subclasses). Each option has one for base rent and one for
-- additional rent.
--
-- One table with a type column, not three tables (one per subclass): the
-- three types share almost everything, and a CHECK keeps each type's own
-- column filled in and the others empty. Rejected: three tables, which would
-- make "load this option's escalations" a three-way UNION.
-- -----------------------------------------------------------------------------
CREATE TABLE escalation (
    escalation_id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lease_option_id         BIGINT  NOT NULL REFERENCES lease_option ON DELETE CASCADE,
    applies_to              TEXT    NOT NULL,
    escalation_type         TEXT    NOT NULL,
    annual_rate             NUMERIC(8,6),    -- fixed_percent only, e.g. 0.030000 = 3%
    annual_increase_per_sqft NUMERIC(12,4),  -- fixed_step only, e.g. 1.0000 = +$1/sqft/yr

    CONSTRAINT applies_to_valid CHECK (applies_to IN ('base_rent', 'additional_rent')),
    CONSTRAINT escalation_type_valid CHECK (escalation_type IN ('fixed_percent', 'fixed_step', 'explicit')),
    CONSTRAINT type_specific_columns CHECK (
        (escalation_type = 'fixed_percent' AND annual_rate IS NOT NULL AND annual_rate > -1
             AND annual_increase_per_sqft IS NULL)
        OR (escalation_type = 'fixed_step' AND annual_increase_per_sqft IS NOT NULL AND annual_rate IS NULL)
        OR (escalation_type = 'explicit' AND annual_rate IS NULL AND annual_increase_per_sqft IS NULL)
    ),
    -- At most one base_rent and one additional_rent escalation per option.
    -- ("At least one" can't be a CHECK - it spans rows; the Phase 4 loader
    -- refuses an option that is missing one.)
    CONSTRAINT one_per_option_and_kind UNIQUE (lease_option_id, applies_to),
    -- Lets escalation_rate point at (id, type) together - see below.
    CONSTRAINT id_and_type_unique UNIQUE (escalation_id, escalation_type)
);


-- -----------------------------------------------------------------------------
-- escalation_rate: one year's growth rate, for 'explicit' escalations only
-- (Python: ExplicitEscalation.rate_per_year). A child table, not an array
-- column, so the design stays in first normal form (1NF).
--
-- The rule "only explicit escalations have rows here" spans two tables, which
-- a CHECK can't see. Trick: this table carries escalation_type, fixed to
-- 'explicit' by a CHECK, and the foreign key matches (id, type) together - so
-- a row can only attach to an escalation whose type is 'explicit'.
-- -----------------------------------------------------------------------------
CREATE TABLE escalation_rate (
    escalation_id   BIGINT   NOT NULL,
    escalation_type TEXT     NOT NULL DEFAULT 'explicit',
    year_index      SMALLINT NOT NULL,   -- 1 = growth from lease year 1 into year 2
    rate            NUMERIC(8,6) NOT NULL,

    PRIMARY KEY (escalation_id, year_index),
    FOREIGN KEY (escalation_id, escalation_type)
        REFERENCES escalation (escalation_id, escalation_type) ON DELETE CASCADE,
    CONSTRAINT only_for_explicit CHECK (escalation_type = 'explicit'),
    CONSTRAINT year_index_positive CHECK (year_index >= 1),
    CONSTRAINT rate_above_minus_100_percent CHECK (rate > -1)
);


-- -----------------------------------------------------------------------------
-- free_rent_period: one rent-free window, upfront or mid-term
-- (Python: FreeRentPeriod).
-- -----------------------------------------------------------------------------
CREATE TABLE free_rent_period (
    free_rent_period_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lease_option_id     BIGINT  NOT NULL REFERENCES lease_option ON DELETE CASCADE,
    start_month         INTEGER NOT NULL,   -- 0-based, from lease start
    duration_months     INTEGER NOT NULL,
    abates              TEXT    NOT NULL DEFAULT 'base',   -- 'gross' = base + additional rent

    CONSTRAINT start_not_negative CHECK (start_month >= 0),
    CONSTRAINT duration_positive  CHECK (duration_months > 0),
    CONSTRAINT abates_valid       CHECK (abates IN ('base', 'gross'))
);


-- -----------------------------------------------------------------------------
-- one_time_cost: moving costs, brokerage, legal fees (Python: OneTimeCost).
-- -----------------------------------------------------------------------------
CREATE TABLE one_time_cost (
    one_time_cost_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lease_option_id  BIGINT  NOT NULL REFERENCES lease_option ON DELETE CASCADE,
    month            INTEGER NOT NULL,
    amount           NUMERIC(16,2) NOT NULL,
    label            TEXT    NOT NULL,

    CONSTRAINT month_not_negative CHECK (month >= 0),
    CONSTRAINT amount_not_negative CHECK (amount >= 0),
    CONSTRAINT label_not_blank CHECK (btrim(label) <> '')
);


-- -----------------------------------------------------------------------------
-- scenario: a saved comparison and its assumptions (Python: ScoringContext's
-- discount_rate, horizon_months and the mitigation_recovery_rate extra).
-- These are analyst assumptions, not lease terms - that's why they live here
-- and not on lease_option.
-- -----------------------------------------------------------------------------
CREATE TABLE scenario (
    scenario_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             TEXT        NOT NULL,
    discount_rate    NUMERIC(8,6) NOT NULL,
    horizon_months   INTEGER,                -- NULL = stay the full term
    mitigation_recovery_rate NUMERIC(5,4) NOT NULL DEFAULT 0,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT discount_rate_range CHECK (discount_rate >= 0 AND discount_rate <= 1),
    CONSTRAINT horizon_positive CHECK (horizon_months IS NULL OR horizon_months > 0),
    CONSTRAINT recovery_rate_range CHECK (mitigation_recovery_rate BETWEEN 0 AND 1)
);


-- -----------------------------------------------------------------------------
-- scenario_option: which options a scenario compares. A junction table,
-- because one lease can appear in many comparisons (many-to-many).
-- The composite primary key stops the same option being added twice.
-- -----------------------------------------------------------------------------
CREATE TABLE scenario_option (
    scenario_id     BIGINT NOT NULL REFERENCES scenario ON DELETE CASCADE,
    lease_option_id BIGINT NOT NULL REFERENCES lease_option ON DELETE CASCADE,
    PRIMARY KEY (scenario_id, lease_option_id)
);


-- -----------------------------------------------------------------------------
-- Indexes on foreign keys. Postgres indexes primary keys and UNIQUE columns
-- automatically, but NOT foreign keys. Without these, "get this option's
-- free-rent periods" - and every cascading delete - scans the whole table.
-- (escalation.lease_option_id is already covered by its UNIQUE constraint;
-- scenario_option.scenario_id by its primary key.)
-- -----------------------------------------------------------------------------
CREATE INDEX free_rent_period_option_idx ON free_rent_period (lease_option_id);
CREATE INDEX one_time_cost_option_idx    ON one_time_cost (lease_option_id);
CREATE INDEX scenario_option_option_idx  ON scenario_option (lease_option_id);
