"""Tests for market-cycle comparisons and the historical data."""
import pytest

from backend import market
from backend.calculator import RetirementInputs, project

PLAN = dict(current_age=30, retirement_age=65, current_savings=10_000, annual_salary=60_000,
            contribution_rate=0.06, employer_match_rate=0.5, employer_match_cap=0.06,
            annual_return=0.06, salary_growth=0.02, retirement_goal=1_000_000)


def test_history_matches_known_figures():
    # Widely published S&P 500 results: 1990s about +18%/yr, 2000s about -1%/yr
    assert market.annualized(1990, 10) == pytest.approx(18.0, abs=0.1)
    assert market.annualized(2000, 10) == pytest.approx(-1.0, abs=0.1)
    h = market.history()
    assert h["long_run_average"] == pytest.approx(10.0, abs=0.2)
    assert h["cycles"]["10"]["worst"] == {"label": "1929–1938", "return": -1.7}


def test_presets_stay_inside_slider():
    for c in market.history()["cycles"].values():
        assert all(-15 <= p["return"] <= 15 for p in c["presets"])
        returns = [p["return"] for p in c["presets"]]
        assert returns == sorted(returns)


def test_cycle_at_plan_rate_changes_nothing():
    r = market.compare(PLAN, market_return=0.06, cycle_years=10)
    assert r["at_cycle_end"]["difference"] == 0
    assert r["at_retirement"]["difference"] == 0


def test_bad_cycle_hurts_good_cycle_helps():
    bad = market.compare(PLAN, -0.10, 10)
    flat = market.compare(PLAN, 0.0, 10)
    good = market.compare(PLAN, 0.10, 10)
    assert bad["at_retirement"]["market"] < flat["at_retirement"]["market"] \
        < bad["at_retirement"]["plan"] < good["at_retirement"]["market"]


def test_longer_bad_cycle_hurts_more():
    five = market.compare(PLAN, -0.10, 5)["at_retirement"]["market"]
    ten = market.compare(PLAN, -0.10, 10)["at_retirement"]["market"]
    assert ten < five


def test_cycle_only_affects_its_years():
    r = market.compare(PLAN, 0.0, 5)
    assert r["cycle_end_age"] == 35
    # Zero return for 5 years: balance = savings + 5 years of contributions and match
    expected = 10_000 + sum(60_000 * 1.02 ** i * (0.06 + 0.03) for i in range(5))
    assert r["at_cycle_end"]["market"] == pytest.approx(expected, rel=1e-6)


def test_cycle_longer_than_time_to_retirement_is_capped():
    r = market.compare({**PLAN, "current_age": 60}, -0.05, 10)
    assert r["cycle_years"] == 5 and r["cycle_end_age"] == 65


def test_calculator_yearly_override_defaults_to_plan_return():
    ri = RetirementInputs(**PLAN)
    assert project(ri, yearly_returns=None).final_balance == project(ri).final_balance
