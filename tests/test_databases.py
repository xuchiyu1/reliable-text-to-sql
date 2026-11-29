import pytest
import databases
from databases import get, system_prompt
from validate import validate, add_limit


def test_unknown_database_is_an_error():
    with pytest.raises(ValueError):
        get("no_such_db")
    with pytest.raises(ValueError):
        validate("SELECT name FROM companies", db="no_such_db")


def test_sec_prompt_has_dialect_schema_and_rules(monkeypatch):
    monkeypatch.setenv("SCHEMA_SOURCE", "doc")   # the default "db" needs a running database; CI has none
    prompt = system_prompt("sec")
    assert prompt.startswith("You translate questions into PostgreSQL queries")
    assert "latest_facts" in prompt          # from docs/schema.md
    assert "Metric glossary" in prompt       # from docs/sec_rules.md
    assert "CANNOT_ANSWER" in prompt


def test_allowed_tables_are_per_database(monkeypatch):
    # a second database with its own table: each database only accepts its own tables
    toy = {"url": "", "dialect": "postgres", "dialect_name": "PostgreSQL",
           "schema_doc": "", "rules_doc": "", "allowed_tables": {"orders"}, "schema": "public"}
    monkeypatch.setitem(databases.DATABASES, "toy", toy)
    assert validate("SELECT * FROM orders", db="toy") is None
    assert validate("SELECT name FROM companies", db="toy") == "table not allowed: companies"
    assert validate("SELECT * FROM orders", db="sec") == "table not allowed: orders"
    assert "LIMIT 1000" in add_limit("SELECT * FROM orders", db="toy")


def test_sakila_uses_mysql_rules():
    # the validator reads the MySQL dialect and Sakila's tables from the config (no database needed)
    assert validate("SELECT title FROM film WHERE rating = 'PG' LIMIT 5", db="sakila") is None
    assert validate("SELECT f.title FROM sakila.film f", db="sakila") is None        # MySQL: database.table
    assert validate("SELECT user FROM mysql.user", db="sakila") == "schema not allowed: mysql"
    assert validate("SELECT * FROM film_text", db="sakila") == "table not allowed: film_text"
    assert validate("SELECT name FROM companies", db="sakila") == "table not allowed: companies"
    assert validate("SELECT title FROM film", db="sec") == "table not allowed: film"
    assert add_limit("SELECT `title` FROM film", db="sakila") == "SELECT `title` FROM film LIMIT 1000"


def test_sakila_prompt_has_mysql_dialect_and_rules(monkeypatch):
    # the schema part needs a running MySQL; replace it so only the dialect line + rules are checked
    monkeypatch.setattr(databases, "schema_text", lambda cfg: "SCHEMA")
    prompt = system_prompt("sakila")
    assert prompt.startswith("You translate questions into MySQL queries")
    assert "SUM(payment.amount)" in prompt     # from docs/sakila_rules.md
    assert "CANNOT_ANSWER" in prompt
    assert "Metric glossary" not in prompt     # the SEC rules stay with the SEC database


def test_database_without_schema_doc_rejects_doc_source(monkeypatch):
    monkeypatch.setenv("SCHEMA_SOURCE", "doc")
    with pytest.raises(ValueError):
        system_prompt("sakila")


def test_unknown_schema_source_is_an_error(monkeypatch):
    from databases import system_prompt
    monkeypatch.setenv("SCHEMA_SOURCE", "nope")
    with pytest.raises(ValueError):
        system_prompt("sec")


def test_every_database_has_the_settings_the_api_reads():
    # /ask reads these per database; a new entry without them would fail only at request time
    for name, cfg in databases.DATABASES.items():
        assert cfg["cannot_answer"], name
        assert isinstance(cfg["periods"], bool), name
