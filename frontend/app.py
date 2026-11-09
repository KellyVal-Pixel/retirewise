"""RetireWise Streamlit prototype front end.

Follows Figure 2 (User Experience): enter info -> set goal -> baseline projection
-> compare to goal -> what-if scenarios -> AI explanation -> compare outcomes.

Users log in first. Free accounts can save up to 3 scenarios and use the
built-in assistant; Premium accounts get unlimited scenarios and Google Gemini answers.
The rules are enforced by the FastAPI back end, not just hidden in the page.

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

LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"

st.set_page_config(page_title="RetireWise", page_icon=str(LOGO), layout="wide")

API_URL = os.getenv("RETIREWISE_API_URL", "").strip()


BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
# Reload order: modules that others import come first
BACKEND_MODULES = ["calculator", "database", "auth", "schemas", "ai", "market", "main"]


def backend_fingerprint() -> str:
    """Changes whenever any back-end file changes (e.g. after a git push)."""
    import hashlib
    h = hashlib.sha256()
    for f in sorted(BACKEND_DIR.glob("*.py")):
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()


@st.cache_resource
def get_client(fingerprint: str):
    if API_URL:
        return httpx.Client(base_url=API_URL, timeout=90)  # free hosting can take ~1 min to wake
    # Built-in mode: call the FastAPI app directly, without a network server.
    # Streamlit only reloads files next to app.py, so when the back-end code
    # changes (new fingerprint) reload its modules here; otherwise Streamlit
    # Cloud keeps running the old back end after a push.
    import importlib
    for name in BACKEND_MODULES:
        module = sys.modules.get(f"backend.{name}")
        if module is not None:
            importlib.reload(module)
    from fastapi.testclient import TestClient
    from backend.database import init_db
    from backend.main import app
    init_db()
    return TestClient(app)


client = get_client("" if API_URL else backend_fingerprint())


def api(method: str, path: str, payload: dict | None = None):
    """Call the back end. Returns (data, error_message)."""
    token = st.session_state.get("token")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        r = client.request(method, path, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        where = API_URL or "built-in back end"
        return None, f"Couldn't reach the RetireWise API at {where} ({exc.__class__.__name__})."
    if r.status_code == 401 and token:
        # Session expired or was ended: go back to the login page on the next run
        log_out_locally("Your session ended. Please log in again.")
    if r.is_error:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        if isinstance(detail, list):  # validation errors come back as a list
            detail = detail[0].get("msg", "Invalid request")
        detail = (detail or f"Request failed ({r.status_code})").removeprefix("Value error, ")
        return None, detail
    return (r.json() if r.content else {}), None


def log_out_locally(flash: str | None = None):
    for key in ("token", "messages", "chat_error", "explanation", "save_msg"):
        st.session_state.pop(key, None)
    if flash:
        st.session_state.flash = flash


def money(x: float) -> str:
    return f"${x:,.0f}".replace("$", "\\$")  # escaped so Streamlit doesn't read $ as math


# =====================================================================
# Login page
# =====================================================================

def login_page():
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        _, logo_col, _ = st.columns([1, 3, 1])
        logo_col.image(str(LOGO), width="stretch")
        st.caption("Educational retirement projections. Not financial advice.")
        if st.session_state.get("flash"):
            st.info(st.session_state.pop("flash"))

        log_in_tab, sign_up_tab = st.tabs(["Log in", "Create account"])

        with log_in_tab:
            with st.form("login"):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")
                if st.form_submit_button("Log in", type="primary", width="stretch"):
                    data, err = api("POST", "/auth/login",
                                    {"username": username, "password": password})
                    if err:
                        st.error(err)
                    else:
                        st.session_state.token = data["token"]
                        st.rerun()

        with sign_up_tab:
            with st.form("signup"):
                new_user = st.text_input("Choose a username",
                                         help="3-30 characters: letters, numbers, . - _")
                new_pw = st.text_input("Choose a password", type="password",
                                       help="At least 8 characters")
                confirm = st.text_input("Confirm password", type="password")
                if st.form_submit_button("Create free account", type="primary",
                                         width="stretch"):
                    if len(new_user.strip()) < 3:
                        st.error("Usernames need at least 3 characters.")
                    elif len(new_pw) < 8:
                        st.error("Passwords need at least 8 characters.")
                    elif new_pw != confirm:
                        st.error("The passwords don't match.")
                    else:
                        data, err = api("POST", "/auth/register",
                                        {"username": new_user, "password": new_pw})
                        if err:
                            st.error(err)
                        else:
                            st.session_state.token = data["token"]
                            st.rerun()

        st.markdown("##### Plans")
        st.markdown(
            "| | Free | Premium |\n|---|---|---|\n"
            "| Projections and what-if scenarios | ✅ | ✅ |\n"
            "| Saved scenarios | Up to 3 | Unlimited |\n"
            "| Assistant | Built-in | Google Gemini |"
        )


if not st.session_state.get("token"):
    login_page()
    st.stop()

account, err = api("GET", "/me")
if account is None:
    if not st.session_state.get("token"):  # session ended: show the login page
        st.rerun()
    st.error(err)
    st.stop()

premium = account["plan"] == "premium"


# =====================================================================
# Main app
# =====================================================================

# Header: logo on the left, ☰ menu on the right
st.markdown("""
<style>
/* Show just the three-line icon (hide Streamlit's dropdown arrow) */
.st-key-nav_menu [data-testid="stPopoverButton"] div[aria-hidden="true"] { display: none; }
.st-key-nav_menu [data-testid="stPopoverButton"] [data-testid="stIconMaterial"] { font-size: 1.6rem; }
.st-key-nav_menu [data-testid="stPopoverButton"] { border: none; background: transparent; padding: 0.25rem; }
/* Logo on the left, menu on the right */
.st-key-app_header { flex-direction: row-reverse; }
</style>
""", unsafe_allow_html=True)
# A horizontal container keeps the menu and logo side by side, even on phones
header = st.container(horizontal=True, vertical_alignment="center", gap="medium", wrap=False,
                      horizontal_alignment="distribute", key="app_header")
with header.popover("", icon=":material/menu:", help="Menu", key="nav_menu"):
    st.markdown("**Go to**")
    st.markdown("- [📈 Your projection](#projection)\n"
                "- [🔀 What-if scenarios](#what-if)\n"
                "- [💡 Explain my results](#explain)\n"
                "- [💾 Saved scenarios](#saved)\n"
                "- [📊 Compare to market cycles](#market-test)")
    st.divider()
    st.caption(f"Signed in as **{account['username']}** · "
               + ("⭐ Premium" if premium else "Free plan"))
    if st.button("Log out", key="menu_logout", width="stretch"):
        api("POST", "/auth/logout")
        log_out_locally("You've been logged out.")
        st.rerun()
header.image(str(LOGO), width=140)
st.caption("Educational retirement projections. Not financial advice.")

# ---- Account box (top of sidebar) ----
with st.sidebar:
    with st.container(border=True):
        st.markdown(f"**👤 {account['username']}**")
        if premium:
            st.markdown(":green-badge[⭐ Premium]")
            st.caption("Unlimited scenarios · "
                       + ("Gemini assistant" if account["ai_enabled"]
                          else "Gemini not set up on this server; using the built-in assistant"))
        else:
            used, limit = account["scenario_count"], account["scenario_limit"]
            st.markdown(":gray-badge[Free plan]")
            st.progress(min(used / limit, 1.0), text=f"Saved scenarios: {used} of {limit}")
        if premium:
            if st.button("Switch to Free plan", width="stretch"):
                api("POST", "/me/downgrade")
                st.rerun()
        else:
            if st.button("⭐ Upgrade to Premium", type="primary", width="stretch",
                         help="Demo upgrade: no payment is taken"):
                api("POST", "/me/upgrade")
                st.session_state.flash_main = "You're now on Premium (demo, no payment taken)."
                st.rerun()
        if st.button("Log out", width="stretch"):
            api("POST", "/auth/logout")
            log_out_locally("You've been logged out.")
            st.rerun()

if st.session_state.get("flash_main"):
    st.success(st.session_state.pop("flash_main"))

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
result, err = api("POST", "/projection", baseline)
if result is None:
    st.error(err)
    st.stop()

st.subheader("3. Your baseline projection", anchor="projection")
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
st.subheader("4. Explore what-if scenarios", anchor="what-if")
w1, w2, w3 = st.columns(3)
wi_contribution = w1.slider("What if I contributed (%)", 0, 50, int(contribution * 100), key="wi_c") / 100
wi_retire = w2.slider("What if I retired at", current_age + 1, 100, retirement_age, key="wi_r")
wi_return = w3.slider("What if returns were (%)", 0.0, 12.0, annual_return * 100, 0.5, key="wi_ret") / 100

what_if = {**baseline, "contribution_rate": wi_contribution,
           "retirement_age": wi_retire, "annual_return": wi_return}
comparison, err = api("POST", "/scenario", {"baseline": baseline, "what_if": what_if})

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
elif err:
    st.error(err)

# ---- Step 6: Explanation ----
SOURCE_LABEL = {"gemini": "✨ Answered by Gemini (Premium)", "local": "Built-in assistant"}

st.subheader("5. Explain my results", anchor="explain")
if st.button("Explain my results"):
    with st.spinner("Thinking..."):
        exp, err = api("POST", "/explain", {"inputs": baseline, "result": result})
    if exp:
        st.session_state.explanation = {"for": baseline, **exp}
    else:
        st.error(err)
# Keep showing the explanation until the inputs change
exp = st.session_state.get("explanation")
if exp and exp["for"] == baseline:
    with st.container(border=True):
        st.markdown("💡 " + exp["explanation"].replace("$", "\\$"))
        st.caption(SOURCE_LABEL[exp["source"]])
        if exp.get("notice"):
            st.caption("⚠️ " + exp["notice"])

# ---- Save scenarios ----
st.subheader("6. Save this scenario", anchor="saved")
limit, used = account["scenario_limit"], account["scenario_count"]
at_limit = limit is not None and used >= limit
if premium:
    st.caption(f"Premium: unlimited saved scenarios ({used} saved).")
else:
    st.caption(f"Free plan: {used} of {limit} saved scenarios used.")

if st.session_state.get("save_msg"):
    kind, text = st.session_state.pop("save_msg")
    getattr(st, kind)(text)

if at_limit:
    with st.container(border=True):
        st.markdown(f"🔒 You've used all {limit} saved scenarios on the Free plan. Delete one "
                    "below, or click **⭐ Upgrade to Premium** in the sidebar for unlimited scenarios.")
else:
    s1, s2 = st.columns([3, 1], vertical_alignment="bottom")
    name = s1.text_input("Scenario name", "My plan")
    if s2.button("Save", width="stretch", disabled=not name.strip()):
        saved, err = api("POST", "/scenarios", {"name": name.strip(), "inputs": baseline})
        st.session_state.save_msg = (("success", f"Saved '{saved['name']}'.") if saved
                                     else ("error", err))
        st.rerun()

saved_list, err = api("GET", "/scenarios")
if saved_list:
    for s in saved_list:
        i = s["inputs"]
        row = st.container(border=True)
        n, details, test, delete = row.columns([2, 5, 1.6, 0.7], vertical_alignment="center")
        n.markdown(f"**{s['name']}**")
        details.caption(f"Age {i['current_age']} → retire at {i['retirement_age']} · "
                        f"saving {i['contribution_rate'] * 100:.0f}% of "
                        f"{money(i['annual_salary'])} · goal {money(i['retirement_goal'])}")
        test.button("📊 Market test", key=f"mkt_{s['id']}", width="stretch",
                    help="Compare this scenario against market cycles (section 7)",
                    on_click=lambda sid=s["id"]: st.session_state.update(market_pick=sid))
        if delete.button("🗑️", key=f"del_{s['id']}", help="Delete this scenario"):
            api("DELETE", f"/scenarios/{s['id']}")
            st.rerun()
elif err:
    st.error(err)

# ---- Market cycle test ----
# How would a scenario do if the market averaged X% a year for the next 5 or
# 10 years? After the cycle, the scenario's own expected return resumes.

@st.cache_data(show_spinner=False)
def market_history(fingerprint: str):
    """Returns the market history, or None if the back end couldn't provide it.

    fingerprint makes Streamlit re-fetch when the back-end code changes.
    Raising inside a cached function would skip caching, so this checks the
    status instead (the built-in back end may use httpx2, whose errors differ).
    """
    r = client.get("/market-history")
    return None if r.is_error else r.json()


def pct(x: float) -> str:
    return f"{x:+.1f}%".replace("+0.0%", "0.0%")


def signed_money(x: float) -> str:
    # Plain "-" so Streamlit shows a red down arrow for losses
    return f"{'-' if x < 0 else '+'}${abs(x):,.0f}"


def nudge(step: float):
    st.session_state.mkt_return = round(
        min(max(st.session_state.mkt_return + step, MKT_MIN), MKT_MAX), 1)


def apply_preset():
    pick = st.session_state.get("mkt_preset")
    if pick is not None:
        st.session_state.mkt_return = float(pick)
    st.session_state.mkt_preset = None  # so the same preset can be picked again


st.subheader("7. Compare to market cycles", anchor="market-test")
try:
    hist = market_history("" if API_URL else backend_fingerprint())
except Exception:  # e.g. the API server can't be reached
    hist = None
if hist is None:
    st.warning("The market cycle comparison isn't available right now. If you just updated "
               "the app, reboot it (Streamlit Cloud: Manage app → ⋮ → Reboot app).")
else:
    MKT_MIN, MKT_MAX = hist["slider"]["min"], hist["slider"]["max"]
    st.session_state.setdefault("mkt_return", 0.0)
    st.session_state.setdefault("market_pick", "current")

    options = {"current": "Current plan (sidebar inputs)"}
    options.update({sc["id"]: f"Saved: {sc['name']}" for sc in (saved_list or [])})
    if st.session_state.market_pick not in options:  # e.g. the scenario was deleted
        st.session_state.market_pick = "current"

    m1, m2 = st.columns([3, 2])
    pick = m1.selectbox("Scenario to test", list(options), format_func=options.get, key="market_pick")
    cycle = m2.segmented_control("Market cycle length", [5, 10], default=10, required=True,
                                 format_func=lambda y: f"{y} years", key="mkt_cycle") or 10
    test_inputs = baseline if pick == "current" else next(sc["inputs"] for sc in saved_list
                                                          if sc["id"] == pick)

    stats = hist["cycles"][str(cycle)]
    st.caption(f"Pick the market's **average yearly return over the next {cycle} years**. "
               f"After the cycle, the scenario's own expected return "
               f"({test_inputs['annual_return'] * 100:.1f}%) resumes. Since 1928 the S&P 500 has "
               f"averaged {hist['long_run_average']}%/yr; across {stats['count']} past {cycle}-year "
               f"cycles the worst was {pct(stats['worst']['return'])}/yr ({stats['worst']['label']}), "
               f"the best {pct(stats['best']['return'])}/yr ({stats['best']['label']}), and "
               f"{stats['share_negative']}% were negative.")

    minus, slider_col, plus = st.columns([0.6, 10, 0.6], vertical_alignment="bottom")
    minus.button("➖", on_click=nudge, args=(-1,), help="1% lower", key="mkt_minus", width="stretch")
    plus.button("➕", on_click=nudge, args=(1,), help="1% higher", key="mkt_plus", width="stretch")
    market_pct = slider_col.slider(
        f"Market average per year during the {cycle}-year cycle",
        float(MKT_MIN), float(MKT_MAX), step=0.1, format="%+.1f%%", key="mkt_return")

    st.pills("Past cycles", [p["return"] for p in stats["presets"]],
             format_func=lambda r: f"{pct(r)} · " + next(p["label"] for p in stats["presets"]
                                                        if p["return"] == r),
             key="mkt_preset", on_change=apply_preset,
             help="Set the slider to what the market actually averaged in a past cycle")

    res, err = api("POST", "/market-cycle", {"inputs": test_inputs,
                                             "market_return": market_pct / 100, "cycle_years": cycle})
    if res:
        end, ret = res["at_cycle_end"], res["at_retirement"]
        k1, k2, k3 = st.columns(3)
        k1.metric(f"At age {res['cycle_end_age']} (end of cycle)", f"${end['market']:,.0f}",
                  delta=signed_money(end["difference"]) + " vs. plan",
                  delta_color="normal")
        k2.metric(f"At retirement (age {test_inputs['retirement_age']})", f"${ret['market']:,.0f}",
                  delta=signed_money(ret["difference"]) + " vs. plan",
                  delta_color="normal")
        goal_gap = res["market"]["gap"]
        k3.metric("Versus goal", f"${abs(goal_gap):,.0f}",
                  delta="Surplus" if goal_gap <= 0 else "Short of goal",
                  delta_color="normal" if goal_gap <= 0 else "inverse")
        if res["cycle_years"] < cycle:
            st.caption(f"Only {res['cycle_years']} years until retirement, so the cycle is shortened.")

        chart = pd.DataFrame({
            "Plan's expected return": pd.Series({r["age"]: r["balance"] for r in res["plan"]["yearly"]}),
            f"Market {pct(market_pct)}/yr for {res['cycle_years']} yrs":
                pd.Series({r["age"]: r["balance"] for r in res["market"]["yearly"]}),
        })
        st.line_chart(chart, color=["#1b5e20", "#c0a020"])

        # Quick side-by-side: -10%, 0%, +10% and the typical past cycle
        rows = []
        for label, r in (("Market −10%/yr", -10.0), ("Market 0%/yr", 0.0),
                         ("Market +10%/yr", 10.0), (f"Typical past cycle ({pct(stats['median'])}/yr)",
                                                    stats["median"])):
            q, _ = api("POST", "/market-cycle", {"inputs": test_inputs, "market_return": r / 100,
                                                 "cycle_years": cycle})
            if q:
                rows.append({"Scenario": label,
                             f"Balance at age {q['cycle_end_age']}": f"${q['at_cycle_end']['market']:,.0f}",
                             "Balance at retirement": f"${q['at_retirement']['market']:,.0f}",
                             "vs. goal": ("✅ " if q["market"]["on_track"] else "⚠️ ")
                                         + f"${abs(q['market']['gap']):,.0f} "
                                         + ("surplus" if q["market"]["on_track"] else "short")})
        st.markdown(f"**Quick comparison over a {cycle}-year cycle**")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Source: " + hist["source"] + ". Past returns don't predict future returns. "
                   "Educational only, not financial advice.")
    else:
        st.error(err)

# ---- Ask RetireWise: floating chat widget ----
# A chat bubble pinned to the bottom-right corner that opens a small chat
# window. Same memory pattern as the workshop's chat_with_memory example:
# the conversation lives in st.session_state and is sent each turn.
# Free accounts get the built-in assistant; Premium accounts get Google Gemini.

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
    data, err = api("POST", "/chat", payload)
    if data is None:
        st.session_state.chat_error = err
        return
    # A failed request never reaches this line, so it can't wipe the conversation.
    st.session_state.chat_error = None
    st.session_state.messages += [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": data["reply"], "source": data["source"],
         "notice": data.get("notice")},
    ]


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
    st.caption(("✨ Premium: answers by Gemini. " if account["ai_enabled"]
                else "Built-in assistant. ") + "Educational only, not financial advice.")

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
                if m["role"] == "assistant" and m.get("source") == "gemini":
                    st.caption("✨ Gemini")
                if m.get("notice"):
                    st.caption("⚠️ " + m["notice"])

    if st.session_state.chat_error:
        st.error(st.session_state.chat_error)

    st.chat_input("Ask a question...", key="chat_prompt", on_submit=send_chat)
    st.button("Clear chat", on_click=clear_chat, type="tertiary")
