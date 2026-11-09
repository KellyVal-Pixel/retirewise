"""RetireWise assistant: plain-language explanations and the "Ask RetireWise" chat.

Two assistants:
  - Built-in (all accounts): rule-based templates filled in with the user's own
    numbers. Runs offline, no API key.
  - OpenAI (Premium accounts): used when the server has OPENAI_API_KEY set.
    If the key is missing or OpenAI fails, Premium users get the built-in
    answer instead, with a short notice.
"""
import os

from dotenv import load_dotenv

load_dotenv()


def _money(x: float) -> str:
    return f"${x:,.0f}"


def local_explain(inputs: dict, result: dict) -> str:
    """One-paragraph summary of a projection."""
    years = inputs["retirement_age"] - inputs["current_age"]
    status = ("You're on track to reach your goal"
              if result["on_track"] else
              f"You're projected to fall short by {_money(result['gap'])}")
    match_note = ""
    if inputs["contribution_rate"] < inputs["employer_match_cap"]:
        match_note = (" You're contributing less than your employer will match, "
                      "so raising your contribution to the match cap is free money.")
    return (f"Over {years} years, your savings are projected to grow to "
            f"{_money(result['final_balance'])}. {status}. Your own contributions add "
            f"{_money(result['total_contributions'])}, your employer adds "
            f"{_money(result['total_employer_match'])}, and investment growth adds "
            f"{_money(result['total_growth'])}.{match_note} "
            "(Educational estimate only, not financial advice.)")


def local_chat_reply(question: str, inputs: dict, result: dict) -> str:
    """Answer a chat question by matching keywords to scripted replies."""
    q = question.lower()
    years = inputs["retirement_age"] - inputs["current_age"]
    contrib_pct = inputs["contribution_rate"] * 100
    cap_pct = inputs["employer_match_cap"] * 100

    if any(w in q for w in ("match", "employer", "free money")):
        if inputs["contribution_rate"] < inputs["employer_match_cap"]:
            return (f"You contribute {contrib_pct:.0f}% but your employer matches up to "
                    f"{cap_pct:.0f}%. Raising your contribution to {cap_pct:.0f}% would capture "
                    "the full match. Try it in the what-if sliders to see the difference.")
        return (f"You're already contributing at least the {cap_pct:.0f}% your employer matches, "
                f"so you're getting the full match: about {_money(result['total_employer_match'])} "
                "over your career.")
    if any(w in q for w in ("on track", "enough", "goal", "short", "gap")):
        if result["on_track"]:
            return (f"Yes. You're projected to reach {_money(result['final_balance'])}, which is "
                    f"{_money(-result['gap'])} above your {_money(result['goal'])} goal.")
        return (f"Not yet. You're projected to reach {_money(result['final_balance'])}, about "
                f"{_money(result['gap'])} short of your {_money(result['goal'])} goal. The biggest "
                "levers are contributing more, retiring later, and capturing your full employer match.")
    if any(w in q for w in ("retire", "age", "later", "earlier")):
        return (f"You plan to retire in {years} years, at {inputs['retirement_age']}. Each extra "
                "year helps twice: one more year of contributions and one more year of growth. "
                "Move the 'What if I retired at' slider to compare.")
    if any(w in q for w in ("return", "growth", "interest", "invest", "market")):
        return (f"Your projection assumes a {inputs['annual_return'] * 100:.1f}% yearly return. "
                f"Investment growth accounts for {_money(result['total_growth'])} of your balance. "
                "Real returns vary year to year, so try a lower rate to see a more cautious outcome.")
    if any(w in q for w in ("contribut", "save more", "saving")):
        return (f"You contribute {contrib_pct:.0f}% of your salary, adding "
                f"{_money(result['total_contributions'])} over {years} years. Even 1-2% more can "
                "make a large difference thanks to compounding.")
    return (f"Here's your snapshot: in {years} years you're projected to have "
            f"{_money(result['final_balance'])} against a {_money(result['goal'])} goal. "
            "Try asking about your employer match, whether you're on track, your retirement age, "
            "or your expected returns.")


# ---------------------------------------------------------------------------
# OpenAI (Premium)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = (
    "You are the RetireWise assistant. You help people new to investing understand "
    "their retirement projection and explore what-if ideas. Use the user's numbers "
    "below, plain language, and short paragraphs. You provide education, not "
    "personalized financial advice: never recommend specific funds, stocks or products, "
    "and suggest a licensed professional for personal decisions. If a question is "
    "unrelated to retirement or personal finance, politely steer back.\n\n"
    "User's inputs: {inputs}\nProjection summary: {summary}"
)

FALLBACK_NOTICE = "OpenAI is unavailable right now, so this is the built-in assistant's answer."


def openai_available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))


def _openai_complete(messages: list[dict], inputs: dict, result: dict) -> str:
    from openai import OpenAI
    summary = {k: v for k, v in result.items() if k != "yearly"}
    system = SYSTEM_PROMPT.format(inputs=inputs, summary=summary)
    response = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=60).chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        messages=[{"role": "system", "content": system}, *messages],
    )
    return response.choices[0].message.content


def explain(inputs: dict, result: dict, premium: bool = False) -> dict:
    """Returns {"explanation", "source": "openai"|"local", "notice"}."""
    if premium and openai_available():
        try:
            text = _openai_complete(
                [{"role": "user", "content": "Explain my retirement projection in under 150 words."}],
                inputs, result)
            return {"explanation": text, "source": "openai", "notice": None}
        except Exception:
            return {"explanation": local_explain(inputs, result), "source": "local",
                    "notice": FALLBACK_NOTICE}
    return {"explanation": local_explain(inputs, result), "source": "local", "notice": None}


def chat_reply(messages: list[dict], inputs: dict, result: dict, premium: bool = False) -> dict:
    """Returns {"reply", "source": "openai"|"local", "notice"}.

    OpenAI receives the whole conversation so it remembers earlier turns;
    the built-in assistant answers the latest question.
    """
    if premium and openai_available():
        try:
            return {"reply": _openai_complete(messages, inputs, result), "source": "openai",
                    "notice": None}
        except Exception:
            return {"reply": local_chat_reply(messages[-1]["content"], inputs, result),
                    "source": "local", "notice": FALLBACK_NOTICE}
    return {"reply": local_chat_reply(messages[-1]["content"], inputs, result),
            "source": "local", "notice": None}
