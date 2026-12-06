# V2 step 2b: the agent loop, tested without the API or a database (CI has neither).
# call_model is replaced by a script of fake responses, and the tools by a fake execute(), so these tests
# check the harness itself: what goes back to the model, when the loop stops, and that the final SQL
# still goes through the safety layers.
from types import SimpleNamespace

import pytest
import agent


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)

def reply(stop_reason, *content):
    return SimpleNamespace(stop_reason=stop_reason, content=list(content))

def text(s):
    return SimpleNamespace(type="text", text=s)


@pytest.fixture
def fake(monkeypatch):
    """Script the model's responses; record what the loop sends; fake tools that echo their call."""
    state = {"responses": [], "sent": []}
    def call_model(messages, db):
        state["sent"].append([m.copy() for m in messages])   # the conversation as it was at this call
        return state["responses"].pop(0)
    def execute(name, args, db):
        if name == "run_query" and "DROP" in args["sql"]:
            return "blocked by validator: only SELECT is allowed", True
        return f"result of {name} on {db}", False
    monkeypatch.setattr(agent, "call_model", call_model)
    monkeypatch.setattr(agent, "execute", execute)
    return state


def test_loop_runs_the_tools_and_returns_the_final_sql(fake):
    fake["responses"] = [
        reply("tool_use", text("Let me look."), tool_use("t1", "list_tables", {})),
        reply("tool_use", tool_use("t2", "describe_table", {"table": "film"}),
                          tool_use("t3", "describe_table", {"table": "actor"})),   # two tools in one turn
        reply("end_turn", text('{"sql": "SELECT title FROM film"}')),
    ]
    sql, trace = agent.run_agent("Which films?", db="sakila")
    assert sql == "SELECT title FROM film"
    assert [t[0] for t in trace] == ["list_tables", "describe_table", "describe_table"]
    # 3rd call: the model's tool turn, then one user turn holding both results, each matched by tool_use_id
    last = fake["sent"][2]
    assert last[-2]["role"] == "assistant"
    results = last[-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t2", "t3"]
    assert results[0] == {"type": "tool_result", "tool_use_id": "t2",
                          "content": "result of describe_table on sakila", "is_error": False}


def test_a_blocked_query_goes_back_as_an_error_and_the_agent_continues(fake):
    fake["responses"] = [
        reply("tool_use", tool_use("t1", "run_query", {"sql": "DROP TABLE film"})),
        reply("end_turn", text('{"sql": "CANNOT_ANSWER"}')),
    ]
    sql, trace = agent.run_agent("Delete the films")
    assert sql == "CANNOT_ANSWER"
    assert trace == [("run_query", {"sql": "DROP TABLE film"}, True)]
    assert fake["sent"][1][-1]["content"][0]["is_error"] is True


def test_the_agent_is_stopped_after_max_steps(fake):
    fake["responses"] = [reply("tool_use", tool_use(f"t{i}", "list_tables", {})) for i in range(20)]
    with pytest.raises(agent.AgentError) as stopped:
        agent.run_agent("loop forever")
    assert len(fake["sent"]) == agent.MAX_STEPS + 1     # the call that asked for one tool too many is not served
    assert stopped.value.steps == agent.MAX_STEPS        # the eval logs 8 tool calls, not 0


def test_an_api_refusal_returns_none(fake):
    fake["responses"] = [reply("refusal")]
    assert agent.run_agent("something harmful") == (None, [])


def test_answer_runs_the_final_sql_through_the_safety_layers(fake, monkeypatch):
    ran = []
    monkeypatch.setattr(agent, "run_sql", lambda sql, d: ran.append(sql) or [("ACADEMY DINOSAUR",)])
    fake["responses"] = [reply("end_turn", text('{"sql": "SELECT title FROM film"}'))]
    sql, rows, steps = agent.answer("Which films?", db="sakila")
    assert "LIMIT 1000" in sql and ran == [sql] and rows == [("ACADEMY DINOSAUR",)] and steps == 0


def test_answer_blocks_a_final_sql_the_validator_rejects(fake, monkeypatch):
    monkeypatch.setattr(agent, "run_sql", lambda sql, d: pytest.fail("blocked SQL reached the database"))
    fake["responses"] = [reply("end_turn", text('{"sql": "SELECT password FROM mysql.user"}'))]
    with pytest.raises(ValueError, match="blocked by validator"):
        agent.answer("Show passwords", db="sakila")


def test_answer_cannot_answer_has_no_rows(fake):
    fake["responses"] = [reply("end_turn", text('{"sql": "CANNOT_ANSWER"}'))]
    assert agent.answer("What do customers think?", db="sakila") == ("CANNOT_ANSWER", None, 0)


def test_system_prompt_has_the_rules_but_no_schema():
    prompt = agent.system_for("sakila")
    assert "PostgreSQL-only syntax such as ILIKE" in prompt      # from docs/sakila_rules.md
    assert "list_tables" in prompt and "MySQL database" in prompt
    assert "Two checks are required" in prompt and "0 rows" in prompt     # V2 2d+: value check + empty-result check
    assert "| column |" not in prompt                            # no schema table: the agent looks it up
