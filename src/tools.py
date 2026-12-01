# V2 step 2a: the three tools of the agent mode. The workflow puts the whole schema in the prompt and asks
# for one SQL; the agent instead looks things up with these tools and decides when it knows enough.
# The model only ever sends a tool name + arguments; this file runs them. It never gets a connection,
# and the database is fixed by the caller (the model can't pick another one).
# Safety: run_query goes through the same three layers as the workflow
#   layer 2 validate() -> add_limit -> layer 3 run_sql (read-only role, read-only transaction, 5 s limit).
import json

from databases import DEFAULT_DB, get
from present import column_names
from validate import MAX_ROWS, add_limit, validate

ROWS_SHOWN = 20   # rows of a result sent back to the model; enough to see values, small enough to keep tokens down

# Tool definitions sent to the API. strict: the API makes the model's arguments match the schema exactly.
TOOLS = [
    {
        "name": "list_tables",
        "description": "List the tables you may query in this database and what one row of each table means. "
                       "Call this first.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "describe_table",
        "description": "Show one table's columns (name, type, meaning) and its primary and foreign keys. "
                       "Call it for every table you plan to use in SQL.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"table": {"type": "string", "description": "a table name from list_tables"}},
            "required": ["table"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_query",
        "description": f"Run one read-only SELECT and see the first {ROWS_SHOWN} rows. Use it to check real values "
                       "(for example how a name is spelled, or which dates exist) or to test a query before your "
                       "final answer. Only one SELECT is allowed; other statements, unknown functions and tables "
                       f"not in list_tables are blocked. At most {MAX_ROWS} rows are read.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "one SELECT statement"}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    """A refusal by the tool itself (unknown table, blocked SQL). Its message goes back to the model."""


# The database catalog (tables, columns, keys of the allowed tables), read once per database and kept.
# Same rows that introspect.describe() turns into the workflow's prompt.
CATALOG = {}

def catalog(db):
    if db not in CATALOG:
        from introspect import fetch, fetch_mysql   # imported here: needs a database driver (CI has none)
        cfg = get(db)
        CATALOG[db] = fetch_mysql(cfg) if cfg["dialect"] == "mysql" else \
            fetch(cfg["url"], cfg["schema"], cfg["allowed_tables"])
    return CATALOG[db]


def run_sql(sql, db):
    from db import run_sql as run    # imported here for the same reason; tests replace this function
    return run(sql, db)


def list_tables(db=DEFAULT_DB):
    table_rows, _, _ = catalog(db)
    lines = ["Tables you can query (call describe_table for their columns):"]
    for name, table_type, comment in table_rows:
        kind = " (view)" if table_type == "VIEW" else ""
        lines.append(f"- {name}{kind}: {comment or 'no description'}")
    return "\n".join(lines)


def describe_table(table, db=DEFAULT_DB):
    if table not in get(db)["allowed_tables"]:      # also hides tables that exist but are not allowed
        raise ToolError(f"unknown table: {table}. Call list_tables to see the tables you can use.")
    from introspect import format_schema
    table_rows, column_rows, key_rows = catalog(db)
    return format_schema([r for r in table_rows if r[0] == table],
                         [r for r in column_rows if r[0] == table],
                         [r for r in key_rows if r[0] == table])


def run_query(sql, db=DEFAULT_DB):
    reason = validate(sql, db)                      # layer 2: blocked SQL never reaches the database
    if reason:
        raise ToolError(f"blocked by validator: {reason}")
    sql = add_limit(sql, db)
    rows = run_sql(sql, db)                         # layer 3
    if not rows:
        return "rows: 0"
    more = f" (the {MAX_ROWS}-row limit was reached; there may be more)" if len(rows) >= MAX_ROWS else ""
    lines = [f"columns: {', '.join(column_names(sql, len(rows[0]), get(db)['dialect']))}",
             f"rows: {len(rows)}{more}, showing the first {min(len(rows), ROWS_SHOWN)}"]
    lines += [json.dumps(list(row), default=str, ensure_ascii=False) for row in rows[:ROWS_SHOWN]]
    return "\n".join(lines)


def execute(name, args, db=DEFAULT_DB):
    """Run one tool call from the model. Returns (text, is_error). An error is sent back to the model as the
    tool result (is_error=True), so it can read it and try again; this replaces the workflow's repair step."""
    try:
        if name == "list_tables":
            return list_tables(db), False
        if name == "describe_table":
            return describe_table(args["table"], db), False
        if name == "run_query":
            return run_query(args["sql"], db), False
        return f"unknown tool: {name}", True
    except ToolError as e:
        return str(e), True
    except Exception as e:                          # database errors, e.g. a misspelled column
        return f"{type(e).__name__}: {(str(e).splitlines() or [''])[0]}", True
