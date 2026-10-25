"""Pytest unit tests for the calculation engine."""
import pytest

from backend.calculator import RetirementInputs, employer_match, project


def make_inputs(**overrides):
    base = dict(current_age=30, retirement_age=65, current_savings=10_000,
                annual_salary=60_000, contribution_rate=0.06,
                employer_match_rate=0.5, employer_match_cap=0.06,
                annual_return=0.06, salary_growth=0.0, retirement_goal=1_000_000)
    base.update(overrides)
    return RetirementInputs(**base)


def test_employer_match_is_capped():
    # Contributing 10% but employer only matches up to 6% at 50%
    assert employer_match(100_000, 0.10, 0.5, 0.06) == pytest.approx(3_000)


def test_employer_match_below_cap():
    assert employer_match(100_000, 0.04, 0.5, 0.06) == pytest.approx(2_000)


def test_zero_return_is_just_sum_of_money_in():
    r = project(make_inputs(annual_return=0.0, current_age=60, retirement_age=62))
    # 2 years x (3,600 own + 1,800 match) + 10,000 starting
    assert r.final_balance == pytest.approx(10_000 + 2 * (3_600 + 1_800))
    assert r.total_growth == pytest.approx(0)


def test_higher_contribution_increases_balance():
    low = project(make_inputs(contribution_rate=0.04))
    high = project(make_inputs(contribution_rate=0.10))
    assert high.final_balance > low.final_balance


def test_employer_match_increases_balance():
    none = project(make_inputs(employer_match_rate=0.0))
    some = project(make_inputs(employer_match_rate=1.0))
    assert some.final_balance > none.final_balance


def test_later_retirement_increases_balance():
    assert project(make_inputs(retirement_age=67)).final_balance > \
           project(make_inputs(retirement_age=62)).final_balance


def test_more_savings_increases_balance():
    assert project(make_inputs(current_savings=50_000)).final_balance > \
           project(make_inputs(current_savings=0)).final_balance


def test_yearly_rows_match_years():
    r = project(make_inputs(current_age=40, retirement_age=50))
    assert len(r.yearly) == 10


def test_gap_and_on_track():
    r = project(make_inputs(retirement_goal=1))
    assert r.on_track and r.gap < 0


def test_invalid_ages_raise():
    with pytest.raises(ValueError):
        project(make_inputs(current_age=65, retirement_age=60))
