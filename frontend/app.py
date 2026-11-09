"""RetireWise Streamlit prototype front end.

Follows Figure 2 (User Experience): enter info -> set goal -> baseline projection
-> compare to goal -> what-if scenarios -> AI explanation -> compare outcomes.

Two ways to reach the FastAPI back end:
  - RETIREWISE_API_URL set (Docker sets it): calls the API over HTTP with HTTPX.
  - Not set (e.g. Streamlit Community Cloud): runs the same FastAPI app inside
    this Streamlit app, so it can be hosted on its own with no separate server.

Run:  streamlit run frontend/app.py
"""
import os
import sys
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

# Let "import backend" work no matter which folder Streamlit starts in
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

API_URL = os.getenv("RETIREWISE_API_URL", "").strip()


@st.cache_resource
def get_client():
    if API_URL:
        return httpx.Client(base_url=API_URL, timeout=90)  # free hosting can take ~1 min to wake
    # Built-in mode: call the FastAPI app directly, without a network server
    from fastapi.testclient import TestClient
    from backend.database import init_db
    from backend.main import app
    init_db()
    return TestClient(app)


client = get_client()

st.set_page_config(page_title="RetireWise", page_icon="📈", layout="wide")
st.title("RetireWise")
st.caption("Educational retirement projections. Not financial advice.")


def api_post(path: str, payload: dict) -> dict | None:
    try:
        r = client.post(path, json=payload)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as exc:
        st.error(f"Couldn't reach the RetireWise API at {API_URL or 'built-in back end'} ({exc}). "
                 "Is `uvicorn backend.main:app` running?")
        return None


# ---- Steps 1 & 2: Enter financial information and set a goal ----
with st.sidebar:
    st.header("1. Your information")
    current_age = st.number_input("Current age", 18, 99, 25)
    retirement_age = st.number_input("Retirement age", 19, 100, 65)
    annual_salary = st.number_input("Annual salary ($)", 0, 1_000_000, 55_000, step=1_000)
    current_savings = st.number_input("Current retirement savings ($)", 0, 10_000_000, 5_000, step=1_000)
    contribution = st.slider("Your contribution (% of salary)", 0, 50, 4) / 100
    match_rate = st.slider("Employer match (% of your contribution)", 0, 200, 50) / 100
    match_cap = st.slider("Employer matches up to (% of salary)", 0, 20, 6) / 100

    with st.expander("Assumptions"):
        annual_return = st.slider("Expected annual return (%)", 0.0, 12.0, 6.0, 0.5) / 100
        salary_growth = st.slider("Annual raise (%)", 0.0, 10.0, 2.0, 0.5) / 100

    st.header("2. Retirement goal")
    goal = st.number_input("Target savings at retirement ($)", 10_000, 20_000_000, 1_000_000, step=50_000)

baseline = dict(current_age=current_age, retirement_age=retirement_age,
                current_savings=current_savings, annual_salary=annual_salary,
                contribution_rate=contribution, employer_match_rate=match_rate,
                employer_match_cap=match_cap, annual_return=annual_return,
                salary_growth=salary_growth, retirement_goal=goal)

if retirement_age <= current_age:
    st.warning("Retirement age must be greater than current age.")
    st.stop()

# ---- Steps 3 & 4: Baseline projection compared to goal ----
result = api_post("/projection", baseline)
if result is None:
    st.stop()

st.subheader("3. Your baseline projection")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Projected balance", f"${result['final_balance']:,.0f}")
c2.metric("Goal", f"${goal:,.0f}")
c3.metric("Gap" if result["gap"] > 0 else "Surplus", f"${abs(result['gap']):,.0f}",
          delta="On track" if result["on_track"] else "Short of goal",
          delta_color="normal" if result["on_track"] else "inverse")
c4.metric("Employer match total", f"${result['total_employer_match']:,.0f}")

df = pd.DataFrame(result["yearly"]).set_index("age")
df["goal"] = goal
st.line_chart(df[["balance", "goal"]], color=["#1b5e20", "#9ccc65"])  # dark green = balance, light green = goal

# ---- Step 5: What-if scenarios ----
st.subheader("4. Explore what-if scenarios")
w1, w2, w3 = st.columns(3)
wi_contribution = w1.slider("What if I contributed (%)", 0, 50, int(contribution * 100), key="wi_c") / 100
wi_retire = w2.slider("What if I retired at", current_age + 1, 100, retirement_age, key="wi_r")
wi_return = w3.slider("What if returns were (%)", 0.0, 12.0, annual_return * 100, 0.5, key="wi_ret") / 100

what_if = {**baseline, "contribution_rate": wi_contribution,
           "retirement_age": wi_retire, "annual_return": wi_return}
comparison = api_post("/scenario", {"baseline": baseline, "what_if": what_if})

# ---- Step 7: Compare potential outcomes ----
if comparison:
    a, b, d = st.columns(3)
    a.metric("Baseline", f"${comparison['baseline']['final_balance']:,.0f}")
    b.metric("What-if", f"${comparison['what_if']['final_balance']:,.0f}")
    d.metric("Difference", f"${comparison['difference']:,.0f}")
    chart = pd.DataFrame({
        "Baseline": pd.Series({r["age"]: r["balance"] for r in comparison["baseline"]["yearly"]}),
        "What-if": pd.Series({r["age"]: r["balance"] for r in comparison["what_if"]["yearly"]}),
    })
    st.line_chart(chart, color=["#1b5e20", "#43a047"])  # dark green = baseline, green = what-if

# ---- Step 6: Explanation ----
st.subheader("5. Explain my results")
if st.button("Explain my results"):
    with st.spinner("Thinking..."):
        exp = api_post("/explain", {"inputs": baseline, "result": result})
    if exp:
        with st.container(border=True):
            st.markdown("💡 " + exp["explanation"].replace("$", "\\$"))

# ---- Save scenarios (PostgreSQL) ----
st.subheader("6. Save this scenario")
name = st.text_input("Scenario name", "My plan")
if st.button("Save"):
    saved = api_post("/scenarios", {"name": name, "inputs": baseline})
    if saved:
        st.success(f"Saved '{saved['name']}' (id {saved['id']}).")
try:
    saved_list = client.get("/scenarios").json()
    if saved_list:
        st.dataframe(pd.DataFrame([{"name": s["name"], **s["inputs"]} for s in saved_list]),
                     hide_index=True)
except httpx.HTTPError:
    pass

# ---- Ask RetireWise: floating chat widget ----
# A chat bubble pinned to the bottom-right corner that opens a small chat
# window. Same memory pattern as the workshop's chat_with_memory example:
# the conversation lives in st.session_state and is sent each turn.
# Replies are scripted and run offline, so no API key is needed.

st.session_state.setdefault("messages", [])
st.session_state.setdefault("chat_error", None)


def send_chat():
    """Runs when the user submits a question. Saves the turn only if it succeeds."""
    prompt = st.session_state.chat_prompt
    if not prompt or not prompt.strip():
        return
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    payload = {"messages": (history + [{"role": "user", "content": prompt}])[-40:],
               "inputs": baseline}
    try:
        r = client.post("/chat", json=payload)
        r.raise_for_status()
        reply = r.json()["reply"]
    except httpx.HTTPStatusError as exc:
        detail = exc.response.json().get("detail", "Request failed")
        if isinstance(detail, list):  # validation errors come back as a list
            detail = detail[0].get("msg", "Invalid request")
        st.session_state.chat_error = str(detail)
        return
    except httpx.HTTPError as exc:
        st.session_state.chat_error = f"Couldn't reach the RetireWise API ({exc.__class__.__name__})."
        return
    # A failed request never reaches this line, so it can't wipe the conversation.
    st.session_state.chat_error = None
    st.session_state.messages += [{"role": "user", "content": prompt},
                                  {"role": "assistant", "content": reply}]


def clear_chat():
    st.session_state.messages = []
    st.session_state.chat_error = None


# Chat icons that match the green theme (the defaults are red and orange)
AVATARS = {"user": "🙂", "assistant": "🌱"}

# Pin the chat bubble to the bottom-right corner of the page
st.markdown("""
<style>
.st-key-chat_widget {
    position: fixed;
    bottom: 1.5rem;
    right: 1.5rem;
    z-index: 1000;
    width: auto !important;
}
.st-key-chat_widget button {
    border-radius: 999px;
    padding: 0.6rem 1.1rem;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
}
</style>
""", unsafe_allow_html=True)

widget = st.popover("💬 Ask RetireWise", type="primary", key="chat_widget",
                    on_change="rerun", width=380)
with widget:
    st.markdown("**Ask RetireWise**")
    st.caption("Questions about your projection. Educational only, not financial advice.")

    history_box = st.container(height=320)
    with history_box:
        if not st.session_state.messages:
            with st.chat_message("assistant", avatar=AVATARS["assistant"]):
                st.markdown("Hi! Try asking: *Am I on track?* or "
                            "*Am I getting my full employer match?*")
        for m in st.session_state.messages:
            with st.chat_message(m["role"], avatar=AVATARS[m["role"]]):
                # Escape "$" so amounts like $757,822 aren't treated as math formulas
                st.markdown(m["content"].replace("$", "\\$"))

    if st.session_state.chat_error:
        st.error(st.session_state.chat_error)

    st.chat_input("Ask a question...", key="chat_prompt", on_submit=send_chat)
    st.button("Clear chat", on_click=clear_chat, type="tertiary")
