"""RetireWise calculation engine.

Pure Python, no web or database code, so it is easy to unit-test with Pytest.
"""
from dataclasses import dataclass, field


@dataclass
class RetirementInputs:
    current_age: int
    retirement_age: int
    current_savings: float
    annual_salary: float
    contribution_rate: float          # employee %, e.g. 0.06 for 6%
    employer_match_rate: float        # employer matches this % of your contribution, e.g. 0.5 = 50%
    employer_match_cap: float         # match applies up to this % of salary, e.g. 0.06
    annual_return: float = 0.06       # expected investment return
    salary_growth: float = 0.02       # annual raise
    retirement_goal: float = 1_000_000


@dataclass
class ProjectionResult:
    final_balance: float
    total_contributions: float
    total_employer_match: float
    total_growth: float
    goal: float
    gap: float                        # positive = shortfall, negative = surplus
    on_track: bool
    yearly: list = field(default_factory=list)


def employer_match(salary: float, contribution_rate: float,
                   match_rate: float, match_cap: float) -> float:
    """Employer contribution for one year."""
    matched_portion = min(contribution_rate, match_cap)
    return salary * matched_portion * match_rate


def project(inputs: RetirementInputs, yearly_returns: list[float] | None = None) -> ProjectionResult:
    """Project savings year by year until retirement.

    yearly_returns (optional) overrides the expected return for the first
    years, e.g. [-0.05] * 5 for a five-year market downturn. Years beyond the
    list use inputs.annual_return.
    """
    if inputs.retirement_age <= inputs.current_age:
        raise ValueError("Retirement age must be greater than current age.")
    if not 0 <= inputs.contribution_rate <= 1:
        raise ValueError("Contribution rate must be between 0 and 1.")

    balance = inputs.current_savings
    salary = inputs.annual_salary
    total_contrib = total_match = 0.0
    yearly = []

    yearly_returns = yearly_returns or []
    for year, age in enumerate(range(inputs.current_age, inputs.retirement_age), start=1):
        rate = yearly_returns[year - 1] if year <= len(yearly_returns) else inputs.annual_return
        contrib = salary * inputs.contribution_rate
        match = employer_match(salary, inputs.contribution_rate,
                               inputs.employer_match_rate, inputs.employer_match_cap)
        # Contributions are added through the year; simple model: add, then grow.
        balance = (balance + contrib + match) * (1 + rate)
        total_contrib += contrib
        total_match += match
        yearly.append({"year": year, "age": age + 1, "balance": round(balance, 2),
                       "contribution": round(contrib, 2), "employer_match": round(match, 2)})
        salary *= 1 + inputs.salary_growth

    growth = balance - inputs.current_savings - total_contrib - total_match
    gap = inputs.retirement_goal - balance
    return ProjectionResult(
        final_balance=round(balance, 2),
        total_contributions=round(total_contrib, 2),
        total_employer_match=round(total_match, 2),
        total_growth=round(growth, 2),
        goal=inputs.retirement_goal,
        gap=round(gap, 2),
        on_track=gap <= 0,
        yearly=yearly,
    )
