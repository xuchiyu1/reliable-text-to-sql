# Safety layer 2: check Claude's SQL before it runs (requirements §6)
import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from databases import DEFAULT_DB, get

# which tables are allowed now comes from databases.py (per database)
FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create)   # statements that change data
# Functions: deny by default. sqlglot knows standard SQL functions (COUNT, ROUND, NULLIF, EXTRACT, LAG...)
# as typed nodes; anything it doesn't know becomes exp.Anonymous. Postgres admin/system functions
# (pg_sleep, lo_export, pg_terminate_backend...) all land there, so we block every Anonymous function
# instead of keeping a blacklist that is always one function short.
ALLOWED_UNKNOWN_FUNCS = set()   # add a name here only if a real question needs it and it is harmless

def real_name(identifier):
    """The name Postgres looks up: unquoted names are folded to lower case, quoted names are kept."""
    return identifier.name if identifier.quoted else identifier.name.lower()


def cte_references(tree):
    """Ids of the table nodes that read a CTE. Every other table node is a real table."""
    refs = set()
    for scope in traverse_scope(tree):                            # one scope per SELECT
        for node, source in scope.selected_sources.values():      # what this SELECT reads from
            if not (isinstance(node, exp.Table) and isinstance(source, Scope) and source.is_cte):
                continue                                          # real table or subquery
            cte = source.expression.find_ancestor(exp.CTE)
            if real_name(node.this) == real_name(cte.args["alias"].this):   # "PG_ROLES" is not PG_ROLES
                refs.add(id(node))
    return refs


def validate(sql, db=DEFAULT_DB):
    """Return None if the SQL is allowed, otherwise the reason it was blocked."""
    cfg = get(db)
    try:
        trees = sqlglot.parse(sql, read=cfg["dialect"])
    except sqlglot.errors.ParseError as e:
        return f"cannot parse SQL: {e}"
    trees = [t for t in trees if t is not None]      # a trailing semicolon can add an empty statement
    if len(trees) != 1:
        return "only one statement is allowed"       # stops "SELECT ...; DROP ..."
    tree = trees[0]
    if not isinstance(tree, exp.Query):              # SELECT, WITH...SELECT and UNION are all Query
        return "only SELECT is allowed"
    if tree.find(*FORBIDDEN):                        # catches a DELETE hidden in a subquery
        return "data-changing statement inside query"
    for func in tree.find_all(exp.Anonymous):             # sqlglot puts functions it doesn't know under Anonymous
        if func.name.lower() not in ALLOWED_UNKNOWN_FUNCS:
            return f"function not allowed: {func.name}"
    for column in tree.find_all(exp.Column):         # TABLE x means SELECT * FROM x, but sqlglot reads a column named TABLE
        if column.name.lower() == "table" and not column.this.quoted:
            return "TABLE shorthand is not allowed"
    for cte in tree.find_all(exp.CTE):               # a CTE may not reuse the name of a real or system table
        name = cte.alias.lower()
        if name in cfg["allowed_tables"] or name.startswith("pg_"):
            return f"CTE name not allowed: {cte.alias}"
    try:
        cte_refs = cte_references(tree)
    except sqlglot.errors.SqlglotError as e:         # names can't be resolved: block, don't guess
        return f"cannot resolve table names: {e}"
    for table in tree.find_all(exp.Table):
        if table.db and table.db != cfg["schema"]:       # only this schema; blocks other_schema.companies
            return f"schema not allowed: {table.db}"
        if id(table) not in cte_refs and table.name not in cfg["allowed_tables"]:
            return f"table not allowed: {table.name}"
    return None
MAX_ROWS = 1000   # avoid returning huge results that blow up memory and tokens

def add_limit(sql, db=DEFAULT_DB):
    """Append LIMIT 1000 if the SQL has no LIMIT; leave it unchanged otherwise."""
    dialect = get(db)["dialect"]
    tree = sqlglot.parse_one(sql, read=dialect)
    if tree.args.get("limit") is None:
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect=dialect)
