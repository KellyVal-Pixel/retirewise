"""AI explanation layer (OpenAI API).

If OPENAI_API_KEY is not set, a rule-based explanation is returned instead,
so the prototype and the tests work without a key.
"""
import os

from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = (
    "You are RetireWise, a friendly assistant that explains retirement projections "
    "in plain language to people new to investing. Explain what drives the result, "
    "whether the user is on track, and 2-3 levers they could explore (contribution "
    "rate, employer match, retirement age). Do not give personalized investment "
    "advice or recommend specific securities. Keep it under 150 words."
)


def fallback_explanation(inputs: dict, result: dict) -> str:
    years = inputs["retirement_age"] - inputs["current_age"]
    status = ("You're on track to reach your goal"
              if result["on_track"] else
              f"You're projected to fall short by ${result['gap']:,.0f}")
    match_note = ""
    if inputs["contribution_rate"] < inputs["employer_match_cap"]:
        match_note = (" You're contributing less than your employer will match, "
                      "so raising your contribution to the match cap is free money.")
    return (f"Over {years} years, your savings are projected to grow to "
            f"${result['final_balance']:,.0f}. {status}. Your own contributions add "
            f"${result['total_contributions']:,.0f}, your employer adds "
            f"${result['total_employer_match']:,.0f}, and investment growth adds "
            f"${result['total_growth']:,.0f}.{match_note} "
            "(Educational estimate only, not financial advice.)")


def explain(inputs: dict, result: dict) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return fallback_explanation(inputs, result)

    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    summary = {k: v for k, v in result.items() if k != "yearly"}
    try:
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Inputs: {inputs}\nResults: {summary}"},
            ],
        )
        return response.choices[0].message.content
    except Exception as exc:  # network/key errors shouldn't crash the app
        return fallback_explanation(inputs, result) + f"\n\n(AI unavailable: {exc.__class__.__name__})"


# ---------------------------------------------------------------------------
# "Ask RetireWise" chat assistant
#
# Modeled on the Customer Reply Assistant pattern:
#   - sample mode: scripted offline replies (free, predictable, good for demos/tests)
#   - live mode:   real OpenAI replies, sent the whole conversation each turn
#   - auto:        live if an API key is configured, otherwise sample
# ---------------------------------------------------------------------------

class AIServiceError(Exception):
    """Raised when a live reply can't be produced (no key, network, API error)."""


STYLE_GUIDES = {
    "simple": "Use plain language for someone new to investing. Define any jargon. 2-4 short paragraphs.",
    "detailed": "Give a thorough answer with the relevant numbers and the reasoning behind them.",
}

CHAT_SYSTEM_PROMPT = (
    "You are the RetireWise assistant. You help users understand their retirement "
    "projection and explore what-if ideas. Answer using the user's numbers below. "
    "You provide education, not personalized financial advice: never recommend specific "
    "funds, stocks or products, and suggest a licensed professional for personal decisions. "
    "If a question is unrelated to retirement or personal finance, politely steer back.\n\n"
    "Answer style: {style}\n\n"
    "User's inputs: {inputs}\n"
    "Projection summary: {summary}"
)


def _money(x: float) -> str:
    return f"${x:,.0f}"


def sample_chat_reply(question: str, inputs: dict, result: dict) -> str:
    """Scripted, keyword-based replies that use the user's real numbers."""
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
            "or your expected returns. (Sample mode: scripted reply.)")


def resolve_mode(mode: str) -> str:
    if mode == "auto":
        return "live" if os.getenv("OPENAI_API_KEY") else "sample"
    return mode


def chat_reply(messages: list[dict], inputs: dict, result: dict,
               style: str = "simple", mode: str = "auto") -> tuple[str, str]:
    """Return (reply, mode_used). Raises AIServiceError if live mode fails."""
    mode = resolve_mode(mode)
    if mode == "sample":
        return sample_chat_reply(messages[-1]["content"], inputs, result), "sample"

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise AIServiceError("Live mode needs OPENAI_API_KEY. Add it to .env or switch to sample mode.")

    from openai import OpenAI
    summary = {k: v for k, v in result.items() if k != "yearly"}
    system = CHAT_SYSTEM_PROMPT.format(style=STYLE_GUIDES[style], inputs=inputs, summary=summary)
    try:
        response = OpenAI(api_key=api_key).chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            # Pass the WHOLE conversation so the model remembers earlier turns
            messages=[{"role": "system", "content": system}, *messages],
        )
        return response.choices[0].message.content, "live"
    except Exception as exc:
        raise AIServiceError(f"The AI service failed ({exc.__class__.__name__}). Please try again.") from exc
