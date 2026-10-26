"""RetireWise FastAPI back end.

Run:  uvicorn backend.main:app --reload
Docs: http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from backend import ai
from backend.calculator import RetirementInputs, project
from backend.database import Scenario, get_db, init_db
from backend.schemas import (ChatRequest, ExplainRequest, ProjectionRequest, ProjectionResponse,
                             SaveScenarioRequest, ScenarioRequest)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="RetireWise API", version="0.1.0", lifespan=lifespan)


def run_projection(req: ProjectionRequest) -> dict:
    try:
        return asdict(project(RetirementInputs(**req.model_dump())))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/projection", response_model=ProjectionResponse)
def projection(req: ProjectionRequest):
    return run_projection(req)


@app.post("/scenario")
def compare_scenarios(req: ScenarioRequest):
    base = run_projection(req.baseline)
    what_if = run_projection(req.what_if)
    return {"baseline": base, "what_if": what_if,
            "difference": round(what_if["final_balance"] - base["final_balance"], 2)}


@app.post("/explain")
def explain(req: ExplainRequest):
    return {"explanation": ai.explain(req.inputs.model_dump(), req.result.model_dump())}


@app.post("/chat")
def chat(req: ChatRequest):
    """'Ask RetireWise' assistant. The client sends the conversation each turn."""
    result = run_projection(req.inputs)
    return {"reply": ai.chat_reply(req.messages[-1].content, req.inputs.model_dump(), result)}


@app.post("/scenarios", status_code=201)
def save_scenario(req: SaveScenarioRequest, db: Session = Depends(get_db)):
    row = Scenario(name=req.name, inputs=req.inputs.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name}


@app.get("/scenarios")
def list_scenarios(db: Session = Depends(get_db)):
    rows = db.query(Scenario).order_by(Scenario.created_at.desc()).all()
    return [{"id": r.id, "name": r.name, "inputs": r.inputs} for r in rows]
