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
