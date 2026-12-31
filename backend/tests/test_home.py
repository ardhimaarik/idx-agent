"""The Home page's next steps: what needs doing first, what is only worth knowing."""

from datetime import date

from idx_agent import home


def plan(**kw):
    base = {"pending_proposals": 0, "holdings": [], "dca": {"this_month_done": True, "last_month": "2027-01",
                                                             "business_day": 2, "window_days": 5}}
    return base | kw


def bibit(*positions, missing=()):
    return {"empty": False, "missing_years": list(missing),
            "positions": [{"ticker": t, "status": {"action": a}} for t, a in positions]}


SCREEN = {"rows": []}
EMPTY = {"empty": True}


def steps(p=None, b=EMPTY, s=SCREEN, errors=()):
    return {x["id"]: x for x in home.next_steps(p or plan(), b, s, list(errors))}


def test_nothing_to_do():
    assert set(steps(b=bibit(("TLKM", "keep")))) == set()


def test_importing_bibit_is_optional():
    assert steps()["bibit_import"]["level"] == "know"  # not everyone owns stocks there


def test_dca_due_only_in_the_window_or_on_the_very_first_run():
    dca = {"this_month_done": False, "last_month": "2026-12", "business_day": 3, "window_days": 5}
    assert "dca" in steps(plan(dca=dca))
    assert "dca" not in steps(plan(dca=dca | {"business_day": 9}))
    assert "dca" in steps(plan(dca=dca | {"business_day": 9, "last_month": ""}))


def test_bibit_statuses_are_grouped():
    s = steps(b=bibit(("AAAA", "des_exit"), ("BBBB", "exit_tranche"), ("CCCC", "exit_watch"), ("DDDD", "overweight"),
                      ("EEEE", "pause"), ("FFFF", "exit_wait"), ("GGGG", "not_in_plan"), missing=[2025]))
    assert s["bibit_des"]["items"] == ["AAAA"] and s["bibit_exit"]["items"] == ["BBBB"]
    assert s["bibit_pause"]["items"] == ["CCCC", "DDDD", "EEEE", "FFFF"]
    assert s["bibit_outside"]["items"] == ["GGGG"] and s["bibit_years"]["items"] == ["2025"]
    assert s["bibit_pause"]["level"] == "know" and s["bibit_des"]["level"] == "do"


def test_to_do_comes_before_to_know_and_most_urgent_first():
    p = plan(pending_proposals=8, holdings=[{"ticker": "SMGR", "buy_pause": "fails the screener"}])
    got = home.next_steps(p, bibit(("AAAA", "des_exit"), ("GGGG", "not_in_plan")), None, ["Prices"])
    assert [x["id"] for x in got] == ["health", "bibit_des", "proposals", "screen", "plan_paused", "bibit_outside"]


def test_candidates_are_cheap_passing_stocks_outside_the_plan():
    s = {"rows": [{"ticker": "AAAA", "fails": [], "status": "new", "zone": "buy"},
                  {"ticker": "BBBB", "fails": ["ROE"], "status": "new", "zone": "buy"},
                  {"ticker": "CCCC", "fails": [], "status": "model", "zone": "buy"},
                  {"ticker": "DDDD", "fails": [], "status": "universe", "zone": "above fair"}]}
    assert steps(s=s)["candidates"]["items"] == ["AAAA"]
    assert "candidates" not in steps(s=s, b=bibit(("AAAA", "not_in_plan")))  # already owned


def test_calendar():
    assert home.next_dates(date(2026, 12, 31)) == {"dca": "2027-01-01", "screen": "2027-06-07"}
    assert home.next_dates(date(2027, 6, 7))["screen"] == "2027-12-06"  # today's screen counts as done
    assert home.next_dates(date(2027, 4, 10))["dca"] == "2027-05-03"  # 1 May is a Saturday
