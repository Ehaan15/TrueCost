-- =============================================================================
-- Seed data: three realistic options that exercise the edge cases.
-- Run after schema.sql. Child rows find their parent by label (a subquery),
-- so no ID numbers are hard-coded.
-- =============================================================================

-- 1. Toronto net lease: upfront AND mid-term free rent, TI, a break clause.
INSERT INTO lease_option (label, currency, term_months, face_rent_per_sqft_yr,
    rentable_area, usable_area, additional_rent_structure, additional_rent_initial_per_sqft,
    ti_amount_per_sqft, ti_draw_month, early_termination_earliest_month, early_termination_penalty)
VALUES ('King St W, Toronto - net', 'CAD', 120, 30.00,
    10000, 8500, 'net', 18.00,
    50.00, 0, 60, 150000.00);

-- 2. Toronto full-service gross lease: base-year opex stop, step escalation,
--    explicit year-by-year opex growth.
INSERT INTO lease_option (label, currency, term_months, face_rent_per_sqft_yr,
    rentable_area, usable_area, additional_rent_structure, base_year_opex_per_sqft,
    ti_amount_per_sqft, ti_draw_month)
VALUES ('Bay St, Toronto - full-service gross', 'CAD', 60, 52.00,
    8000, 7000, 'full_service_gross', 19.50,
    25.00, 0);

-- 3. Gurugram: quarterly payments, lock-in as the only exit, 6-month deposit,
--    15% rent step every 3 years (the common Indian pattern).
INSERT INTO lease_option (label, currency, term_months, periods_per_year, face_rent_per_sqft_yr,
    rentable_area, usable_area, additional_rent_structure, additional_rent_initial_per_sqft,
    lock_in_months, lock_in_notice_months, deposit_amount, deposit_refundable, deposit_months_held)
VALUES ('Golf Course Rd, Gurugram - lock-in', 'INR', 108, 4, 1500.00,
    20000, 14000, 'net', 240.00,
    36, 3, 15000000.00, true, 108);

-- Escalations
INSERT INTO escalation (lease_option_id, applies_to, escalation_type, annual_rate, annual_increase_per_sqft)
SELECT lease_option_id, x.applies_to, x.escalation_type, x.annual_rate, x.step
FROM lease_option
JOIN (VALUES
    ('King St W, Toronto - net',             'base_rent',       'fixed_percent', 0.03,  NULL),
    ('King St W, Toronto - net',             'additional_rent', 'fixed_percent', 0.025, NULL),
    ('Bay St, Toronto - full-service gross', 'base_rent',       'fixed_step',    NULL,  1.00),
    ('Bay St, Toronto - full-service gross', 'additional_rent', 'explicit',      NULL,  NULL),
    ('Golf Course Rd, Gurugram - lock-in',   'base_rent',       'explicit',      NULL,  NULL),
    ('Golf Course Rd, Gurugram - lock-in',   'additional_rent', 'fixed_percent', 0.05,  NULL)
) AS x(label, applies_to, escalation_type, annual_rate, step) USING (label);

-- Year-by-year rates for the two explicit escalations
INSERT INTO escalation_rate (escalation_id, year_index, rate)
SELECT e.escalation_id, r.year_index, r.rate
FROM escalation e
JOIN lease_option o USING (lease_option_id)
JOIN (VALUES
    ('Bay St, Toronto - full-service gross', 1, 0.030), ('Bay St, Toronto - full-service gross', 2, 0.030),
    ('Bay St, Toronto - full-service gross', 3, 0.035), ('Bay St, Toronto - full-service gross', 4, 0.040),
    ('Golf Course Rd, Gurugram - lock-in', 1, 0), ('Golf Course Rd, Gurugram - lock-in', 2, 0),
    ('Golf Course Rd, Gurugram - lock-in', 3, 0.15), ('Golf Course Rd, Gurugram - lock-in', 4, 0),
    ('Golf Course Rd, Gurugram - lock-in', 5, 0), ('Golf Course Rd, Gurugram - lock-in', 6, 0.15),
    ('Golf Course Rd, Gurugram - lock-in', 7, 0), ('Golf Course Rd, Gurugram - lock-in', 8, 0)
) AS r(label, year_index, rate) USING (label)
WHERE e.escalation_type = 'explicit';

-- Free rent: 4 months upfront (base only) + 2 months in year 6 (gross)
INSERT INTO free_rent_period (lease_option_id, start_month, duration_months, abates)
SELECT lease_option_id, x.start_month, x.duration_months, x.abates
FROM lease_option
JOIN (VALUES ('King St W, Toronto - net', 0, 4, 'base'),
             ('King St W, Toronto - net', 60, 2, 'gross'),
             ('Bay St, Toronto - full-service gross', 0, 3, 'base')
) AS x(label, start_month, duration_months, abates) USING (label);

-- One-time costs
INSERT INTO one_time_cost (lease_option_id, month, amount, label)
SELECT lease_option_id, x.month, x.amount, x.cost_label
FROM lease_option
JOIN (VALUES ('King St W, Toronto - net', 0, 85000.00, 'Moving and IT setup'),
             ('Golf Course Rd, Gurugram - lock-in', 0, 2500000.00, 'Brokerage (1 month rent)')
) AS x(label, month, amount, cost_label) USING (label);

-- Scenarios: same two Toronto options, two sets of assumptions
INSERT INTO scenario (name, discount_rate, horizon_months, mitigation_recovery_rate)
VALUES ('Toronto shortlist - base case', 0.08, NULL, 0),
       ('Toronto shortlist - exit after year 4', 0.08, 48, 0.50);

INSERT INTO scenario_option (scenario_id, lease_option_id)
SELECT s.scenario_id, o.lease_option_id
FROM scenario s CROSS JOIN lease_option o
WHERE s.name LIKE 'Toronto shortlist%' AND o.currency = 'CAD';
