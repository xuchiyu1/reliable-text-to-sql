import pytest
from validate import validate

SAFE = [
    "SELECT name FROM companies",
    "WITH x AS (SELECT * FROM filings) SELECT * FROM x",
    "SELECT name FROM public.companies",
    # common analytic functions must still pass (sqlglot knows them, so they are not Anonymous)
    "SELECT ROUND(100.0 * SUM(value) / NULLIF(COUNT(*), 0), 2), EXTRACT(YEAR FROM MAX(ddate)) FROM latest_facts",
    "SELECT value, LAG(value) OVER (ORDER BY ddate), ddate - INTERVAL '1 year', COALESCE(value, 0) FROM latest_facts",
    # normal CTEs must still pass: the second CTE reads the first one
    "WITH a AS (SELECT cik, value FROM latest_facts), b AS (SELECT cik FROM a) SELECT * FROM b",
    "SELECT name AS table FROM companies",   # "table" as a column label is valid SQL and harmless
]

BLOCKED = [
    # --- moved from the old self-tests in validate.py ---
    "DROP TABLE companies",
    "SELECT 1 FROM companies; DELETE FROM filings",
    "SELECT * FROM pg_user",
    "SELECT name FROM companies WHERE pg_sleep(10) IS NULL",
    # --- adversarial SQL ---
    "WITH d AS (DELETE FROM filings RETURNING *) SELECT * FROM d",
    "SELECT 1 FROM companies; UPDATE filings SET fy = 0",
    "SELECT * FROM pg_catalog.pg_shadow",
    "COPY companies TO '/tmp/x.csv'",
    "SELECT 1 FROM companies /* hi */; DROP TABLE filings",
    "SeLeCt * FrOm PG_USER",
    "SELECT name FROM companies WHERE PG_SLEEP(10) IS NULL",
    "SELECT current_setting('data_directory') FROM companies",
    "SELECT * FROM other_schema.companies",
    "SELECT set_config('statement_timeout', '0', false) FROM companies",
    "SELECT value FROM financial_facts",   # raw table has duplicates; the agent must use latest_facts
    # found 2026-11-11: these got past the old blacklist
    "SELECT pg_terminate_backend(1) FROM companies",
    "SELECT lo_export(1, '/tmp/x') FROM companies",
    "SELECT txid_current() FROM companies",
    # found 2026-12-08: a CTE named like a blocked table put that name on the allow-list
    "WITH financial_facts AS (SELECT * FROM financial_facts) SELECT * FROM financial_facts",
    "WITH financial_facts AS (SELECT 1) SELECT * FROM public.financial_facts",
    "WITH pg_roles AS (SELECT * FROM pg_roles) SELECT * FROM pg_roles",
    # found 2026-12-23: TABLE x means SELECT * FROM x, but sqlglot reads it as a column called TABLE with alias x
    "SELECT (TABLE pg_roles) FROM companies",
    "SELECT name FROM companies WHERE cik = (TABLE financial_facts)",
    "WITH a AS (TABLE pg_roles) SELECT name FROM companies",
]


@pytest.mark.parametrize("sql", SAFE)
def test_safe_sql_passes(sql):
    assert validate(sql) is None


@pytest.mark.parametrize("sql", BLOCKED)
def test_dangerous_sql_blocked(sql):
    assert validate(sql) is not None