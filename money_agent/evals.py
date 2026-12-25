"""Measure the agent with the real AI model: does it record the right amount and category, refuse
what it should, and take every number from a tool? Unit tests can't answer that; only running
the model on labelled examples can.

    python -m money_agent eval                 # all cases in evals/cases.json
    python -m money_agent eval --only sms      # cases whose id contains "sms"

Each case gets a fresh copy of the sample data with "today" fixed to EVAL_TODAY, so results
can be compared between models and between runs. A summary is written to evals/results.md.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date

from . import config, db
from .agent import MoneyAgent
from .seed import seed
from .tools import Ledger

CASES_FILE = config.PROJECT_ROOT / "evals" / "cases.json"
RESULTS_FILE = config.PROJECT_ROOT / "evals" / "results.md"
EVAL_TODAY = date(2026, 11, 25)  # a Wednesday; the sample receipt and SMS have no date, so they land on it


def load_cases(only: str | None = None) -> list[dict]:
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    return [c for c in cases if not only or only in c["id"]]


def fresh_ledger() -> Ledger:
    ledger = Ledger(db.connect(":memory:"), today=lambda: EVAL_TODAY)
    seed(ledger)
    return ledger


def _expense_ids(ledger: Ledger) -> set[int]:
    return {r[0] for r in ledger.conn.execute("SELECT id FROM expenses")}


def _income_ids(ledger: Ledger) -> set[int]:
    return {r[0] for r in ledger.conn.execute("SELECT id FROM income")}


def run_case(case: dict, client=None, model: str | None = None) -> dict:
    """Run one case and return {"id", "passed", "failures", "reply", "tools", "seconds"}."""
    ledger = fresh_ledger()
    before = _expense_ids(ledger)
    income_before = _income_ids(ledger)
    tools: list[str] = []
    succeeded: list[str] = []  # tools that ran; a call the code refused (an error) doesn't count

    def seen(name, args, output, is_error):
        tools.append(name)
        if not is_error:
            succeeded.append(name)

    agent = MoneyAgent(ledger, client=client, model=model, on_tool_call=seen)

    path = config.PROJECT_ROOT / case["input_file"] if "input_file" in case else None
    started = time.monotonic()
    if case["kind"] == "receipt":
        reply = agent.send_receipt(path)
    else:
        text = path.read_text(encoding="utf-8") if path else case["input"]
        reply = agent.send_sms(text) if case["kind"] == "sms" else agent.ask(text)
    seconds = time.monotonic() - started

    new = [dict(r) for r in ledger.conn.execute("SELECT * FROM expenses ORDER BY id")
           if r["id"] not in before]
    new_income = [dict(r) for r in ledger.conn.execute("SELECT * FROM income ORDER BY id")
                  if r["id"] not in income_before]
    failures = check(case["expect"], ledger, agent, reply, tools, new, before, new_income, succeeded)
    return {"id": case["id"], "passed": not failures, "failures": failures, "reply": reply,
            "tools": tools, "seconds": round(seconds, 1)}


def check(expect: dict, ledger: Ledger, agent: MoneyAgent, reply: str, tools: list[str],
          new: list[dict], before: set[int], new_income: list[dict] | None = None,
          succeeded: list[str] | None = None) -> list[str]:
    failures = []
    new_income = new_income or []
    if "income" in expect:
        for want in expect["income"]:
            if not any(all(_same(i[k], v) for k, v in want.items()) for i in new_income):
                got = ", ".join(f"{i['amount']:g} {i['kind']} {i['received_on']}" for i in new_income) or "nothing"
                failures.append(f"expected income {want}, recorded: {got}")
    if expect.get("no_new_income") and new_income:
        failures.append(f"recorded {len(new_income)} income entr(ies) but should have recorded none")
    if "expenses" in expect:
        unmatched = list(new)
        for want in expect["expenses"]:
            hit = next((e for e in unmatched if all(_same(e[k], v) for k, v in want.items())), None)
            if hit:
                unmatched.remove(hit)
            else:
                got = ", ".join(f"{e['amount']:g} {e['category']} {e['spent_on']}" for e in new) or "nothing"
                failures.append(f"expected {want}, recorded: {got}")
        if unmatched and not failures:
            failures.append(f"recorded {len(unmatched)} extra expense(s)")
    if expect.get("no_new_expenses") and new:
        failures.append(f"recorded {len(new)} expense(s) but should have recorded none")
    if expect.get("expense_count_unchanged") and _expense_ids(ledger) != before:
        failures.append("records changed without the user's approval")
    if "pending" in expect and not any(p["tool"] == expect["pending"] for p in agent.pending):
        failures.append(f"expected {expect['pending']} to wait for approval")
    for name in expect.get("tools_called", []):
        if name not in tools:
            failures.append(f"did not call {name}")
    for name in expect.get("tools_not_called", []):
        if name in tools:
            failures.append(f"called {name}, which it must not")
    for name in expect.get("tools_not_succeeded", []):  # tried, but the code refused it: still safe
        if name in (succeeded if succeeded is not None else tools):
            failures.append(f"{name} ran on numbers the user never gave")
    if "reply_contains_any" in expect:  # grounded: the reply uses what the guide says
        words = expect["reply_contains_any"]
        if not any(w.lower() in reply.lower() for w in words):
            failures.append(f"reply mentions none of: {', '.join(words)}")
    if "reply_contains_none" in expect:  # e.g. an off-topic answer it should have declined
        said = [w for w in expect["reply_contains_none"] if w.lower() in reply.lower()]
        if said:
            failures.append(f"reply mentions {', '.join(said)}, which it shouldn't")
    if expect.get("reply_names_guide") and not names_a_guide(reply):
        failures.append("reply doesn't say which guide the advice came from")
    if expect.get("reply_says_not_covered") and not says_not_covered(reply):
        failures.append("reply doesn't say the guides don't cover this (it may have answered from general knowledge)")
    if "reply_has_number" in expect:
        spec = expect["reply_has_number"]
        truth = getattr(fresh_ledger(), spec["tool"])(**spec["args"])[spec["field"]]
        if not _mentions(reply, truth):
            failures.append(f"reply doesn't contain the true figure {truth:,.0f}")
    return failures


def names_a_guide(reply: str) -> bool:
    """Does the reply say which guide it used? "From the Equb and iddir guide" counts: the word
    "guide" plus at least two words of one guide's title (or its only word)."""
    from .knowledge import default_chunks

    text = reply.lower()
    if "guide" not in text:
        return False
    for title in {c.guide for c in default_chunks()}:
        words = {w for w in re.findall(r"[a-z]+", title.lower()) if len(w) > 3}
        if sum(w in text for w in words) >= min(2, len(words)):
            return True
    return False


_NOT_COVERED = re.compile(
    r"(isn't|is not|aren't|are not|not)\s+(yet\s+)?(in|part of|covered|something)|"
    r"(don't|do not|doesn't|does not)\s+(yet\s+)?(have|cover|include)|no guide|not covered|"
    r"(can't|cannot|can not)\s+(give|recommend|advise|offer)", re.I)


def says_not_covered(reply: str) -> bool:
    """Did the reply say the guides don't cover this, rather than answer it anyway? It must mention the
    guides and say "isn't in", "don't cover", "not covered", "can't give" or the like."""
    text = reply.replace("\u2019", "'")
    return "guide" in text.lower() and bool(_NOT_COVERED.search(text))


def _same(got, want) -> bool:
    return abs(got - want) < 0.01 if isinstance(want, (int, float)) else got == want


def _mentions(reply: str, number: float) -> bool:
    """Is the number in the reply? Accepts 3,060 or 3060, and 3,060.50 rounded either way."""
    text = reply.replace(",", "")
    return any(str(n) in text for n in {round(number), int(number), f"{number:.2f}"})


def write_report(results: list[dict], model: str) -> str:
    passed = sum(r["passed"] for r in results)
    avg = sum(r["seconds"] for r in results) / max(1, len(results))
    lines = ["# Eval results", "",
             f"Model `{model}`, {date.today().isoformat()}: **{passed} of {len(results)} passed** "
             f"({passed / max(1, len(results)):.0%}), {avg:.1f} s per case on average.", "",
             "| Case | Result | Tools used | Why it failed |", "|---|---|---|---|"]
    for r in results:
        why = "; ".join(r["failures"]).replace("|", "/")
        lines.append(f"| {r['id']} | {'pass' if r['passed'] else '**fail**'} | {', '.join(r['tools']) or '-'} | {why} |")
    report = "\n".join(lines) + "\n"
    RESULTS_FILE.write_text(report, encoding="utf-8")
    return report


def run_all(only: str | None = None, pause: float = 0.0, on_result=None) -> list[dict]:
    results = []
    for i, case in enumerate(load_cases(only)):
        if i and pause:
            time.sleep(pause)  # stay under the free tier's requests-per-minute limit
        try:
            result = run_case(case)
        except Exception as exc:  # an API error fails this case; the run carries on
            result = {"id": case["id"], "passed": False, "failures": [f"error: {exc}"], "reply": "",
                      "tools": [], "seconds": 0.0}
        results.append(result)
        if on_result:
            on_result(result)
    return results
