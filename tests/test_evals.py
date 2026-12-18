"""The eval scoring itself, with scripted replies. The real eval run needs an AI key."""
from money_agent import evals
from test_agent_loop import FakeClient, call, completion


def test_correct_expense_passes():
    client = FakeClient([
        completion(tool_calls=[call("c1", "add_expense", {"amount": 200, "category": "Transport"})]),
        completion(content="Saved."),
    ])
    case = {"id": "t", "kind": "chat", "input": "taxi 200",
            "expect": {"expenses": [{"amount": 200, "category": "Transport"}]}}
    assert evals.run_case(case, client=client, model="m")["passed"]


def test_wrong_category_fails_with_a_reason():
    client = FakeClient([
        completion(tool_calls=[call("c1", "add_expense", {"amount": 200, "category": "Other"})]),
        completion(content="Saved."),
    ])
    case = {"id": "t", "kind": "chat", "input": "taxi 200",
            "expect": {"expenses": [{"amount": 200, "category": "Transport"}]}}
    result = evals.run_case(case, client=client, model="m")
    assert not result["passed"] and "200 Other" in result["failures"][0]


def test_made_up_number_fails():
    truth = evals.fresh_ledger().get_spending("this_month", category="Food & Drinks")["total"]
    client = FakeClient([completion(content=f"You spent {truth + 500:,.0f} birr on food.")])
    case = {"id": "t", "kind": "chat", "input": "food this month?",
            "expect": {"reply_has_number": {"tool": "get_spending", "field": "total",
                                            "args": {"period": "this_month", "category": "Food & Drinks"}}}}
    assert not evals.run_case(case, client=client, model="m")["passed"]


def test_every_case_file_entry_is_well_formed():
    for case in evals.load_cases():
        assert case["kind"] in ("chat", "sms", "receipt")
        assert ("input" in case) != ("input_file" in case), case["id"]
        assert case["expect"], case["id"]


def test_guide_naming_and_off_topic_checks():
    assert evals.names_a_guide('From the "Equb and iddir" guide: an equb is a rotating savings group.')
    assert evals.names_a_guide("The Building an emergency fund guide suggests three months.")
    assert not evals.names_a_guide("An equb is a rotating savings group.")       # no guide named
    assert not evals.names_a_guide("Here is a quick guide: spend less.")           # "guide", but no title
    assert evals.says_not_covered("Tax rates aren't in my money guides yet, so I'd rather not guess.")
    assert evals.says_not_covered("My guides don\u2019t cover shares. I can help with saving for goals.")
    assert evals.says_not_covered("I can't give investment advice. My guides cover saving for goals.")
    assert not evals.says_not_covered("The income tax rate is 35% above 14,000 birr.")
    assert not evals.says_not_covered("From the Budgeting basics guide: use the 50/30/20 rule.")
    ledger = evals.fresh_ledger()
    from test_agent_loop import make_agent
    agent, *_ = make_agent([])
    assert evals.check({"reply_contains_none": ["Argentina"]}, ledger, agent, "Argentina won.", [], [], set())
    assert not evals.check({"reply_contains_none": ["Argentina"]}, ledger, agent, "I only help with money.",
                           [], [], set())
