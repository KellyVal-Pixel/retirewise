"""RetireWise FastAPI back end.

Run:  uvicorn backend.main:app --reload
Docs: http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend import ai, market
from backend.auth import (bearer, create_session, end_session, get_current_user, hash_password,
                          scenario_limit, verify_password)
from backend.calculator import RetirementInputs, project
from backend.database import Scenario, User, get_db, init_db
from backend.schemas import (ChatRequest, Credentials, ExplainRequest, LoginRequest,
                             MarketCycleRequest,
                             ProjectionRequest, ProjectionResponse, SaveScenarioRequest,
                             ScenarioRequest)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="RetireWise API", version="0.2.0", lifespan=lifespan)


def run_projection(req: ProjectionRequest) -> dict:
    try:
        return asdict(project(RetirementInputs(**req.model_dump())))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def account_info(user: User) -> dict:
    limit = scenario_limit(user)
    return {
        "username": user.username,
        "plan": user.plan,
        "scenario_count": len(user.scenarios),
        "scenario_limit": limit,                         # None means unlimited
        "openai_enabled": user.plan == "premium" and ai.openai_available(),
    }


# ---- Public ----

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


@app.get("/market-history")
def market_history():
    """Real 5- and 10-year S&P 500 cycles (1928-2025) and slider presets."""
    return market.history()


@app.post("/market-cycle")
def market_cycle(req: MarketCycleRequest):
    """The plan vs. the same plan if the market averages market_return for one cycle."""
    run_projection(req.inputs)  # validates ages etc.
    return market.compare(req.inputs.model_dump(), req.market_return, req.cycle_years)


# ---- Accounts ----

@app.post("/auth/register", status_code=201)
def register(req: Credentials, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == req.username).first():
        raise HTTPException(status_code=409, detail="That username is already taken.")
    user = User(username=req.username, password_hash=hash_password(req.password), plan="free")
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups with the same name at the same moment
        db.rollback()
        raise HTTPException(status_code=409, detail="That username is already taken.")
    db.refresh(user)
    return {"token": create_session(db, user), "account": account_info(user)}


@app.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == req.username.strip().lower()).first()
    if user is None or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    return {"token": create_session(db, user), "account": account_info(user)}


@app.post("/auth/logout", status_code=204)
def logout(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
           db: Session = Depends(get_db)):
    if creds:
        end_session(db, creds.credentials)
    return Response(status_code=204)


@app.get("/me")
def me(user: User = Depends(get_current_user)):
    return account_info(user)


@app.post("/me/upgrade")
def upgrade(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Demo upgrade to Premium. A real app would confirm a payment first."""
    user.plan = "premium"
    db.commit()
    return account_info(user)


@app.post("/me/downgrade")
def downgrade(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Switch back to Free. Existing scenarios are kept, but no new ones over the limit."""
    user.plan = "free"
    db.commit()
    return account_info(user)


# ---- Assistant (local for Free, OpenAI for Premium) ----

@app.post("/explain")
def explain(req: ExplainRequest, user: User = Depends(get_current_user)):
    return ai.explain(req.inputs.model_dump(), req.result.model_dump(),
                      premium=user.plan == "premium")


@app.post("/chat")
def chat(req: ChatRequest, user: User = Depends(get_current_user)):
    """'Ask RetireWise' assistant. The client sends the conversation each turn."""
    result = run_projection(req.inputs)
    return ai.chat_reply([m.model_dump() for m in req.messages], req.inputs.model_dump(),
                         result, premium=user.plan == "premium")


# ---- Saved scenarios (each user sees only their own) ----

@app.post("/scenarios", status_code=201)
def save_scenario(req: SaveScenarioRequest, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    limit = scenario_limit(user)
    if limit is not None and len(user.scenarios) >= limit:
        raise HTTPException(
            status_code=403,
            detail=f"Free accounts can save up to {limit} scenarios. "
                   "Delete one or upgrade to Premium for unlimited scenarios.")
    row = Scenario(user_id=user.id, name=req.name, inputs=req.inputs.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name}


@app.get("/scenarios")
def list_scenarios(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (db.query(Scenario).filter(Scenario.user_id == user.id)
            .order_by(Scenario.created_at.desc(), Scenario.id.desc()).all())
    return [{"id": r.id, "name": r.name, "inputs": r.inputs} for r in rows]


@app.delete("/scenarios/{scenario_id}", status_code=204)
def delete_scenario(scenario_id: int, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    row = db.query(Scenario).filter(Scenario.id == scenario_id,
                                    Scenario.user_id == user.id).first()
    if row is None:  # also covers someone else's scenario
        raise HTTPException(status_code=404, detail="Scenario not found.")
    db.delete(row)
    db.commit()
    return Response(status_code=204)
