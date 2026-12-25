import json
from datetime import date

import pytest

from money_agent import db
from money_agent.seed import seed
from money_agent.tools import TOOLS, Ledger, ToolError, openai_tools, preview_tool, run_tool

TODAY = date(2026, 11, 18)  # day 18 of a 30-day month, like the demo story


@pytest.fixture
def ledger(any_db):
    return Ledger(any_db, today=lambda: TODAY)


def test_add_expense_defaults_to_today_and_reports_budget(ledger):
    ledger.set_budget("Food & Drinks", 3600)
    out = ledger.add_expense(350, "food & drinks", merchant="Habesha Restaurant")
    assert out["spent_on"] == "2026-11-18"
    assert out["category"] == "Food & Drinks"  # case is normalised
    assert out["month_spent_in_category"] == 350
    assert out["monthly_limit"] == 3600
    assert out["status"] == "ok"


def test_demo_story_numbers(ledger):
    """3,060 of 3,600 spent by day 18 -> 85% used, about 1,500 birr over at this pace."""
    ledger.set_budget("Food & Drinks", 3600)
    ledger.add_expense(3060, "Food & Drinks", spent_on="2026-11-10")
    status = ledger.check_budgets()["budgets"][0]
    assert status["used_pct"] == 85
    assert status["status"] == "watch"
    assert status["projected_month_total"] == 5100
    forecast = ledger.forecast_month("Food & Drinks")
    assert forecast["projected_over_by"] == 1500
    assert forecast["days_left"] == 12


def test_get_spending_by_period(ledger):
    ledger.add_expense(200, "Transport", spent_on="2026-11-17")  # Monday this week
    ledger.add_expense(80, "Food & Drinks", spent_on="2026-11-18")
    ledger.add_expense(500, "Groceries", spent_on="2026-11-14")  # last week
    ledger.add_expense(900, "Groceries", spent_on="2026-10-30")  # last month
    week = ledger.get_spending("this_week")
    assert week["total"] == 280
    assert ledger.get_spending("last_week")["total"] == 500
    assert ledger.get_spending("this_month")["total"] == 780
    assert ledger.get_spending("last_month")["total"] == 900
    assert ledger.get_spending("this_month", category="Groceries")["total"] == 500


def test_correction_flow(ledger):
    saved = ledger.add_expense(350, "Food & Drinks", merchant="Habesha Restaurant")
    updated = ledger.update_expense(saved["saved_expense_id"], category="Business", note="work lunch")
    assert updated["updated_expense"]["category"] == "Business"
    ledger.remember("merchant:Habesha Restaurant", "usually Business (work lunches)")
    assert ledger.memories() == {"merchant:Habesha Restaurant": "usually Business (work lunches)"}
    ledger.delete_expense(saved["saved_expense_id"])
    assert ledger.list_expenses()["expenses"] == []


@pytest.mark.parametrize("kwargs, message", [
    ({"amount": -5, "category": "Transport"}, "greater than zero"),
    ({"amount": 50, "category": "Snacks"}, "Unknown category"),
    ({"amount": 50, "category": "Transport", "spent_on": "18/11/2026"}, "YYYY-MM-DD"),
    ({"amount": 50, "category": "Transport", "spent_on": "2026-12-01"}, "future"),
])
def test_add_expense_rejects_bad_input(ledger, kwargs, message):
    with pytest.raises(ToolError, match=message):
        ledger.add_expense(**kwargs)


def test_run_tool_returns_errors_to_the_model(ledger):
    output, is_error = run_tool(ledger, "delete_expense", {"expense_id": 999})
    assert is_error and "No expense with id 999" in json.loads(output)["error"]
    output, is_error = run_tool(ledger, "add_expense", {"amount": 10, "category": "Transport", "hack": 1})
    assert is_error and "Unexpected fields" in json.loads(output)["error"]
    output, is_error = run_tool(ledger, "drop_tables", {})
    assert is_error


def test_tool_schemas_match_ledger_methods():
    for tool in TOOLS:
        schema = tool["input_schema"]
        assert set(schema["required"]) <= set(schema["properties"])
        assert callable(getattr(Ledger, tool["name"]))


def test_openai_tool_format_is_portable():
    tools = {t["function"]["name"]: t for t in openai_tools()}
    assert set(tools) == {t["name"] for t in TOOLS}
    assert all(t["type"] == "function" for t in tools.values())
    assert "parameters" not in tools["check_budgets"]["function"]  # no-input tools leave it out
    text = json.dumps(list(tools.values()))
    assert "additionalProperties" not in text and '"format"' not in text


def test_seed_creates_data_and_budgets(ledger):
    n = seed(ledger)
    assert n > 50
    report = ledger.check_budgets()
    assert len(report["budgets"]) == 6
    assert ledger.get_spending("this_month")["total"] > 0


def test_update_expense_rejects_future_date(ledger):
    saved = ledger.add_expense(100, "Transport")
    with pytest.raises(ToolError, match="future"):
        ledger.update_expense(saved["saved_expense_id"], spent_on="2026-12-01")


def test_same_purchase_twice_is_flagged_as_duplicate(ledger):
    ledger.add_expense(1250, "Groceries", merchant="CORNER SUPERMARKET", source="sms")
    with pytest.raises(ToolError, match="Possible duplicate: expense #1"):
        ledger.add_expense(1250, "Groceries", merchant="Corner Supermarket", source="receipt")
    ledger.add_expense(1250, "Groceries", merchant="Corner Supermarket", allow_duplicate=True)
    ledger.add_expense(80, "Food & Drinks")  # no merchant: two coffees a day are normal
    ledger.add_expense(80, "Food & Drinks")
    assert ledger.get_spending("today")["number_of_expenses"] == 4


def test_delete_is_previewed_not_run(ledger):
    saved = ledger.add_expense(350, "Food & Drinks", merchant="Habesha Restaurant")
    output, is_error = preview_tool(ledger, "delete_expense", {"expense_id": saved["saved_expense_id"]})
    assert not is_error and json.loads(output)["status"] == "waiting_for_user_approval"
    assert ledger.list_expenses()["expenses"], "nothing is deleted by a preview"
    _, is_error = preview_tool(ledger, "delete_expense", {"expense_id": 999})
    assert is_error


def test_forget_removes_a_memory(ledger):
    ledger.remember("merchant:Tomoca", "usually Food & Drinks")
    ledger.forget("merchant:Tomoca")
    assert ledger.memories() == {}
    with pytest.raises(ToolError):
        ledger.forget("merchant:Tomoca")


# ---------------------------------------------------------------- the user's own categories
def test_own_category_can_be_added_used_and_budgeted(ledger):
    assert ledger.add_category("  church   &  charity ") == {"added_category": "church & charity"}
    cats = ledger.categories()
    assert cats[-1] == "Other" and "church & charity" in cats  # Other stays last
    out = ledger.add_expense(500, "Church & Charity")           # any capitalisation works
    assert out["category"] == "church & charity"
    assert ledger.set_budget("CHURCH & CHARITY", 1000)["monthly_limit"] == 1000


@pytest.mark.parametrize("name, problem", [
    ("x", "at least 2 letters"), ("a" * 31, "up to 30"), ("Food, drinks", "letters, numbers"),
    ("transport", "already a category"),
])
def test_bad_category_names_are_refused(ledger, name, problem):
    with pytest.raises(ToolError, match=problem):
        ledger.add_category(name)


def test_own_category_limit(ledger):
    for i in range(20):
        ledger.add_category(f"Mine {i}")
    with pytest.raises(ToolError, match="up to 20"):
        ledger.add_category("One too many")


def test_remove_only_unused_own_categories(ledger):
    ledger.add_category("Car")
    ledger.add_category("Gym")
    ledger.set_budget("Gym", 800)
    ledger.add_expense(1200, "Car")
    with pytest.raises(ToolError, match="used by 1 saved payment"):
        ledger.remove_category("Car")
    with pytest.raises(ToolError, match="isn't one of your own"):
        ledger.remove_category("Transport")
    assert ledger.remove_category("gym") == {"removed_category": "Gym"}
    assert "Gym" not in ledger.categories()
    assert ledger.check_budgets()["budgets"] == []  # its budget went with it


def test_unknown_category_still_refused_and_tool_list_follows_the_ledger(ledger):
    with pytest.raises(ToolError, match="Unknown category"):
        ledger.add_expense(100, "Car")
    ledger.add_category("Car")
    tools = {t["function"]["name"]: t["function"] for t in openai_tools(ledger.categories())}
    assert "Car" in tools["add_expense"]["parameters"]["properties"]["category"]["enum"]
    assert "Car" not in openai_tools()[0]["function"]["parameters"]["properties"]["category"]["enum"]


def test_dashboard_queries_work_with_and_without_exclusions(ledger):
    ledger.add_expense(12000, "Rent & Utilities", spent_on="2026-11-01")
    ledger.add_expense(200, "Transport", spent_on="2026-11-01")
    every = {d["day"]: d["total"] for d in ledger.daily_spending("this_month")}
    everyday = {d["day"]: d["total"] for d in ledger.daily_spending("this_month", exclude={"Rent & Utilities"})}
    assert every["2026-11-01"] == 12200 and everyday["2026-11-01"] == 200
    assert len(ledger.expenses_in("this_month")) == 2
    assert ledger.forecast_month()["spent_so_far"] == 12200
