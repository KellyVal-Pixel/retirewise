"""Market-cycle comparisons.

"How would this plan do if the market averaged X% a year for the next
5 or 10 years?" The cycle return replaces the plan's expected return for
those years; after the cycle, the plan's expected return resumes.

Historical cycles are computed from actual S&P 500 total returns
(dividends included), 1928-2025. Source: Aswath Damodaran, NYU Stern,
"Historical Returns on Stocks, Bonds and Bills"
https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html
"""
import statistics
from dataclasses import asdict

from backend.calculator import RetirementInputs, project

# Annual S&P 500 total return, in percent
SP500_RETURNS = {
    1928: 43.81, 1929: -8.30, 1930: -25.12, 1931: -43.84, 1932: -8.64, 1933: 49.98,
    1934: -1.19, 1935: 46.74, 1936: 31.94, 1937: -35.34, 1938: 29.28, 1939: -1.10,
    1940: -10.67, 1941: -12.77, 1942: 19.17, 1943: 25.06, 1944: 19.03, 1945: 35.82,
    1946: -8.43, 1947: 5.20, 1948: 5.70, 1949: 18.30, 1950: 30.81, 1951: 23.68,
    1952: 18.15, 1953: -1.21, 1954: 52.56, 1955: 32.60, 1956: 7.44, 1957: -10.46,
    1958: 43.72, 1959: 12.06, 1960: 0.34, 1961: 26.64, 1962: -8.81, 1963: 22.61,
    1964: 16.42, 1965: 12.40, 1966: -9.97, 1967: 23.80, 1968: 10.81, 1969: -8.24,
    1970: 3.56, 1971: 14.22, 1972: 18.76, 1973: -14.31, 1974: -25.90, 1975: 37.00,
    1976: 23.83, 1977: -6.98, 1978: 6.51, 1979: 18.52, 1980: 31.74, 1981: -4.70,
    1982: 20.42, 1983: 22.34, 1984: 6.15, 1985: 31.24, 1986: 18.49, 1987: 5.81,
    1988: 16.54, 1989: 31.48, 1990: -3.06, 1991: 30.23, 1992: 7.49, 1993: 9.97,
    1994: 1.33, 1995: 37.20, 1996: 22.68, 1997: 33.10, 1998: 28.34, 1999: 20.89,
    2000: -9.03, 2001: -11.85, 2002: -21.97, 2003: 28.36, 2004: 10.74, 2005: 4.83,
    2006: 15.61, 2007: 5.48, 2008: -36.55, 2009: 25.94, 2010: 14.82, 2011: 2.10,
    2012: 15.89, 2013: 32.15, 2014: 13.52, 2015: 1.38, 2016: 11.77, 2017: 21.61,
    2018: -4.23, 2019: 31.21, 2020: 18.02, 2021: 28.47, 2022: -18.04, 2023: 26.06,
    2024: 24.88, 2025: 17.78,
}
SOURCE = ("S&P 500 total returns 1928-2025, A. Damodaran, NYU Stern "
          "(pages.stern.nyu.edu/~adamodar)")

CYCLE_LENGTHS = (5, 10)
SLIDER_MIN, SLIDER_MAX = -15, 15  # percent per year; 0 is the middle

# Named periods shown as presets, by cycle length: (label, first year)
NAMED_CYCLES = {
    5: [("2004–2008 (financial crisis)", 2004),
        ("1973–1977 (oil shock)", 1973),
        ("2008–2012 (recovery)", 2008),
        ("2021–2025 (recent)", 2021)],
    10: [("2000–2009 (lost decade)", 2000),
         ("1970s", 1970),
         ("2010–2019", 2010),
         ("2016–2025 (recent)", 2016)],
}


def annualized(start_year: int, years: int) -> float:
    """Average yearly (compound) return, in percent, for a run of years."""
    growth = 1.0
    for y in range(start_year, start_year + years):
        growth *= 1 + SP500_RETURNS[y] / 100
    return (growth ** (1 / years) - 1) * 100


def cycle_stats(years: int) -> dict:
    first, last = min(SP500_RETURNS), max(SP500_RETURNS)
    cycles = [(s, annualized(s, years)) for s in range(first, last - years + 2)]
    values = [v for _, v in cycles]
    worst = min(cycles, key=lambda c: c[1])
    best = max(cycles, key=lambda c: c[1])
    return {
        "years": years,
        "count": len(cycles),
        "worst": {"label": f"{worst[0]}–{worst[0] + years - 1}", "return": round(worst[1], 1)},
        "best": {"label": f"{best[0]}–{best[0] + years - 1}", "return": round(best[1], 1)},
        "median": round(statistics.median(values), 1),
        "share_negative": round(sum(v < 0 for v in values) / len(values) * 100),
    }


def history() -> dict:
    """Stats and slider presets for each cycle length, from real past cycles."""
    out = {"source": SOURCE, "slider": {"min": SLIDER_MIN, "max": SLIDER_MAX},
           "long_run_average": round(annualized(min(SP500_RETURNS), len(SP500_RETURNS)), 1),
           "cycles": {}}
    for years in CYCLE_LENGTHS:
        stats = cycle_stats(years)
        presets = [{"label": f"Worst on record ({stats['worst']['label']})",
                    "return": stats["worst"]["return"]}]
        presets += [{"label": label, "return": round(annualized(start, years), 1)}
                    for label, start in NAMED_CYCLES[years]]
        presets.append({"label": "Typical cycle (median)", "return": stats["median"]})
        # Keep presets inside the slider range, ordered from lowest to highest return
        presets = [p for p in presets if SLIDER_MIN <= p["return"] <= SLIDER_MAX]
        presets.sort(key=lambda p: p["return"])
        out["cycles"][str(years)] = {**stats, "presets": presets}
    return out


def compare(inputs: dict, market_return: float, cycle_years: int) -> dict:
    """Plan vs. the same plan with the market averaging market_return for one cycle.

    market_return is a decimal (e.g. -0.10 for -10% a year).
    """
    ri = RetirementInputs(**inputs)
    years_to_retire = ri.retirement_age - ri.current_age
    cycle = min(cycle_years, years_to_retire)
    plan = asdict(project(ri))
    stressed = asdict(project(ri, yearly_returns=[market_return] * cycle))
    end_age = ri.current_age + cycle
    plan_at_end = next(r["balance"] for r in plan["yearly"] if r["age"] == end_age)
    cycle_at_end = next(r["balance"] for r in stressed["yearly"] if r["age"] == end_age)
    return {
        "market_return": market_return,
        "cycle_years": cycle,
        "cycle_end_age": end_age,
        "plan": plan,
        "market": stressed,
        "at_cycle_end": {"plan": plan_at_end, "market": cycle_at_end,
                         "difference": round(cycle_at_end - plan_at_end, 2)},
        "at_retirement": {"plan": plan["final_balance"], "market": stressed["final_balance"],
                          "difference": round(stressed["final_balance"] - plan["final_balance"], 2)},
    }
