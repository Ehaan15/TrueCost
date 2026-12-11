-- =============================================================================
-- Checks: run after schema.sql and seed.sql.
-- Part 1 shows the seed loaded. Part 2 tries bad rows inside a transaction
-- that is rolled back, so the database is left unchanged; each one should
-- print an ERROR naming the rule it broke.
-- =============================================================================

-- Part 1: one line per option, counting its child rows
SELECT o.label, o.currency,
       (SELECT count(*) FROM escalation e WHERE e.lease_option_id = o.lease_option_id) AS escalations,
       (SELECT count(*) FROM escalation_rate r JOIN escalation e USING (escalation_id)
         WHERE e.lease_option_id = o.lease_option_id) AS explicit_rates,
       (SELECT count(*) FROM free_rent_period f WHERE f.lease_option_id = o.lease_option_id) AS free_rent,
       (SELECT count(*) FROM one_time_cost c WHERE c.lease_option_id = o.lease_option_id) AS one_time_costs,
       (SELECT count(*) FROM scenario_option so WHERE so.lease_option_id = o.lease_option_id) AS in_scenarios
FROM lease_option o ORDER BY o.lease_option_id;

-- Part 2: each statement below must fail
\set ON_ERROR_STOP 0
BEGIN;
-- a year-by-year rate attached to a fixed-percent escalation
INSERT INTO escalation_rate (escalation_id, year_index, rate)
SELECT escalation_id, 1, 0.03 FROM escalation WHERE escalation_type = 'fixed_percent' LIMIT 1;
ROLLBACK;
BEGIN;
-- a second base-rent escalation for the same option
INSERT INTO escalation (lease_option_id, applies_to, escalation_type, annual_rate)
SELECT lease_option_id, 'base_rent', 'fixed_percent', 0.02 FROM lease_option LIMIT 1;
ROLLBACK;
BEGIN;
-- a fixed-percent escalation with no rate
INSERT INTO escalation (lease_option_id, applies_to, escalation_type)
SELECT lease_option_id, 'base_rent', 'fixed_percent' FROM lease_option WHERE currency = 'INR';
ROLLBACK;
BEGIN;
-- a zero-length free-rent period
INSERT INTO free_rent_period (lease_option_id, start_month, duration_months)
SELECT lease_option_id, 0, 0 FROM lease_option LIMIT 1;
ROLLBACK;
BEGIN;
-- a recovery rate above 100%
INSERT INTO scenario (name, discount_rate, mitigation_recovery_rate) VALUES ('bad', 0.08, 1.5);
ROLLBACK;
BEGIN;
-- the same option added to a scenario twice
INSERT INTO scenario_option SELECT scenario_id, lease_option_id FROM scenario_option LIMIT 1;
ROLLBACK;

-- Part 3: deleting an option removes all its child rows (ON DELETE CASCADE)
BEGIN;
DELETE FROM lease_option WHERE currency = 'INR';
SELECT 'orphans left after delete' AS check_name,
       (SELECT count(*) FROM escalation e WHERE NOT EXISTS
           (SELECT 1 FROM lease_option o WHERE o.lease_option_id = e.lease_option_id))
     + (SELECT count(*) FROM escalation_rate r WHERE NOT EXISTS
           (SELECT 1 FROM escalation e WHERE e.escalation_id = r.escalation_id)) AS should_be_0;
ROLLBACK;
