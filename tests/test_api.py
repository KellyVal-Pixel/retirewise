"""Automated API tests with HTTPX (via FastAPI's TestClient, which is built on HTTPX)."""
import os

os.environ["DATABASE_URL"] = "sqlite:///./test_retirewise.db"
os.environ.pop("OPENAI_API_KEY", None)  # use the offline fallback explanation

import pytest
from fastapi.testclient import TestClient

from backend.main import app

PAYLOAD = dict(current_age=30, retirement_age=65, current_savings=10_000,
               annual_salary=60_000, contribution_rate=0.06,
               employer_match_rate=0.5, employer_match_cap=0.06,
               annual_return=0.06, salary_growth=0.02, retirement_goal=1_000_000)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    if os.path.exists("test_retirewise.db"):
        os.remove("test_retirewise.db")


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_projection_returns_expected_fields(client):
    r = client.post("/projection", json=PAYLOAD)
    assert r.status_code == 200
    body = r.json()
    assert {"final_balance", "gap", "on_track", "yearly"} <= body.keys()
    assert len(body["yearly"]) == 35


def test_projection_rejects_bad_input(client):
    r = client.post("/projection", json={**PAYLOAD, "contribution_rate": 2})
    assert r.status_code == 422


def test_projection_rejects_bad_ages(client):
    r = client.post("/projection", json={**PAYLOAD, "current_age": 70, "retirement_age": 65})
    assert r.status_code == 422


def test_scenario_difference(client):
    what_if = {**PAYLOAD, "contribution_rate": 0.10}
    r = client.post("/scenario", json={"baseline": PAYLOAD, "what_if": what_if}).json()
    assert r["difference"] > 0


def test_explain(client):
    result = client.post("/projection", json=PAYLOAD).json()
    r = client.post("/explain", json={"inputs": PAYLOAD, "result": result})
    assert r.status_code == 200
    assert "projected" in r.json()["explanation"]


def test_save_and_list_scenarios(client):
    r = client.post("/scenarios", json={"name": "Test plan", "inputs": PAYLOAD})
    assert r.status_code == 201
    names = [s["name"] for s in client.get("/scenarios").json()]
    assert "Test plan" in names


# ---- Ask RetireWise chat ----

def chat(client, messages, **extra):
    return client.post("/chat", json={"messages": messages, "inputs": PAYLOAD, **extra})


def test_chat_sample_reply_uses_users_numbers(client):
    r = chat(client, [{"role": "user", "content": "Am I on track?"}], mode="sample")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "sample"
    assert "$1,000,000" in body["reply"]          # mentions the user's goal


def test_chat_match_advice_when_under_cap(client):
    msgs = [{"role": "user", "content": "Am I getting my employer match?"}]
    r = client.post("/chat", json={"messages": msgs, "mode": "sample",
                                   "inputs": {**PAYLOAD, "contribution_rate": 0.03}})
    assert "full match" in r.json()["reply"]


def test_chat_accepts_multi_turn_history(client):
    msgs = [{"role": "user", "content": "Am I on track?"},
            {"role": "assistant", "content": "Not yet."},
            {"role": "user", "content": "What about retiring later?"}]
    assert chat(client, msgs, mode="sample").status_code == 200


def test_chat_auto_mode_falls_back_to_sample_without_key(client):
    r = chat(client, [{"role": "user", "content": "hi"}])
    assert r.json()["mode"] == "sample"


def test_chat_live_mode_without_key_returns_503(client):
    r = chat(client, [{"role": "user", "content": "hi"}], mode="live")
    assert r.status_code == 503
    assert "OPENAI_API_KEY" in r.json()["detail"]


@pytest.mark.parametrize("messages", [
    [],                                                   # no messages
    [{"role": "user", "content": ""}],                    # blank question
    [{"role": "user", "content": "   "}],                 # whitespace only
    [{"role": "assistant", "content": "hello"}],          # last message not from user
])
def test_chat_rejects_invalid_requests(client, messages):
    assert chat(client, messages, mode="sample").status_code == 422


def test_chat_live_mode_sends_full_history(client, monkeypatch):
    """Live mode must pass the entire conversation so the model remembers earlier turns."""
    captured = {}

    class FakeOpenAI:
        def __init__(self, api_key):
            self.chat = self
            self.completions = self

        def create(self, model, messages):
            captured["messages"] = messages
            msg = type("M", (), {"content": "Live answer"})
            return type("R", (), {"choices": [type("C", (), {"message": msg})]})

    import openai
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)

    msgs = [{"role": "user", "content": "Am I on track?"},
            {"role": "assistant", "content": "Not yet."},
            {"role": "user", "content": "What should I change first?"}]
    r = chat(client, msgs, mode="live")
    assert r.json() == {"reply": "Live answer", "mode": "live"}
    sent = captured["messages"]
    assert sent[0]["role"] == "system" and "1000000" in sent[0]["content"]
    assert sent[1:] == msgs                      # every earlier turn is included
