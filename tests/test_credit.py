"""The loan-readiness scorecard: exact explanations, affordability rules and the tool wrapper."""
import json
import math
from datetime import date

import pytest

from money_agent import credit, db
from money_agent.tools import Ledger, ToolError, run_tool

# A tiny hand-made scorecard, so these tests don't depend on the trained numbers.
CARD = {
    "average_logit": 1.0,
    "features": {
        "checking_account": {"coefs": {"overdrawn": -0.5, "low_balance": 0.0, "healthy_balance": 0.3,
                                       "no_account": 0.6}, "average": 0.1},
        "loan_length": {"coefs": {"up_to_12_months": 0.4, "13_to_24_months": 0.1, "25_to_36_months": -0.2,
                                  "over_36_months": -0.6}, "average": 0.0},
        "repayment_burden": {"coefs": {"under_20_pct": 0.3, "20_to_25_pct": 0.1, "25_to_35_pct": -0.1,
                                       "over_35_pct": -0.4}, "average": 0.0},
    },
}


def test_points_add_up_to_the_score():
    result = credit.score({"checking_account": "overdrawn", "loan_length": "over_36_months"}, CARD)
    assert result["score"] == 500 + sum(f["points"] for f in result["factors"])
    assert result["factors"][0] == {"factor": "checking_account", "answer": "overdrawn",
                                    "points": round(-0.6 * 20 / math.log(2))}
    expected = 1 / (1 + math.exp(-(1.0 - 0.6 - 0.6)))
    assert result["chance_of_repaying_pct"] == round(expected * 100)


def test_missing_answers_count_as_average():
    result = credit.score({}, CARD)
    assert result["score"] == 500 and result["factors"] == []


def test_answers_map_to_dataset_codes():
    line = "A11 6 A34 A43 1169 A65 A75 4 A93 A101 4 A121 67 A143 A152 2 A173 1 A192 A201 1".split()
    row = credit.encode_row(line)
    assert row["checking_account"] == "overdrawn"
    assert row["loan_length"] == "up_to_12_months"
    assert row["purpose"] == "home_items"
    assert row["repayment_burden"] == "over_35_pct"
    assert row["loans_at_this_bank"] == "two_or_more"
    assert "age" not in row and "sex" not in row


def test_unaffordable_loan_fails_the_rule_and_suggests_help(monkeypatch):
    monkeypatch.setattr(credit, "load_scorecard", lambda: CARD)
    # 9,583 a month out of 10,000 left: far over the 50% limit. Over 36 or 48 months it fits.
    result = credit.assess(100_000, 12, monthly_income=20_000, monthly_spending=10_000, answers={})
    assert result["verdict"] == "not_affordable" and not result["affordable"]
    assert result["monthly_repayment"] == round(100_000 * 1.15 / 12)
    assert "limit is 50%" in result["rules_failed"][0]
    assert all(a["verdict"] != "not_affordable" for a in result["what_would_help"])
    assert result["what_would_help"][0]["loan_amount"] == 100_000  # the full amount, just over longer
    assert result["what_would_help"][0]["months"] == 36
    # The agent repeats words, not codes: a reply once said "The verdict is medium_risk".
    assert result["verdict_in_words"] == "not affordable"
    assert all("_" not in a["verdict_in_words"] for a in result["what_would_help"])


def test_no_money_left_is_never_affordable(monkeypatch):
    monkeypatch.setattr(credit, "load_scorecard", lambda: CARD)
    result = credit.assess(1_000, 12, monthly_income=10_000, monthly_spending=12_000, answers={})
    assert result["verdict"] == "not_affordable"
    assert result["repayment_share_of_money_left_pct"] is None


def test_tool_uses_the_ledger_for_spending(monkeypatch):
    monkeypatch.setattr(credit, "load_scorecard", lambda: CARD)
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 11, 15))
    ledger.add_expense(6_000, "Rent & Utilities", spent_on="2026-11-01")
    out = ledger.check_loan_readiness(loan_amount=12_000, months=12, monthly_income=30_000,
                                      checking_account="healthy_balance")
    assert out["monthly_spending_used"] == 6_000
    assert out["monthly_spending_source"].startswith("this month's forecast")
    assert "savings" in out["not_answered"]


@pytest.mark.parametrize("years, band", [
    (0.5, "under_1_year"), (1, "1_to_4_years"), (3.9, "1_to_4_years"), (4, "4_to_7_years"),
    (5, "4_to_7_years"), (7, "7_plus_years"), (20, "7_plus_years"),
])
def test_years_in_job_map_to_the_dataset_bands(years, band):
    assert credit.employment_level(years) == band


def test_tool_picks_the_employment_band_from_years():
    # The model once turned "worked here 5 years" into 1_to_4_years. The code now decides.
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 11, 15))
    output, is_error = run_tool(ledger, "check_loan_readiness",
                                {"loan_amount": 60_000, "months": 24, "monthly_income": 35_000,
                                 "monthly_spending": 20_000, "years_in_job": 5, "employment": "1_to_4_years"})
    assert not is_error
    employment = next(f for f in json.loads(output)["factors"] if f["factor"] == "employment")
    assert employment["answer"] == "4_to_7_years"


@pytest.mark.parametrize("args, message", [
    ({"loan_amount": 1000, "months": 0, "monthly_income": 5000}, "1 to 120"),
    ({"loan_amount": 1000, "months": 12, "monthly_income": 5000, "savings": "lots"}, "savings must be one of"),
    ({"loan_amount": 1000, "months": 12, "monthly_income": 5000, "age": "30"}, "Unexpected fields"),
    ({"loan_amount": 1000, "months": 12, "monthly_income": 5000, "years_in_job": -1}, "0 to 70"),
])
def test_tool_rejects_bad_input(args, message):
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 11, 15))
    output, is_error = run_tool(ledger, "check_loan_readiness", args)
    assert is_error and message in output


def test_trained_scorecard_is_shipped_and_complete():
    card = credit.load_scorecard()
    assert set(card["features"]) == set(credit.FEATURES)
    for name, feature in card["features"].items():
        assert set(feature["coefs"]) == set(credit.FEATURES[name]["levels"])
    assert 0.6 < card["metrics"]["scorecard_auc"] < 0.95
