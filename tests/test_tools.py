# V2 step 2a: the agent's tools, tested without a database or the API (CI has neither).
# The catalog and run_sql are replaced with fakes, so these tests check what the tools do with the rows:
# what the model sees, and that blocked SQL never reaches the database.
from datetime import date
from decimal import Decimal

import pytest
import tools

TABLES = [("companies", "BASE TABLE", "One row = one company."),
          ("filings", "BASE TABLE", None),
          ("latest_facts", "VIEW", "Latest value of each fact.")]
COLUMNS = [("companies", "cik", "integer", "company ID"),
           ("companies", "name", "text", None),
           ("filings", "adsh", "text", "filing ID")]
KEYS = [("companies", "PRIMARY KEY (cik)"),
        ("filings", "FOREIGN KEY (cik) REFERENCES companies(cik)")]


@pytest.fixture
def fake_db(monkeypatch):
    """Fake catalog for the SEC database; run_sql records each SQL it gets and returns `result`."""
    monkeypatch.setattr(tools, "catalog", lambda db: (TABLES, COLUMNS, KEYS))
    calls = {"sql": [], "result": []}
    def run_sql(sql, db):
        calls["sql"].append(sql)
        return calls["result"]
    monkeypatch.setattr(tools, "run_sql", run_sql)
    return calls


def test_list_tables_shows_names_comments_and_views(fake_db):
    text, is_error = tools.execute("list_tables", {})
    assert not is_error
    assert "- companies: One row = one company." in text
    assert "- filings: no description" in text
    assert "- latest_facts (view): Latest value of each fact." in text


def test_describe_table_shows_only_that_table(fake_db):
    text, is_error = tools.execute("describe_table", {"table": "companies"})
    assert not is_error
    assert "| cik | integer | company ID |" in text and "- PRIMARY KEY (cik)" in text
    assert "filings" not in text and "adsh" not in text


def test_describe_table_refuses_tables_that_are_not_allowed(fake_db):
    # financial_facts exists in the SEC database but is not allowed (duplicate rows): same answer as a made-up name
    for name in ("financial_facts", "pg_user"):
        text, is_error = tools.execute("describe_table", {"table": name})
        assert is_error and text.startswith(f"unknown table: {name}")


def test_blocked_sql_never_reaches_the_database(fake_db):
    for sql in ("DROP TABLE companies", "SELECT pg_sleep(60)", "SELECT * FROM financial_facts"):
        text, is_error = tools.execute("run_query", {"sql": sql})
        assert is_error and text.startswith("blocked by validator:")
    assert fake_db["sql"] == []


def test_run_query_adds_the_limit_and_shows_the_first_rows(fake_db):
    fake_db["result"] = [("DEXCOM INC", Decimal("1209300000"), date(2025, 9, 30))] * 25
    text, is_error = tools.execute("run_query", {"sql": "SELECT name, value AS revenue, ddate FROM latest_facts"})
    assert not is_error
    assert "LIMIT 1000" in fake_db["sql"][0]
    lines = text.splitlines()
    assert lines[0] == "columns: name, revenue, ddate"
    assert lines[1] == "rows: 25, showing the first 20"
    assert lines[2] == '["DEXCOM INC", "1209300000", "2025-09-30"]'
    assert len(lines) == 2 + tools.ROWS_SHOWN


def test_run_query_says_when_the_row_limit_was_reached(fake_db):
    fake_db["result"] = [(1,)] * 1000
    text, _ = tools.execute("run_query", {"sql": "SELECT cik FROM companies"})
    assert "the 1000-row limit was reached" in text


def test_run_query_with_no_rows(fake_db):
    text, is_error = tools.execute("run_query", {"sql": "SELECT cik FROM companies WHERE cik = -1"})
    assert (text, is_error) == ("rows: 0", False)


def test_database_errors_go_back_to_the_model(monkeypatch, fake_db):
    class UndefinedColumn(Exception):
        pass
    def broken(sql, db):
        raise UndefinedColumn('column "revenue" does not exist\nLINE 1: SELECT revenue ...')
    monkeypatch.setattr(tools, "run_sql", broken)
    text, is_error = tools.execute("run_query", {"sql": "SELECT revenue FROM companies"})
    assert is_error
    assert text == 'UndefinedColumn: column "revenue" does not exist'   # first line only


def test_unknown_tool_is_an_error(fake_db):
    assert tools.execute("drop_table", {"table": "companies"}) == ("unknown tool: drop_table", True)


def test_tools_use_the_callers_database(fake_db):
    # a Sakila table is unknown on the SEC database and allowed on Sakila; the model can't choose the database
    assert tools.execute("describe_table", {"table": "film"})[1] is True
    assert tools.execute("describe_table", {"table": "film"}, db="sakila")[1] is False


def test_tool_definitions_are_strict():
    for tool in tools.TOOLS:
        assert tool["strict"] is True
        assert tool["input_schema"]["additionalProperties"] is False
    assert [t["name"] for t in tools.TOOLS] == ["list_tables", "describe_table", "run_query"]
