# A query can run without an error and still return no rows. This file finds out why, from the data itself, and
# gives Claude one more try with that information. Two causes are checked, in this order:
#   1. the company filter matches nobody (ticker = 'MASI', but the ticker is NULL in the data)
#   2. the company is there, but it reports the metric under another tag, or does not report it at all
# The check queries are plain SQL (no model call). They reuse the company and period filters of Claude's own SQL
# and go through the same validator and read-only role as every other query.
import sys

import sqlglot
from sqlglot import exp

from databases import DEFAULT_DB, get
from grader import clean_sql
from metrics import load_index
from validate import add_limit, validate

COMPANY_COLUMNS = {"name", "ticker", "sic", "countryba"}
PERIOD_COLUMNS = {"cik", "ddate", "qtrs"}

NO_COMPANY = """That SQL ran but returned no rows: no company matches its company filter. The companies in this database are:
{names}
If the question means one of them, rewrite the SQL and match it by name. Otherwise return CANNOT_ANSWER."""

NO_TAG = """That SQL ran but returned no rows: the company has no value under that tag for that period. \
These are all the tags it does report for the same period (tag | label):
{lines}
If one of them is the metric the question asks for, rewrite the SQL with that tag and keep the company and the period. \
A related but different metric is a wrong answer: if none is the same metric, return CANNOT_ANSWER."""


def run_query(sql, db):
    from db import run_sql                             # only here: it needs a database driver, the unit tests don't
    return run_sql(sql, db)


def no_data(rows):
    """True for no rows, and for the single all-NULL row that MAX() or SUM() returns when nothing matched."""
    return all(value is None for row in rows for value in row)


def conditions(select):
    """The parts of the WHERE that are joined with AND."""
    where = select.args.get("where")
    if where is None:
        return []
    return list(where.this.flatten()) if isinstance(where.this, exp.And) else [where.this]


def only_uses(condition, names):
    """True if the condition only reads these columns and has no subquery."""
    columns = {c.name.lower() for c in condition.find_all(exp.Column)}
    return bool(columns) and columns <= names and condition.find(exp.Select) is None


def check_queries(sql, db=DEFAULT_DB):
    """Turn Claude's SQL into two checks: (companies that match, tags those companies have for the period).
    None if the SQL is not one plain SELECT on companies + latest_facts: then don't guess."""
    dialect = get(db)["dialect"]
    tree = sqlglot.parse_one(sql, read=dialect)
    if not isinstance(tree, exp.Select) or tree.args.get("joins") is None or tree.find(exp.CTE):
        return None
    joins = tree.args["joins"]
    sources = [tree.find(exp.From).this] + [j.this for j in joins]
    facts = [t for t in sources if isinstance(t, exp.Table) and t.name == "latest_facts"]
    companies = [t for t in sources if isinstance(t, exp.Table) and t.name == "companies"]
    if len(sources) != 2 or len(facts) != 1 or len(companies) != 1:
        return None
    if any(c.name.lower() == "tag" for j in joins for c in j.find_all(exp.Column)):
        return None                                    # the tag filter sits in the JOIN: can't be dropped safely
    company = [c for c in conditions(tree) if only_uses(c, COMPANY_COLUMNS)]
    if not company:
        return None                                    # a question about all companies: the tag list would be huge
    period = [c for c in conditions(tree) if only_uses(c, PERIOD_COLUMNS)]
    who = exp.select("name").from_(companies[0].copy()).where(*[c.copy() for c in company]).order_by("name")
    tags = tree.copy()
    for part in ("group", "having", "order", "limit", "offset"):
        tags.set(part, None)
    tags.set("expressions", [exp.column("tag", table=facts[0].alias_or_name)])
    tags.set("distinct", exp.Distinct())
    tags.set("where", exp.Where(this=exp.and_(*[c.copy() for c in company + period])))
    return who.sql(dialect=dialect), tags.sql(dialect=dialect)


def why_empty(sql, db=DEFAULT_DB, run=run_query):
    """The message for Claude, or None when there is nothing useful to say."""
    checks = check_queries(sql, db)
    if checks is None:
        return None
    def look_up(query):
        reason = validate(query, db)
        if reason:
            raise ValueError(f"blocked by validator: {reason}")
        return [row[0] for row in run(add_limit(query, db), db)]
    who, tags = checks
    if not look_up(who):
        return NO_COMPANY.format(names="\n".join(f"- {n}" for n in look_up("SELECT name FROM companies ORDER BY name")))
    found = look_up(tags)
    if not found:
        return None                                    # no data at all for that period: an honest "no data"
    labels = {row["tag"]: row["label"] for row in load_index()}
    return NO_TAG.format(lines="\n".join(f"- {t} | {labels.get(t, '')}" for t in sorted(found)))


def second_try(question, sql, rows, ask_again, db=DEFAULT_DB, run=run_query):
    """Return (sql, rows, tried). ask_again(question, sql, message, db) is the model call.
    Whatever goes wrong here, the first (empty) result stays: a second try must never make things worse."""
    tried = False
    try:
        message = why_empty(sql, db, run)
        if message is None:
            return sql, rows, tried
        tried = True
        new_sql = clean_sql(ask_again(question, sql, message, db) or "")
        if "CANNOT_ANSWER" in new_sql or validate(new_sql, db):
            return sql, rows, tried
        new_sql = add_limit(new_sql, db)
        new_rows = run(new_sql, db)
        if not no_data(new_rows):
            return new_sql, new_rows, tried
    except Exception as e:
        print("  second try failed:", type(e).__name__, (str(e).splitlines() or [""])[0], file=sys.stderr)
    return sql, rows, tried
