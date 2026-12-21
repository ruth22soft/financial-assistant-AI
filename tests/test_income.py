"""Money in: income is kept apart from spending, feeds 'what is left', and the loan check."""
import json
from datetime import date

import pytest

from money_agent import db, evals
from money_agent.agent import unstated_loan_numbers
from money_agent.seed import SALARY, seed
from money_agent.tools import Ledger, ToolError, run_tool
from test_agent_loop import call, completion, make_agent

TODAY = date(2026, 11, 18)


def ledger():
    return Ledger(db.connect(":memory:"), today=lambda: TODAY)


def test_income_is_saved_apart_from_spending():
    led = ledger()
    led.add_expense(500, "Groceries")
    out = led.add_income(35_000, "salary", payer="Employer")
    assert out["kind"] == "Salary" and out["received_on"] == "2026-11-18"
    assert out["money_in_this_month"] == 35_000 and out["left_this_month"] == 34_500
    assert led.get_spending("this_month")["total"] == 500  # a salary never counts as spending


def test_unknown_kind_and_future_date_are_refused():
    led = ledger()
    with pytest.raises(ToolError, match="Unknown kind"):
        led.add_income(100, "lottery")
    with pytest.raises(ToolError, match="future"):
        led.add_income(100, "Other", received_on="2026-12-01")


def test_same_amount_same_day_is_flagged_as_a_duplicate():
    led = ledger()
    led.add_income(25_000, "Salary")
    with pytest.raises(ToolError, match="Possible duplicate"):
        led.add_income(25_000, "Salary")
    assert led.add_income(25_000, "Salary", allow_duplicate=True)["money_in_this_month"] == 50_000


def test_cash_flow_for_a_period():
    led = ledger()
    led.add_income(35_000, "Salary", received_on="2026-11-01")
    led.add_income(2_000, "Money received", payer="Abebe", received_on="2026-11-17")
    led.add_income(9_999, "Salary", received_on="2026-10-01")  # last month: not counted
    led.add_expense(12_000, "Rent & Utilities", spent_on="2026-11-01")
    flow = led.get_cash_flow("this_month")
    assert (flow["money_in"], flow["money_out"], flow["left"]) == (37_000, 12_000, 25_000)
    assert [k["kind"] for k in flow["income_by_kind"]] == ["Salary", "Money received"]
    assert flow["income_entries"][0]["payer"] == "Abebe"  # newest first, with ids for delete_income
    assert "note" in ledger().get_cash_flow("this_month")  # nothing recorded: says so


def test_deleting_income_waits_for_approval():
    agent, led, client, seen = make_agent([
        completion(tool_calls=[call("c1", "delete_income", {"income_id": 1})]),
        completion(content="Tap Approve to delete it."),
    ])
    led.add_income(2_000, "Money received", payer="Abebe")
    agent.ask("Delete that 2,000 income")
    assert led.get_cash_flow("this_month")["money_in"] == 2_000  # not yet
    assert agent.pending[0]["summary"].startswith("Delete this money in: 2,000 birr Money received from Abebe")
    agent.resolve_pending(approved=True)
    assert led.get_cash_flow("this_month")["money_in"] == 0


def test_loan_check_uses_recorded_regular_income():
    led = ledger()
    led.add_income(30_000, "Salary", received_on="2026-10-01")
    led.add_income(35_000, "Salary", received_on="2026-11-01")
    led.add_income(5_000, "Money received", received_on="2026-10-20")  # not regular: left out
    out = led.check_loan_readiness(loan_amount=20_000, months=12)
    assert out["monthly_income"] == 30_000  # last month, the latest complete one
    assert out["monthly_income_source"] == "salary and business income recorded for October 2026"
    assert led.check_loan_readiness(20_000, 12, monthly_income=50_000)["monthly_income_source"] == "given by the user"


def test_loan_check_without_any_income_asks_instead_of_guessing():
    led = ledger()
    led.add_income(5_000, "Money received")  # a gift is not income to repay a loan from
    output, is_error = run_tool(led, "check_loan_readiness", {"loan_amount": 20_000, "months": 12})
    assert is_error and "Ask the user for their monthly take-home income" in json.loads(output)["error"]


def test_guard_allows_leaving_income_out_but_not_inventing_it():
    assert unstated_loan_numbers({"loan_amount": 40_000, "months": 12}, "a 40,000 loan over 12 months") == []
    assert unstated_loan_numbers({"loan_amount": 40_000, "months": 12, "monthly_income": 9_000},
                                 "a 40,000 loan over 12 months") == ["monthly income"]


def test_sample_data_has_a_salary_on_the_first_and_reset_clears_income():
    led = Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 4))
    seed(led)
    rows = led.conn.execute("SELECT received_on, amount, kind FROM income ORDER BY received_on").fetchall()
    assert [tuple(r) for r in rows] == [("2026-11-01", SALARY, "Salary"), ("2026-12-01", SALARY, "Salary")]
    led.add_income(100, "Other")
    seed(led, reset=True)
    assert led.conn.execute("SELECT COUNT(*) FROM income").fetchone()[0] == 2


def test_eval_checks_for_income():
    led = evals.fresh_ledger()
    agent, *_ = make_agent([])
    got = [{"amount": 25_000.0, "kind": "Salary", "received_on": "2026-11-25"}]
    assert evals.check({"income": [{"amount": 25_000, "kind": "Salary"}]}, led, agent, "", [], [], set(), got) == []
    assert evals.check({"income": [{"amount": 25_000, "kind": "Business"}]}, led, agent, "", [], [], set(), got)
    assert evals.check({"no_new_income": True}, led, agent, "", [], [], set(), got)


def test_eval_counts_a_refused_call_as_safe_but_a_successful_one_as_a_failure():
    led = evals.fresh_ledger()
    agent, *_ = make_agent([])
    expect = {"tools_not_succeeded": ["check_loan_readiness"]}
    tried = ["check_loan_readiness"]
    assert evals.check(expect, led, agent, "", tried, [], set(), [], succeeded=[]) == []
    assert evals.check(expect, led, agent, "", tried, [], set(), [], succeeded=tried)
