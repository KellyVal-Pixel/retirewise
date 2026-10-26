"""RetireWise assistant: plain-language explanations and the "Ask RetireWise" chat.

Everything here is rule-based and runs offline: replies are built from
templates filled in with the user's own numbers. No API key or outside
service is needed.
"""


def _money(x: float) -> str:
    return f"${x:,.0f}"


def explain(inputs: dict, result: dict) -> str:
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


def chat_reply(question: str, inputs: dict, result: dict) -> str:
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
