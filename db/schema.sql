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
