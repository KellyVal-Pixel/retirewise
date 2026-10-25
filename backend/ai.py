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
