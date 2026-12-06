# V2 step 2b: agent mode, next to the workflow (evaluate.answer). The workflow puts the whole schema in the
# prompt and asks for one SQL. Here the model gets no schema: it looks tables up with the tools in tools.py,
# can test queries, and decides by itself when it knows enough. This file is the harness: the loop that
# calls the model, runs the tools it asks for, sends the results back, and stops it.
# The final answer has the same form as the workflow's ({"sql": ...} or CANNOT_ANSWER), and the program runs
# that SQL through the same three safety layers, so the grader and the eval treat both modes the same way.
import sys
import time

from databases import DEFAULT_DB, get
from grader import clean_sql, sql_from_reply
from tools import TOOLS, execute, run_sql   # run_sql: imports the database driver only when called
from validate import add_limit, validate

MAX_STEPS = 8    # most tool calls per question; past this the agent is stopped (a loop must not spend without limit)

INSTRUCTIONS = """You answer questions about a {dialect_name} database by writing one SQL query.
You are not given the schema. Look it up with the tools: list_tables first, then describe_table for each table you \
need. Use run_query to check real values (for example how a name is stored, or which dates exist) or to test your \
query.
Two checks are required, not optional:
- Before you filter on a text value from the question (a name, place, category or code), use run_query to see how \
that value is actually stored. The stored form may differ from the question's words.
- Run your final query with run_query first. If it returns 0 rows or only NULL, find out why before you answer.
When you are sure, stop calling tools and give your final answer: one SQL SELECT statement (the program runs it \
again to show the result), or exactly CANNOT_ANSWER. In the rules below, "the tables and columns described above" \
means the ones the tools showed you.

"""

PROMPTS = {}

def system_for(db):
    """Agent system prompt: how to work + the same rules doc as the workflow, but no schema."""
    if db not in PROMPTS:
        cfg = get(db)
        rules = open(cfg["rules_doc"], encoding="utf-8").read()
        PROMPTS[db] = INSTRUCTIONS.format(dialect_name=cfg["dialect_name"]) + rules
    return PROMPTS[db]


class AgentError(Exception):
    """The agent was stopped (too many tool calls). steps = tool calls it made before the stop, so the eval
    can still count them (the trace is lost when the exception is raised)."""
    def __init__(self, message, steps):
        super().__init__(message)
        self.steps = steps


def call_model(messages, db):
    """One API call with the tools. Same model, effort and final-answer format as the workflow (ask.py).
    ask is imported here: it creates the API client, which needs the anthropic package and .env (CI has neither),
    so the loop below can be tested with a fake call_model."""
    from ask import EFFORT, MODEL, SQL_FORMAT, USAGE, client
    start = time.perf_counter()
    response = client.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=system_for(db),
        tools=TOOLS,
        messages=messages,
        output_config={"effort": EFFORT, "format": SQL_FORMAT},   # the format applies to the final text reply
    )
    USAGE["calls"] += 1
    USAGE["input_tokens"] += response.usage.input_tokens
    USAGE["output_tokens"] += response.usage.output_tokens
    USAGE["seconds"] += time.perf_counter() - start
    return response


def run_agent(question, db=DEFAULT_DB, log=None):
    """The agent loop. Returns (reply, trace).
    reply: the final SQL, CANNOT_ANSWER, or None if the API refused. trace: one (tool, input, is_error) per tool call.
    log: optional function called with each step, e.g. print, to watch the agent work."""
    messages = [{"role": "user", "content": question}]
    trace = []
    while True:
        response = call_model(messages, db)
        if response.stop_reason == "refusal":          # refused by the model's safety rules: no SQL
            return None, trace
        if response.stop_reason != "tool_use":         # end_turn: the final answer (a cut-off max_tokens reply
            text = "".join(b.text for b in response.content if b.type == "text")   # is caught by the validator)
            return sql_from_reply(text), trace
        # the model asked for one or more tools: keep its turn in the conversation, run each tool, send results back
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            if len(trace) >= MAX_STEPS:
                raise AgentError(f"stopped after {MAX_STEPS} tool calls", len(trace))
            text, is_error = execute(block.name, block.input, db)   # db is ours, never the model's choice
            trace.append((block.name, block.input, is_error))
            if log:
                lines = text.splitlines() or [""]
                shown = " | ".join(lines[:2]) if is_error or block.name == "run_query" else f"{len(lines)} lines"
                log(f"  step {len(trace)}: {block.name} {block.input} -> {'ERROR ' if is_error else ''}{shown[:160]}")
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": is_error})
        messages.append({"role": "user", "content": results})


def answer(question, db=DEFAULT_DB, log=None):
    """Agent counterpart of evaluate.answer. Returns (sql, rows, steps); rows is None for CANNOT_ANSWER.
    The final SQL goes through the same three layers. No repair loop: the agent could test its SQL with run_query."""
    reply, trace = run_agent(question, db, log)
    sql = clean_sql(reply or "")
    if "CANNOT_ANSWER" in sql:
        return sql, None, len(trace)
    reason = validate(sql, db)                         # layer 2
    if reason:
        raise ValueError(f"blocked by validator: {reason}")
    sql = add_limit(sql, db)
    return sql, run_sql(sql, db), len(trace)          # layer 3


if __name__ == "__main__":
    # try one question: python src/agent.py sakila "Which category earned the most?"   (db is optional, default sec)
    db, question = (sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else (DEFAULT_DB, sys.argv[1])
    from ask import MODEL, USAGE
    from evaluate import PRICES
    sql, rows, steps = answer(question, db, log=print)
    print("SQL:", sql)
    print("rows:", rows[:10] if rows is not None else None)
    price_in, price_out = PRICES.get(MODEL, (float("nan"), float("nan")))
    cost = USAGE["input_tokens"] / 1e6 * price_in + USAGE["output_tokens"] / 1e6 * price_out
    print(f"tool calls: {steps}  API calls: {USAGE['calls']}  tokens in/out: {USAGE['input_tokens']:,}/"
          f"{USAGE['output_tokens']:,}  cost: ${cost:.4f}  model time: {USAGE['seconds']:.1f} s")
