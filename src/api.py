# HTTP entry point: POST /ask returns the answer as JSON (V1.1 Step 2)
import os

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from guard import key_ok, RateLimiter
from present import column_names, describe_periods
from evaluate import answer
import agent                               # V2: agent mode
from databases import DATABASES, DEFAULT_DB

API_KEY = os.environ.get("APP_API_KEY", "")                         # shared secret; empty = /ask refuses everyone
LIMIT = RateLimiter(int(os.environ.get("ASK_PER_MINUTE", "10")), 60)  # caps API spend if the key leaks

app = FastAPI(title="Reliable Text-to-SQL")
MODES = ("workflow", "agent")              # V2: schema in the prompt (default) / agent looks it up with tools


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    db: str = DEFAULT_DB                    # V1.3: which database to ask ("sec" or "sakila"); old clients send no db
    mode: str = "workflow"                  # V2: "workflow" or "agent"; old clients send no mode


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask")
def ask_endpoint(req: AskRequest, x_api_key: str | None = Header(default=None)):
    # check the key first, so requests without it can't use up the rate limit
    if not key_ok(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="missing or wrong X-API-Key header")
    if req.db not in DATABASES:             # checked before the rate limit: a typo shouldn't use up a slot
        raise HTTPException(status_code=400, detail=f"unknown db; choose one of: {', '.join(sorted(DATABASES))}")
    if req.mode not in MODES:               # same rule as db: a typo shouldn't use up a slot
        raise HTTPException(status_code=400, detail=f"unknown mode; choose one of: {', '.join(MODES)}")
    cfg = DATABASES[req.db]
    if not LIMIT.allow():
        raise HTTPException(status_code=429, detail="too many questions, try again in a minute")
    try:
        if req.mode == "agent":
            sql, rows, steps = agent.answer(req.question, req.db)
            work = {"tool_calls": steps}    # how many tools the agent called
        else:
            sql, rows, fixes = answer(req.question, req.db)
            work = {"fixes": fixes}         # how many repairs the workflow needed
    except Exception as e:                  # still failing after 2 repairs, blocked, or agent stopped after 8 tool calls
        return {"status": "error", "message": str(e).split("\n")[0]}
    if rows is None:                        # Claude replied CANNOT_ANSWER
        return {"status": "cannot_answer", "db": req.db, "message": cfg["cannot_answer"]}
    if not rows:                            # empty result != 0
        return {"status": "empty", "db": req.db, "sql": sql, "rows": [],
                "message": "No matching data found (missing, not 0)."}
    columns = column_names(sql, len(rows[0]), cfg["dialect"])
    return {"status": "ok", "db": req.db, "mode": req.mode, "sql": sql,
            "columns": columns, "rows": rows,
            # e.g. ["single quarter ended 2025-09-30"]; [] = not in the result, or a database without periods (Sakila)
            "periods": describe_periods(columns, rows) if cfg["periods"] else [],
            **work}