"""RetireWise Streamlit prototype front end.

Follows Figure 2 (User Experience): enter info -> set goal -> baseline projection
-> compare to goal -> what-if scenarios -> AI explanation -> compare outcomes.

Talks to the FastAPI back end over HTTP with HTTPX, just as the React/Next.js
front end will later.

Run:  streamlit run frontend/app.py
"""
import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("RETIREWISE_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="RetireWise", page_icon="📈", layout="wide")
st.title("RetireWise")
st.caption("Educational retirement projections. Not financial advice.")


def api_post(path: str, payload: dict) -> dict | None:
    try:
        r = httpx.post(f"{API_URL}{path}", json=payload, timeout=90)  # free hosting can take ~1 min to wake
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as exc:
        st.error(f"Couldn't reach the RetireWise API at {API_URL} ({exc}). "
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
st.line_chart(df[["balance", "goal"]])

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
    st.line_chart(chart)

# ---- Step 6: AI explanation ----
st.subheader("5. Explain my results")
if st.button("Get AI explanation"):
    with st.spinner("Thinking..."):
        exp = api_post("/explain", {"inputs": baseline, "result": result})
    if exp:
        st.info(exp["explanation"])

# ---- Save scenarios (PostgreSQL) ----
st.subheader("6. Save this scenario")
name = st.text_input("Scenario name", "My plan")
if st.button("Save"):
    saved = api_post("/scenarios", {"name": name, "inputs": baseline})
    if saved:
        st.success(f"Saved '{saved['name']}' (id {saved['id']}).")
try:
    saved_list = httpx.get(f"{API_URL}/scenarios", timeout=90).json()
    if saved_list:
        st.dataframe(pd.DataFrame([{"name": s["name"], **s["inputs"]} for s in saved_list]),
                     hide_index=True)
except httpx.HTTPError:
    pass

# ---- Ask RetireWise: AI chat assistant with memory ----
# Same pattern as the workshop's chat_with_memory example: history lives in
# st.session_state, and the WHOLE conversation is sent each turn so the
# assistant remembers earlier questions.
st.subheader("7. Ask RetireWise")
st.caption("Ask questions about your projection. Educational only, not financial advice.")

if "messages" not in st.session_state:
    st.session_state.messages = []

c1, c2, c3 = st.columns([2, 2, 1])
style = c1.radio("Answer style", ["simple", "detailed"], horizontal=True,
                 format_func=str.capitalize)
mode = c2.selectbox("Response mode", ["auto", "sample", "live"],
                    format_func={"auto": "Auto (live if API key is set)",
                                 "sample": "Sample (scripted, offline)",
                                 "live": "Live (OpenAI)"}.get)
if c3.button("Clear chat"):
    st.session_state.messages = []
    st.rerun()

# Re-draw the conversation on every rerun
for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m["role"] == "assistant":
            st.caption(f"{m['mode']} reply")

if prompt := st.chat_input("e.g. Am I on track? Am I getting my full employer match?"):
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    payload = {"messages": (history + [{"role": "user", "content": prompt}])[-40:],
               "inputs": baseline, "style": style, "mode": mode}
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                r = httpx.post(f"{API_URL}/chat", json=payload, timeout=90)
                r.raise_for_status()
                data = r.json()
            except httpx.HTTPStatusError as exc:
                detail = exc.response.json().get("detail", "Request failed")
                if isinstance(detail, list):  # validation errors come back as a list
                    detail = detail[0].get("msg", "Invalid request")
                data, error = None, str(detail)
            except httpx.HTTPError as exc:
                data, error = None, f"Couldn't reach the RetireWise API ({exc.__class__.__name__})."
    if data:
        # Only save the turn once it succeeded, so a failed request never
        # wipes or corrupts the earlier conversation.
        st.session_state.messages += [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": data["reply"], "mode": data["mode"]},
        ]
        st.rerun()
    else:
        st.error(error)
