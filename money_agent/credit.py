"""Loan readiness: a credit-risk scorecard the agent can use as a tool, with an explanation.

The decision is made here, by a trained and tested model plus two plain rules, never by the
language model. The agent only gathers the answers and explains the result in words.

How it works:
  1. Affordability rules: is there money left each month, and would the repayment take more
     than half of it? These come first, as in real lending.
  2. A scorecard (logistic regression) trained on the German Credit dataset (ml/data, see
     ml/train_credit_model.py) estimates the chance the loan is repaid.
  3. Explanation: each answer adds or removes points from the average applicant's 500. For a
     linear model these points are exact, not an approximation, so they always add up.
  4. What-if: the scorecard is re-run with a smaller loan or another length, to show what would help.

Teaching model only: the data is 1,000 German loans from the 1990s, not Ethiopian lending.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

SCORECARD_FILE = Path(__file__).with_name("credit_scorecard.json")

# Each question the agent can ask, its allowed answers, and the dataset codes behind each
# answer (see german.doc in the UCI download). "column" is the field's position in german.data.
# Left out on purpose: sex and marital status, age and foreign-worker status (protected
# characteristics), the loan amount (1990s Deutsche Mark, not comparable to birr), and
# telephone, years at address and number of dependants (weak and hard to justify).
FEATURES: dict[str, dict] = {
    "checking_account": {"column": 0, "question": "Balance in your main current account", "levels": {
        "overdrawn": ["A11"], "low_balance": ["A12"], "healthy_balance": ["A13"], "no_account": ["A14"]}},
    "credit_history": {"column": 2, "question": "Your history with loans", "levels": {
        "no_previous_loans": ["A30"], "repaid_all_at_this_bank": ["A31"], "paying_current_loans_on_time": ["A32"],
        "was_late_before": ["A33"], "loans_elsewhere_or_past_problems": ["A34"]}},
    "purpose": {"column": 3, "question": "What the loan is for", "levels": {
        "car": ["A40", "A41"], "home_items": ["A42", "A43", "A44", "A45"], "education": ["A46", "A48"],
        "business": ["A49"], "other": ["A47", "A410"]}},
    "savings": {"column": 5, "question": "Savings you hold", "levels": {
        "unknown_or_no_savings_account": ["A65"], "small": ["A61"], "medium": ["A62"], "large": ["A63", "A64"]}},
    "employment": {"column": 6, "question": "Time in your current job", "levels": {
        "unemployed": ["A71"], "under_1_year": ["A72"], "1_to_4_years": ["A73"], "4_to_7_years": ["A74"],
        "7_plus_years": ["A75"]}},
    "guarantor": {"column": 9, "question": "Someone sharing or guaranteeing the loan", "levels": {
        "none": ["A101"], "co_applicant": ["A102"], "guarantor": ["A103"]}},
    "property": {"column": 11, "question": "Most valuable thing you own", "levels": {
        "land_or_house": ["A121"], "insurance_or_savings_plan": ["A122"], "car_or_other": ["A123"], "none": ["A124"]}},
    "other_loans": {"column": 13, "question": "Repayments you make elsewhere", "levels": {
        "bank": ["A141"], "store_credit": ["A142"], "none": ["A143"]}},
    "housing": {"column": 14, "question": "Where you live: rent, own, or free (e.g. with family, paying no rent)", "levels": {
        "rent": ["A151"], "own": ["A152"], "free": ["A153"]}},
    "loans_at_this_bank": {"column": 15, "question": "Loans you already have with this lender", "levels": {
        "one_or_none": ["1"], "two_or_more": ["2", "3", "4"]}},
    "job": {"column": 16, "question": "Kind of work", "levels": {
        "unskilled": ["A171", "A172"], "skilled": ["A173"], "highly_skilled_or_self_employed": ["A174"]}},
    # The next two are worked out from the numbers, never asked.
    "loan_length": {"column": 1, "question": "Loan length", "levels": {
        "up_to_12_months": None, "13_to_24_months": None, "25_to_36_months": None, "over_36_months": None}},
    "repayment_burden": {"column": 7, "question": "Repayment as a share of money left each month", "levels": {
        "under_20_pct": ["1"], "20_to_25_pct": ["2"], "25_to_35_pct": ["3"], "over_35_pct": ["4"]}},
}
ASKED = [name for name in FEATURES if name not in ("loan_length", "repayment_burden")]

# Answers that score well in this dataset for reasons that won't hold for a real borrower. The
# bank only lent to applicants with these answers when they were strong in other ways, so the data
# shows only those survivors (selection bias). The explanation makes this visible; we flag it.
QUIRKS = {
    ("checking_account", "no_account"): "In this old dataset, people with no current account repaid more often; "
                                        "that reflects who the bank chose to lend to, not a real advantage.",
    ("credit_history", "loans_elsewhere_or_past_problems"): "Scores well only because the bank lent to such "
                                        "applicants when they were strong otherwise (selection bias).",
    ("savings", "unknown_or_no_savings_account"): "Means 'unknown' in the data, and scores well for reasons the "
                                        "data can't explain. Don't read it as 'having no savings helps'.",
}

AVERAGE_SCORE = 500
POINTS_PER_DOUBLING = 20           # 20 more points = the odds of repaying doubled (a common scorecard scale)
MAX_REPAYMENT_SHARE = 0.5          # rule: repayment may take at most half of what is left each month
RISK_BANDS = [(0.20, "low_risk"), (0.35, "medium_risk"), (1.01, "high_risk")]  # by chance of not repaying
# How a verdict is said to a person. The codes stay for the app; the agent repeats these words.
VERDICT_WORDS = {"low_risk": "low risk", "medium_risk": "medium risk", "high_risk": "high risk",
                 "not_affordable": "not affordable"}
DEFAULT_INTEREST_PCT = 15.0


def loan_length_level(months: int) -> str:
    if months <= 12:
        return "up_to_12_months"
    if months <= 24:
        return "13_to_24_months"
    if months <= 36:
        return "25_to_36_months"
    return "over_36_months"


def employment_level(years: float) -> str:
    """Years in the current job to the dataset's bands (A72 < 1, A73 1 to <4, A74 4 to <7, A75 7+).

    Done in code, not by the language model: given "5 years" it once picked 1_to_4_years.
    """
    if years < 1:
        return "under_1_year"
    if years < 4:
        return "1_to_4_years"
    if years < 7:
        return "4_to_7_years"
    return "7_plus_years"


def burden_level(share: float) -> str:
    """The dataset records the repayment as a share of disposable income, in four steps."""
    if share < 0.20:
        return "under_20_pct"
    if share < 0.25:
        return "20_to_25_pct"
    if share < 0.35:
        return "25_to_35_pct"
    return "over_35_pct"


def encode_row(fields: list[str]) -> dict[str, str]:
    """Turn one line of german.data into {feature: answer}. Used for training."""
    row = {}
    for name, spec in FEATURES.items():
        value = fields[spec["column"]]
        if name == "loan_length":
            row[name] = loan_length_level(int(value))
            continue
        row[name] = next(level for level, codes in spec["levels"].items() if value in codes)
    return row


@lru_cache(maxsize=1)
def load_scorecard() -> dict:
    if not SCORECARD_FILE.is_file():
        raise FileNotFoundError("The credit model hasn't been trained. Run: python ml/train_credit_model.py")
    return json.loads(SCORECARD_FILE.read_text(encoding="utf-8"))


def score(answers: dict[str, str | None], card: dict | None = None) -> dict:
    """Score a set of answers. A missing answer counts as average, so it adds no points."""
    card = card or load_scorecard()
    scale = POINTS_PER_DOUBLING / math.log(2)
    logit = card["average_logit"]
    factors = []
    for name, feature in card["features"].items():
        level = answers.get(name)
        if level is None:
            continue
        diff = feature["coefs"][level] - feature["average"]
        logit += diff
        factor = {"factor": name, "answer": level, "points": round(diff * scale)}
        if (name, level) in QUIRKS:
            factor["data_quirk"] = QUIRKS[(name, level)]
        factors.append(factor)
    factors.sort(key=lambda f: -abs(f["points"]))
    p_repay = 1 / (1 + math.exp(-logit))
    p_default = 1 - p_repay
    return {
        "score": AVERAGE_SCORE + sum(f["points"] for f in factors),
        "chance_of_repaying_pct": round(p_repay * 100),
        "risk_band": next(band for limit, band in RISK_BANDS if p_default < limit),
        "factors": factors,
    }


def assess(loan_amount: float, months: int, monthly_income: float, monthly_spending: float,
           answers: dict[str, str | None], annual_interest_pct: float = DEFAULT_INTEREST_PCT) -> dict:
    """The full check: affordability rules, the scorecard, its explanation and what-ifs."""
    def plan(amount: float, n: int) -> dict:
        # Flat interest keeps the arithmetic easy to follow; real loans usually reduce interest as you repay.
        payment = amount * (1 + annual_interest_pct / 100 * n / 12) / n
        left = monthly_income - monthly_spending
        share = payment / left if left > 0 else math.inf
        result = score({**answers, "loan_length": loan_length_level(n),
                        "repayment_burden": burden_level(share)})
        affordable = left > 0 and share <= MAX_REPAYMENT_SHARE
        return {"loan_amount": round(amount), "months": n, "monthly_repayment": round(payment),
                "repayment_share_of_money_left_pct": None if math.isinf(share) else round(share * 100),
                "affordable": affordable, **result,
                "verdict": result["risk_band"] if affordable else "not_affordable"}

    main = plan(loan_amount, months)
    left = monthly_income - monthly_spending
    rules = []
    if left <= 0:
        rules.append("Spending is equal to or above income, so there is nothing left to repay a loan from.")
    elif not main["affordable"]:
        rules.append(f"The repayment would take {main['repayment_share_of_money_left_pct']}% of the money left "
                     f"each month; the limit is {MAX_REPAYMENT_SHARE:.0%}.")

    # What-if: the same scorecard on nearby loans. Only options that reach a better verdict count,
    # and the ones closest to the request (most money, then fewest months) come first.
    order = {"low_risk": 0, "medium_risk": 1, "high_risk": 2, "not_affordable": 3}
    alternatives = [plan(loan_amount * share, n) for share in (1.0, 0.75, 0.5) for n in (12, 24, 36, 48, 60)
                    if (share, n) != (1.0, months)]
    better = [a for a in alternatives if order[a["verdict"]] < order[main["verdict"]]]
    better.sort(key=lambda a: (-a["loan_amount"], a["months"], order[a["verdict"]]))

    return {
        **main,
        "verdict_in_words": VERDICT_WORDS[main["verdict"]],
        "money_left_each_month": round(left),
        "monthly_income": round(monthly_income),
        "monthly_spending_used": round(monthly_spending),
        "annual_interest_pct_assumed": annual_interest_pct,
        "rules_failed": rules,
        "not_answered": [q for q in ASKED if answers.get(q) is None],
        "what_would_help": [{**{k: a[k] for k in ("loan_amount", "months", "monthly_repayment", "verdict",
                                                  "chance_of_repaying_pct")},
                             "verdict_in_words": VERDICT_WORDS[a["verdict"]]} for a in better[:2]],
        "about_the_model": ("Teaching scorecard trained on 1,000 German loans (1990s). It is not a lending "
                            "decision; a lender uses its own data and rules."),
    }
