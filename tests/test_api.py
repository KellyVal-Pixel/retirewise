"""Automated API tests with HTTPX (via FastAPI's TestClient, which is built on HTTPX)."""
import os
import uuid

os.environ["DATABASE_URL"] = "sqlite:///./test_retirewise.db"
for _var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT"):
    os.environ.pop(_var, None)  # tests never call the real Gemini

import pytest
from fastapi.testclient import TestClient

import backend.auth
from backend.main import app

backend.auth.PBKDF2_ITERATIONS = 1_000  # fast hashing for tests only

PAYLOAD = dict(current_age=30, retirement_age=65, current_savings=10_000,
               annual_salary=60_000, contribution_rate=0.06,
               employer_match_rate=0.5, employer_match_cap=0.06,
               annual_return=0.06, salary_growth=0.02, retirement_goal=1_000_000)
PASSWORD = "correct-horse-9"


@pytest.fixture(scope="module")
def client():
    if os.path.exists("test_retirewise.db"):
        os.remove("test_retirewise.db")
    with TestClient(app) as c:
        yield c
    if os.path.exists("test_retirewise.db"):
        os.remove("test_retirewise.db")


def new_user(client, plan="free"):
    """Register a fresh user; returns (username, auth headers)."""
    username = f"user_{uuid.uuid4().hex[:8]}"
    r = client.post("/auth/register", json={"username": username, "password": PASSWORD})
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    if plan == "premium":
        assert client.post("/me/upgrade", headers=headers).json()["plan"] == "premium"
    return username, headers


@pytest.fixture
def auth(client):
    return new_user(client)[1]


# ---- Calculations (no login needed) ----

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_projection_returns_expected_fields(client):
    r = client.post("/projection", json=PAYLOAD)
    assert r.status_code == 200
    body = r.json()
    assert {"final_balance", "gap", "on_track", "yearly"} <= body.keys()
    assert len(body["yearly"]) == 35


def test_projection_rejects_bad_input(client):
    assert client.post("/projection", json={**PAYLOAD, "contribution_rate": 2}).status_code == 422


def test_projection_rejects_bad_ages(client):
    r = client.post("/projection", json={**PAYLOAD, "current_age": 70, "retirement_age": 65})
    assert r.status_code == 422


def test_scenario_difference(client):
    what_if = {**PAYLOAD, "contribution_rate": 0.10}
    r = client.post("/scenario", json={"baseline": PAYLOAD, "what_if": what_if}).json()
    assert r["difference"] > 0


# ---- Accounts ----

def test_register_starts_on_free_plan(client):
    _, headers = new_user(client)
    me = client.get("/me", headers=headers).json()
    assert me["plan"] == "free" and me["scenario_limit"] == 3 and me["scenario_count"] == 0


def test_usernames_are_case_insensitive_and_unique(client):
    username, _ = new_user(client)
    r = client.post("/auth/register", json={"username": username.upper(), "password": PASSWORD})
    assert r.status_code == 409


def test_login_with_correct_password(client):
    username, _ = new_user(client)
    r = client.post("/auth/login", json={"username": username.upper(), "password": PASSWORD})
    assert r.status_code == 200 and r.json()["token"]


@pytest.mark.parametrize("username, password", [
    ("nobody_here", PASSWORD),          # unknown user
    (None, "wrong-password-1"),         # known user, wrong password
])
def test_login_failures_give_same_message(client, username, password):
    known, _ = new_user(client)
    r = client.post("/auth/login", json={"username": username or known, "password": password})
    assert r.status_code == 401
    assert r.json()["detail"] == "Incorrect username or password."


@pytest.mark.parametrize("creds", [
    {"username": "ab", "password": PASSWORD},             # username too short
    {"username": "has space", "password": PASSWORD},      # invalid character
    {"username": "valid_name", "password": "short"},      # password too short
])
def test_register_validation(client, creds):
    assert client.post("/auth/register", json=creds).status_code == 422


def test_password_is_not_stored_in_plain_text(client):
    from backend.database import SessionLocal, User
    username, _ = new_user(client)
    with SessionLocal() as db:
        stored = db.query(User).filter(User.username == username).one().password_hash
    assert PASSWORD not in stored and stored.startswith("pbkdf2_sha256$")


def test_protected_endpoints_require_login(client):
    result = client.post("/projection", json=PAYLOAD).json()
    assert client.get("/me").status_code == 401
    assert client.get("/scenarios").status_code == 401
    assert client.post("/explain", json={"inputs": PAYLOAD, "result": result}).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get("/me", headers=bad).status_code == 401


def test_logout_ends_the_session(client):
    _, headers = new_user(client)
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/me", headers=headers).status_code == 401


# ---- Plans and saved scenarios ----

def save(client, headers, name="Plan"):
    return client.post("/scenarios", json={"name": name, "inputs": PAYLOAD}, headers=headers)


def test_free_plan_limited_to_three_scenarios(client, auth):
    for i in range(3):
        assert save(client, auth, f"Plan {i}").status_code == 201
    r = save(client, auth, "Plan 4")
    assert r.status_code == 403
    assert "up to 3" in r.json()["detail"]
    assert len(client.get("/scenarios", headers=auth).json()) == 3


def test_deleting_frees_a_slot(client, auth):
    ids = [save(client, auth, f"Plan {i}").json()["id"] for i in range(3)]
    assert client.delete(f"/scenarios/{ids[0]}", headers=auth).status_code == 204
    assert save(client, auth, "Replacement").status_code == 201


def test_premium_has_unlimited_scenarios(client):
    _, headers = new_user(client, plan="premium")
    for i in range(6):
        assert save(client, headers, f"Plan {i}").status_code == 201
    me = client.get("/me", headers=headers).json()
    assert me["scenario_limit"] is None and me["scenario_count"] == 6


def test_downgrade_keeps_scenarios_but_blocks_new_ones(client):
    _, headers = new_user(client, plan="premium")
    for i in range(4):
        save(client, headers, f"Plan {i}")
    client.post("/me/downgrade", headers=headers)
    assert len(client.get("/scenarios", headers=headers).json()) == 4
    assert save(client, headers).status_code == 403


def test_users_only_see_and_delete_their_own_scenarios(client):
    _, alice = new_user(client)
    _, bob = new_user(client)
    alice_id = save(client, alice, "Alice plan").json()["id"]
    assert client.get("/scenarios", headers=bob).json() == []
    assert client.delete(f"/scenarios/{alice_id}", headers=bob).status_code == 404
    assert len(client.get("/scenarios", headers=alice).json()) == 1


# ---- Assistant: built-in for Free, OpenAI for Premium ----

def chat(client, headers, messages, inputs=PAYLOAD):
    return client.post("/chat", json={"messages": messages, "inputs": inputs}, headers=headers)


def test_explain_free_uses_builtin(client, auth):
    result = client.post("/projection", json=PAYLOAD).json()
    body = client.post("/explain", json={"inputs": PAYLOAD, "result": result}, headers=auth).json()
    assert body["source"] == "local" and "projected" in body["explanation"]


def test_chat_reply_uses_users_numbers(client, auth):
    r = chat(client, auth, [{"role": "user", "content": "Am I on track?"}])
    assert r.status_code == 200
    assert r.json()["source"] == "local"
    assert "$1,000,000" in r.json()["reply"]


def test_chat_match_advice_when_under_cap(client, auth):
    msgs = [{"role": "user", "content": "Am I getting my employer match?"}]
    r = chat(client, auth, msgs, inputs={**PAYLOAD, "contribution_rate": 0.03})
    assert "full match" in r.json()["reply"]


def test_chat_answers_latest_question_in_multi_turn_history(client, auth):
    msgs = [{"role": "user", "content": "Am I on track?"},
            {"role": "assistant", "content": "Not yet."},
            {"role": "user", "content": "What about retiring later?"}]
    assert "retire in" in chat(client, auth, msgs).json()["reply"]


@pytest.mark.parametrize("messages", [
    [],                                                   # no messages
    [{"role": "user", "content": ""}],                    # blank question
    [{"role": "user", "content": "   "}],                 # whitespace only
    [{"role": "assistant", "content": "hello"}],          # last message not from user
])
def test_chat_rejects_invalid_requests(client, auth, messages):
    assert chat(client, auth, messages).status_code == 422


class FakeGemini:
    """Stands in for google.genai.Client so tests need no key and cost nothing."""
    calls = []        # (system_instruction, [(role, text), ...]) per request
    clients = []      # constructor kwargs, to check API key vs. Vertex AI
    fail = False

    def __init__(self, **kwargs):
        FakeGemini.clients.append(kwargs)
        self.models = self

    def generate_content(self, model, contents, config):
        if FakeGemini.fail:
            raise RuntimeError("network down")
        FakeGemini.calls.append((config.system_instruction,
                                 [(c.role, c.parts[0].text) for c in contents]))
        return type("R", (), {"text": "Gemini answer"})

    def close(self):
        pass


@pytest.fixture
def fake_gemini(monkeypatch):
    from google import genai
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(genai, "Client", FakeGemini)
    FakeGemini.calls, FakeGemini.clients, FakeGemini.fail = [], [], False
    return FakeGemini


def test_premium_chat_uses_gemini_with_full_history(client, fake_gemini):
    _, headers = new_user(client, plan="premium")
    msgs = [{"role": "user", "content": "Am I on track?"},
            {"role": "assistant", "content": "Not yet."},
            {"role": "user", "content": "What should I change first?"}]
    body = chat(client, headers, msgs).json()
    assert body == {"reply": "Gemini answer", "source": "gemini", "notice": None}
    system, turns = fake_gemini.calls[-1]
    assert "RetireWise assistant" in system and "1000000" in system
    # Every earlier turn is sent; Gemini calls the assistant "model"
    assert turns == [("user", "Am I on track?"), ("model", "Not yet."),
                     ("user", "What should I change first?")]
    assert fake_gemini.clients[-1]["api_key"] == "test-key"


def test_premium_explain_uses_gemini(client, fake_gemini):
    _, headers = new_user(client, plan="premium")
    result = client.post("/projection", json=PAYLOAD).json()
    body = client.post("/explain", json={"inputs": PAYLOAD, "result": result}, headers=headers).json()
    assert body["source"] == "gemini" and body["explanation"] == "Gemini answer"
    assert client.get("/me", headers=headers).json()["ai_enabled"] is True


def test_free_user_never_reaches_gemini(client, fake_gemini, auth):
    body = chat(client, auth, [{"role": "user", "content": "Am I on track?"}]).json()
    assert body["source"] == "local" and fake_gemini.calls == []
    assert client.get("/me", headers=auth).json()["ai_enabled"] is False


def test_premium_falls_back_when_gemini_fails(client, fake_gemini):
    fake_gemini.fail = True
    _, headers = new_user(client, plan="premium")
    body = chat(client, headers, [{"role": "user", "content": "Am I on track?"}]).json()
    assert body["source"] == "local" and body["notice"]
    assert "Not yet" in body["reply"]


def test_vertex_ai_project_used_when_no_api_key(client, fake_gemini, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "my-project")
    _, headers = new_user(client, plan="premium")
    body = chat(client, headers, [{"role": "user", "content": "Hi"}]).json()
    assert body["source"] == "gemini"
    assert fake_gemini.clients[-1]["vertexai"] is True
    assert fake_gemini.clients[-1]["project"] == "my-project"
    assert fake_gemini.clients[-1]["location"] == "global"


def test_premium_without_key_uses_builtin(client):
    _, headers = new_user(client, plan="premium")
    body = chat(client, headers, [{"role": "user", "content": "Am I on track?"}]).json()
    assert body["source"] == "local" and body["notice"] is None


# ---- Market cycles ----

def test_market_history_endpoint(client):
    h = client.get("/market-history").json()
    assert set(h["cycles"]) == {"5", "10"} and h["slider"] == {"min": -15, "max": 15}


def test_market_cycle_endpoint(client):
    r = client.post("/market-cycle", json={"inputs": PAYLOAD, "market_return": -0.10, "cycle_years": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["at_cycle_end"]["difference"] < 0 and body["cycle_end_age"] == 35


@pytest.mark.parametrize("extra", [{"market_return": 0.5}, {"market_return": 0, "cycle_years": 7}])
def test_market_cycle_validation(client, extra):
    payload = {"inputs": PAYLOAD, "market_return": 0, "cycle_years": 5, **extra}
    assert client.post("/market-cycle", json=payload).status_code == 422
