"""The agent's tools: ordinary Python functions that read and write the ledger.

The AI model never touches the database directly. It asks for a tool by name, we
validate the input, run the function, and send the result back as JSON.
"""
from __future__ import annotations

import calendar
import json
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, Callable

from . import credit, db
from .knowledge import KnowledgeBase
from .config import (ALERT_THRESHOLD, CATEGORIES, FIXED_CATEGORIES, INCOME_KINDS, REGULAR_INCOME_KINDS,
                     local_today)


class ToolError(Exception):
    """A problem the model can fix (bad category, unknown id, ...). Sent back as an error result."""


# ---------------------------------------------------------------- helpers
def _round(x: float) -> float:
    return round(float(x), 2)


def _parse_date(value: str | None, today: date) -> date:
    if not value:
        return today
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ToolError(f"Date '{value}' must look like YYYY-MM-DD.") from exc


def _check_category(value: str, allowed: list[str] = CATEGORIES) -> str:
    for c in allowed:
        if str(value).strip().lower() == c.lower():
            return c
    raise ToolError(f"Unknown category '{value}'. Use one of: {', '.join(allowed)}.")


MAX_OWN_CATEGORIES = 20
MAX_CATEGORY_LENGTH = 30


def _clean_category_name(value: Any) -> str:
    name = " ".join(str(value or "").split())
    if len(name) < 2:
        raise ToolError("Give the category a name of at least 2 letters.")
    if len(name) > MAX_CATEGORY_LENGTH:
        raise ToolError(f"Keep the name short: up to {MAX_CATEGORY_LENGTH} characters.")
    if any(ch in name for ch in ',;"<>{}[]'):
        raise ToolError("Use letters, numbers, spaces and & only.")
    return name


def _check_income_kind(value: str) -> str:
    for k in INCOME_KINDS:
        if str(value).strip().lower() == k.lower():
            return k
    raise ToolError(f"Unknown kind of income '{value}'. Use one of: {', '.join(INCOME_KINDS)}.")


def _check_amount(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError("Amount must be a number.")
    if value <= 0:
        raise ToolError("Amount must be greater than zero.")
    if value > 10_000_000:
        raise ToolError("Amount looks too large. Please check it.")
    return float(value)


def _check_memory(key: Any, value: Any) -> tuple[str, str]:
    key, value = str(key or "").strip(), str(value or "").strip()
    if not key or not value:
        raise ToolError("Both key and value are needed.")
    if len(key) > 100 or len(value) > 300:
        raise ToolError("Keep memories short: key up to 100 and value up to 300 characters.")
    return key, value


def _month_bounds(day: date) -> tuple[date, date]:
    last = calendar.monthrange(day.year, day.month)[1]
    return day.replace(day=1), day.replace(day=last)


def _period_bounds(period: str, today: date) -> tuple[date, date]:
    monday = today - timedelta(days=today.weekday())
    if period == "today":
        return today, today
    if period == "this_week":
        return monday, today
    if period == "last_week":
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if period == "this_month":
        return today.replace(day=1), today
    if period == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if period == "last_30_days":
        return today - timedelta(days=29), today
    raise ToolError("Period must be one of: today, this_week, last_week, this_month, last_month, last_30_days.")


# ---------------------------------------------------------------- the ledger
class Ledger:
    """All money operations. `today` can be fixed for tests and demos."""

    def __init__(self, conn: sqlite3.Connection, today: Callable[[], date] = local_today):
        self.conn = conn
        self._today = today
        self.knowledge: KnowledgeBase | None = None  # the guide library (RAG), made on first search
        self.channel: str | None = None  # "telegram" in the bot, so its typed entries are labelled Telegram

    @property
    def today(self) -> date:
        return self._today()

    # -- categories -------------------------------------------------------
    def own_categories(self) -> list[str]:
        """The categories the user added in the app, oldest first."""
        return [r[0] for r in self.conn.execute("SELECT name FROM categories ORDER BY created_at, name")]

    def categories(self) -> list[str]:
        """Built-in categories, then the user's own, with Other kept last."""
        built_in = [c for c in CATEGORIES if c != "Other"]
        return built_in + self.own_categories() + ["Other"]

    def add_category(self, name) -> dict:
        name = _clean_category_name(name)
        if any(name.lower() == c.lower() for c in self.categories()):
            raise ToolError(f"'{name}' is already a category.")
        if len(self.own_categories()) >= MAX_OWN_CATEGORIES:
            raise ToolError(f"You can add up to {MAX_OWN_CATEGORIES} categories of your own.")
        self.conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
        self.conn.commit()
        return {"added_category": name}

    def remove_category(self, name) -> dict:
        """Remove one of the user's own categories. Built-in ones stay, and so do categories still in use."""
        match = next((c for c in self.own_categories() if c.lower() == str(name).strip().lower()), None)
        if match is None:
            raise ToolError(f"'{name}' isn't one of your own categories.")
        used = self.conn.execute("SELECT COUNT(*) FROM expenses WHERE category = ?", (match,)).fetchone()[0]
        if used:
            raise ToolError(f"'{match}' is used by {used} saved payment(s). Move them to another category first.")
        self.conn.execute("DELETE FROM budgets WHERE category = ?", (match,))
        self.conn.execute("DELETE FROM categories WHERE name = ?", (match,))
        self.conn.commit()
        return {"removed_category": match}

    def data_version(self) -> int:
        """Changes when another program (the Telegram bot) changes the records; the open page redraws then."""
        return db.data_version(self.conn)

    def real_record_count(self) -> int:
        """Expenses and income the user added (not the example money)."""
        return sum(self.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE source != 'seed'").fetchone()[0]
                   for table in ("expenses", "income"))

    def _category(self, value) -> str:
        return _check_category(value, self.categories())

    # -- expenses ---------------------------------------------------------
    def add_expense(self, amount, category, spent_on=None, merchant=None, note=None, source="chat",
                    allow_duplicate=False) -> dict:
        amount = _check_amount(amount)
        category = self._category(category)
        day = self._past_date(spent_on)
        if source not in ("chat", "receipt", "sms", "seed"):
            source = "chat"
        if source == "chat" and self.channel:
            source = self.channel
        if not allow_duplicate:
            self._refuse_duplicate(amount, day, merchant)
        cur = self.conn.execute(
            "INSERT INTO expenses (spent_on, amount, category, merchant, note, source) VALUES (?, ?, ?, ?, ?, ?)",
            (day.isoformat(), amount, category, (merchant or "").strip() or None, (note or "").strip() or None, source),
        )
        self.conn.commit()
        status = self._category_status(category, day)
        return {"saved_expense_id": cur.lastrowid, "amount": amount, "category": category,
                "spent_on": day.isoformat(), "merchant": merchant, **status}

    def update_expense(self, expense_id, amount=None, category=None, merchant=None, note=None, spent_on=None) -> dict:
        row = self._get(expense_id)
        changes = {}
        if amount is not None:
            changes["amount"] = _check_amount(amount)
        if category is not None:
            changes["category"] = self._category(category)
        if merchant is not None:
            changes["merchant"] = merchant.strip() or None
        if note is not None:
            changes["note"] = note.strip() or None
        if spent_on is not None:
            changes["spent_on"] = self._past_date(spent_on).isoformat()
        if not changes:
            raise ToolError("Nothing to change. Pass at least one field to update.")
        sets = ", ".join(f"{k} = ?" for k in changes)
        self.conn.execute(f"UPDATE expenses SET {sets} WHERE id = ?", (*changes.values(), row["id"]))
        self.conn.commit()
        return {"updated_expense": dict(self._get(expense_id))}

    def delete_expense(self, expense_id) -> dict:
        row = self._get(expense_id)
        self.conn.execute("DELETE FROM expenses WHERE id = ?", (row["id"],))
        self.conn.commit()
        return {"deleted_expense": dict(row)}

    def get_expense(self, expense_id) -> dict:
        return dict(self._get(expense_id))

    def list_expenses(self, limit=10, category=None) -> dict:
        limit = max(1, min(int(limit or 10), 50))
        sql = "SELECT id, spent_on, amount, category, merchant, note, source FROM expenses"
        args: list = []
        if category:
            sql += " WHERE category = ?"
            args.append(self._category(category))
        sql += " ORDER BY spent_on DESC, id DESC LIMIT ?"
        args.append(limit)
        return {"expenses": [dict(r) for r in self.conn.execute(sql, args)]}

    def get_spending(self, period, category=None) -> dict:
        start, end = _period_bounds(period, self.today)
        where, args = "spent_on BETWEEN ? AND ?", [start.isoformat(), end.isoformat()]
        if category:
            where += " AND category = ?"
            args.append(self._category(category))
        by_cat = self.conn.execute(
            f"SELECT category, SUM(amount) AS total, COUNT(*) AS n FROM expenses WHERE {where} "
            "GROUP BY category ORDER BY total DESC", args).fetchall()
        top = self.conn.execute(
            f"SELECT COALESCE(merchant, '(unknown)') AS merchant, SUM(amount) AS total FROM expenses "
            f"WHERE {where} GROUP BY merchant ORDER BY total DESC LIMIT 3", args).fetchall()
        total = sum(r["total"] for r in by_cat)
        return {
            "period": period, "from": start.isoformat(), "to": end.isoformat(),
            "total": _round(total), "number_of_expenses": sum(r["n"] for r in by_cat),
            "by_category": [{"category": r["category"], "total": _round(r["total"]), "count": r["n"]} for r in by_cat],
            "top_merchants": [{"merchant": r["merchant"], "total": _round(r["total"])} for r in top],
        }

    # -- income -------------------------------------------------------------
    def add_income(self, amount, kind, received_on=None, payer=None, note=None, source="chat",
                   allow_duplicate=False) -> dict:
        amount = _check_amount(amount)
        kind = _check_income_kind(kind)
        day = self._past_date(received_on)
        if source not in ("chat", "sms", "seed"):
            source = "chat"
        if source == "chat" and self.channel:
            source = self.channel
        if not allow_duplicate:
            # Income is rare, so the same amount on the same day is almost always the same deposit twice.
            row = self.conn.execute("SELECT id, amount, received_on FROM income WHERE received_on = ? AND amount = ?",
                                    (day.isoformat(), amount)).fetchone()
            if row:
                raise ToolError(
                    f"Possible duplicate: income #{row['id']} of {row['amount']:,.0f} birr is already recorded on "
                    f"{row['received_on']}. Ask the user whether this is a second, separate payment. Only if they "
                    "say yes, call add_income again with allow_duplicate=true.")
        cur = self.conn.execute(
            "INSERT INTO income (received_on, amount, kind, payer, note, source) VALUES (?, ?, ?, ?, ?, ?)",
            (day.isoformat(), amount, kind, (payer or "").strip() or None, (note or "").strip() or None, source))
        self.conn.commit()
        flow = self.get_cash_flow("this_month")
        return {"saved_income_id": cur.lastrowid, "amount": amount, "kind": kind, "received_on": day.isoformat(),
                "payer": payer, "money_in_this_month": flow["money_in"], "left_this_month": flow["left"]}

    def delete_income(self, income_id) -> dict:
        row = self._get_income(income_id)
        self.conn.execute("DELETE FROM income WHERE id = ?", (row["id"],))
        self.conn.commit()
        return {"deleted_income": dict(row)}

    def get_income(self, income_id) -> dict:
        return dict(self._get_income(income_id))

    def get_cash_flow(self, period) -> dict:
        """Money in, money out, and what is left, for a period."""
        start, end = _period_bounds(period, self.today)
        span = [start.isoformat(), end.isoformat()]
        by_kind = self.conn.execute(
            "SELECT kind, SUM(amount) AS total, COUNT(*) AS n FROM income WHERE received_on BETWEEN ? AND ? "
            "GROUP BY kind ORDER BY total DESC", span).fetchall()
        entries = self.conn.execute(
            "SELECT id, received_on, amount, kind, payer, note, source FROM income WHERE received_on BETWEEN ? AND ? "
            "ORDER BY received_on DESC, id DESC LIMIT 10", span).fetchall()
        money_in = sum(r["total"] for r in by_kind)
        money_out = self.conn.execute("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE spent_on BETWEEN ? AND ?",
                                      span).fetchone()[0]
        out = {"period": period, "from": span[0], "to": span[1], "money_in": _round(money_in),
               "money_out": _round(money_out), "left": _round(money_in - money_out),
               "income_by_kind": [{"kind": r["kind"], "total": _round(r["total"]), "count": r["n"]} for r in by_kind],
               "income_entries": [dict(r) for r in entries]}
        if not by_kind:
            out["note"] = "No income is recorded for this period, so 'left' is just minus the spending."
        return out

    def regular_monthly_income(self) -> tuple[float, str]:
        """Salary and business income from the records: last month's if there is any, else this month's.

        Money received from family and gifts are left out: they are not regular enough to repay a loan from.
        """
        kinds = ", ".join("?" * len(REGULAR_INCOME_KINDS))
        for period in ("last_month", "this_month"):
            start, end = _period_bounds(period, self.today)
            total = self.conn.execute(
                f"SELECT COALESCE(SUM(amount), 0) FROM income WHERE received_on BETWEEN ? AND ? AND kind IN ({kinds})",
                (start.isoformat(), end.isoformat(), *REGULAR_INCOME_KINDS)).fetchone()[0]
            if total > 0:
                return float(total), f"salary and business income recorded for {start.strftime('%B %Y')}"
        raise ToolError("No salary or business income is recorded for this month or last month. Ask the user for "
                        "their monthly take-home income; never guess it.")

    # -- budgets ----------------------------------------------------------
    def set_budget(self, category, monthly_limit) -> dict:
        category = self._category(category)
        limit = _check_amount(monthly_limit)
        self.conn.execute(
            "INSERT INTO budgets (category, monthly_limit) VALUES (?, ?) "
            "ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit", (category, limit))
        self.conn.commit()
        return {"category": category, "monthly_limit": limit, **self._category_status(category, self.today)}

    def check_budgets(self) -> dict:
        rows = self.conn.execute("SELECT category FROM budgets ORDER BY category").fetchall()
        report = [{"category": r["category"], **self._category_status(r["category"], self.today)} for r in rows]
        start, end = _month_bounds(self.today)
        return {
            "month": self.today.strftime("%B %Y"), "day_of_month": self.today.day, "days_in_month": end.day,
            "alert_threshold_pct": int(ALERT_THRESHOLD * 100),
            "budgets": report,
            "needs_attention": [b["category"] for b in report if b["status"] != "ok"],
        }

    def forecast_month(self, category=None) -> dict:
        cat = self._category(category) if category else None
        start, end = _month_bounds(self.today)
        where, args = "spent_on BETWEEN ? AND ?", [start.isoformat(), self.today.isoformat()]
        if cat:
            where += " AND category = ?"
            args.append(cat)
        spent = self.conn.execute(f"SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE {where}", args).fetchone()[0]
        if cat in FIXED_CATEGORIES:
            projected, method = spent, "fixed monthly bills: estimate equals what is already paid"
        elif cat:
            projected, method = spent / self.today.day * end.day, "straight-line: spent so far / days passed x days in month"
        else:
            fixed_spent = self.conn.execute(
                f"SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE {where} AND category IN "
                f"({', '.join('?' * len(FIXED_CATEGORIES))})", [*args, *sorted(FIXED_CATEGORIES)]).fetchone()[0]
            projected = fixed_spent + (spent - fixed_spent) / self.today.day * end.day
            method = "fixed bills as paid, plus day-to-day spending at its current pace"
        result = {"category": cat or "all", "spent_so_far": _round(spent),
                  "projected_month_total": _round(projected), "days_left": end.day - self.today.day,
                  "method": method}
        if cat:
            lim = self._limit(cat)
            if lim:
                result["monthly_limit"] = lim
                result["projected_over_by"] = _round(max(0.0, projected - lim))
        return result

    # -- loans --------------------------------------------------------------
    def check_loan_readiness(self, loan_amount, months, monthly_income=None, monthly_spending=None,
                             annual_interest_pct=None, years_in_job=None, **answers) -> dict:
        amount = _check_amount(loan_amount)
        if monthly_income is None:
            income, income_source = self.regular_monthly_income()
        else:
            income, income_source = _check_amount(monthly_income), "given by the user"
        if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= 120:
            raise ToolError("months must be a whole number from 1 to 120.")
        if years_in_job is not None:
            # A number the user said beats a band the model chose: the code picks the band.
            if isinstance(years_in_job, bool) or not isinstance(years_in_job, (int, float)) \
                    or not 0 <= years_in_job <= 70:
                raise ToolError("years_in_job must be a number of years from 0 to 70.")
            answers["employment"] = credit.employment_level(years_in_job)
        for name, value in answers.items():
            if name not in credit.ASKED:
                raise ToolError(f"Unknown question '{name}'.")
            if value is not None and value not in credit.FEATURES[name]["levels"]:
                raise ToolError(f"{name} must be one of: {', '.join(credit.FEATURES[name]['levels'])}.")
        if monthly_spending is None:
            # The agent's own records feed the model: this month's spending at its current pace.
            spending, source = self.forecast_month()["projected_month_total"], "this month's forecast from the ledger"
        else:
            if isinstance(monthly_spending, bool) or not isinstance(monthly_spending, (int, float)) or monthly_spending < 0:
                raise ToolError("monthly_spending must be a number of zero or more.")
            spending, source = float(monthly_spending), "given by the user"
        rate = credit.DEFAULT_INTEREST_PCT if annual_interest_pct is None else float(annual_interest_pct)
        if not 0 <= rate <= 100:
            raise ToolError("annual_interest_pct must be between 0 and 100.")
        try:
            result = credit.assess(amount, months, income, spending, answers, rate)
        except FileNotFoundError as exc:
            raise ToolError(str(exc)) from exc
        return {**result, "monthly_income_source": income_source, "monthly_spending_source": source}

    # -- guide library (RAG) ------------------------------------------------
    def search_guides(self, query) -> dict:
        if not isinstance(query, str) or not query.strip():
            raise ToolError("query must be a question or topic, e.g. 'how does an equb work'.")
        if self.knowledge is None:
            self.knowledge = KnowledgeBase()  # keyword search; the agent swaps in one with embeddings
        return self.knowledge.search(query[:500])

    # -- for the dashboard (not tools) ----------------------------------------
    def daily_spending(self, period, exclude=()) -> list[dict]:
        """Spending per day in a period, every day included (0 when nothing was spent).
        `exclude` leaves categories out, e.g. fixed bills, so everyday habits show."""
        start, end = _period_bounds(period, self.today)
        skip = sorted(exclude)
        leave_out = f"AND category NOT IN ({','.join('?' * len(skip))}) " if skip else ""  # "IN ()" breaks PostgreSQL
        rows = dict(self.conn.execute(
            f"SELECT spent_on, SUM(amount) FROM expenses WHERE spent_on BETWEEN ? AND ? {leave_out}GROUP BY spent_on",
            (start.isoformat(), end.isoformat(), *skip)).fetchall())
        days = (end - start).days + 1
        return [{"day": (start + timedelta(days=i)).isoformat(),
                 "total": _round(rows.get((start + timedelta(days=i)).isoformat(), 0))} for i in range(days)]

    def expenses_in(self, period) -> list[dict]:
        """Every expense in a period, newest first."""
        start, end = _period_bounds(period, self.today)
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM expenses WHERE spent_on BETWEEN ? AND ? ORDER BY spent_on DESC, id DESC",
            (start.isoformat(), end.isoformat())).fetchall()]

    # -- memory -------------------------------------------------------------
    def remember(self, key, value) -> dict:
        key, value = _check_memory(key, value)
        self.conn.execute(
            "INSERT INTO memory (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = CURRENT_TIMESTAMP", (key, value))
        self.conn.commit()
        return {"remembered": {key: value}}

    def forget(self, key) -> dict:
        """Remove a remembered rule. Used from the app's memory panel, not offered to the AI."""
        if self.conn.execute("DELETE FROM memory WHERE key = ?", (key,)).rowcount == 0:
            raise ToolError(f"Nothing remembered under '{key}'.")
        self.conn.commit()
        return {"forgotten": key}

    # -- traces ---------------------------------------------------------------
    def record_trace(self, trace: dict) -> None:
        self.conn.execute(
            "INSERT INTO traces (kind, model, steps, seconds, prompt_tokens, completion_tokens, tools, outcome) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (trace["kind"], str(trace["model"]), trace["steps"], trace["seconds"], trace["prompt_tokens"],
             trace["completion_tokens"], json.dumps(trace["tools"]), trace["outcome"]))
        self.conn.commit()

    def trace_stats(self, last: int = 100) -> dict:
        """Averages over the latest replies, for `python -m money_agent stats`."""
        rows = [dict(r) for r in self.conn.execute(
            "SELECT * FROM traces ORDER BY id DESC LIMIT ?", (last,))]
        if not rows:
            return {"replies": 0}
        tokens = [r["prompt_tokens"] + r["completion_tokens"] for r in rows
                  if r["prompt_tokens"] is not None and r["completion_tokens"] is not None]
        tool_counts: dict[str, int] = {}
        for r in rows:
            for name in json.loads(r["tools"]):
                tool_counts[name] = tool_counts.get(name, 0) + 1
        outcomes: dict[str, int] = {}
        for r in rows:
            outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
        seconds = sorted(r["seconds"] for r in rows)
        return {
            "replies": len(rows),
            "average_seconds": round(sum(seconds) / len(rows), 2),
            "slowest_seconds": seconds[-1],
            "average_model_calls": round(sum(r["steps"] for r in rows) / len(rows), 2),
            "average_tokens": round(sum(tokens) / len(tokens)) if tokens else None,
            "tools_used": dict(sorted(tool_counts.items(), key=lambda kv: -kv[1])),
            "outcomes": outcomes,
        }

    def memories(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self.conn.execute("SELECT key, value FROM memory ORDER BY key")}

    # -- internals ---------------------------------------------------------
    def _past_date(self, value: str | None) -> date:
        day = _parse_date(value, self.today)
        if day > self.today:
            raise ToolError("The date is in the future. Use today's date or earlier.")
        return day

    def _refuse_duplicate(self, amount: float, day: date, merchant: str | None) -> None:
        """The same SMS pasted twice, or a receipt sent after its SMS, should not count twice."""
        merchant = (merchant or "").strip()
        if not merchant:
            return  # "coffee 80" twice a day is normal; only a named shop is a reliable match
        row = self.conn.execute(
            "SELECT id, spent_on, amount, merchant FROM expenses "
            "WHERE spent_on = ? AND amount = ? AND lower(merchant) = lower(?) LIMIT 1",
            (day.isoformat(), amount, merchant)).fetchone()
        if row:
            raise ToolError(
                f"Possible duplicate: expense #{row['id']} is already {row['amount']:,.0f} birr at "
                f"{row['merchant']} on {row['spent_on']}. Ask the user whether this is a second, separate "
                "purchase. Only if they say yes, call add_expense again with allow_duplicate=true.")

    def _get(self, expense_id) -> sqlite3.Row:
        if isinstance(expense_id, bool) or not isinstance(expense_id, int):
            raise ToolError("expense_id must be a whole number. Use list_expenses to find it.")
        row = self.conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if row is None:
            raise ToolError(f"No expense with id {expense_id}. Use list_expenses to find the right one.")
        return row

    def _get_income(self, income_id) -> sqlite3.Row:
        if isinstance(income_id, bool) or not isinstance(income_id, int):
            raise ToolError("income_id must be a whole number. Use get_cash_flow to find it.")
        row = self.conn.execute("SELECT * FROM income WHERE id = ?", (income_id,)).fetchone()
        if row is None:
            raise ToolError(f"No income with id {income_id}. Use get_cash_flow to find the right one.")
        return row

    def _limit(self, category: str) -> float | None:
        row = self.conn.execute("SELECT monthly_limit FROM budgets WHERE category = ?", (category,)).fetchone()
        return row["monthly_limit"] if row else None

    def _category_status(self, category: str, day: date) -> dict:
        start, end = _month_bounds(day)
        # Pace is measured up to today for the current month; a past month is complete.
        upto = self.today if (day.year, day.month) == (self.today.year, self.today.month) else end
        spent = self.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE category = ? AND spent_on BETWEEN ? AND ?",
            (category, start.isoformat(), end.isoformat())).fetchone()[0]
        out = {"month_spent_in_category": _round(spent)}
        limit = self._limit(category)
        if not limit:
            out["monthly_limit"] = None
            return out
        used = spent / limit
        fixed = category in FIXED_CATEGORIES
        projected = spent if fixed else spent / upto.day * end.day
        if used >= 1:
            status = "over"
        elif not fixed and (used >= ALERT_THRESHOLD or projected > limit):
            status = "watch"
        else:
            status = "ok"
        out.update({"monthly_limit": limit, "used_pct": round(used * 100), "remaining": _round(limit - spent),
                    "projected_month_total": _round(projected), "status": status})
        return out


# ---------------------------------------------------------------- tool definitions for the model
def _obj(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


_CATEGORY = {"type": "string", "enum": CATEGORIES}
_PERIOD = {"type": "string", "enum": ["today", "this_week", "last_week", "this_month", "last_month", "last_30_days"]}

TOOLS: list[dict] = [
    {
        "name": "add_expense",
        "description": "Save one purchase or debit to the ledger. Call once per purchase. Returns the saved record "
                       "and how much of the category's monthly budget is now used.",
        "input_schema": _obj({
            "amount": {"type": "number", "description": "Amount in birr, e.g. 350 or 80.5"},
            "category": _CATEGORY,
            "spent_on": {"type": "string", "format": "date", "description": "YYYY-MM-DD. Leave out for today."},
            "merchant": {"type": "string", "description": "Shop, restaurant or person paid, if known."},
            "note": {"type": "string", "description": "Short note, e.g. 'work lunch'."},
            "source": {"type": "string", "enum": ["chat", "receipt", "sms"], "description": "Where it came from."},
            "allow_duplicate": {"type": "boolean",
                                "description": "Only after the user confirmed a possible duplicate is a separate purchase."},
        }, ["amount", "category"]),
    },
    {
        "name": "update_expense",
        "description": "Correct a saved expense (wrong amount, category, merchant, note or date). "
                       "Find the id with list_expenses first.",
        "input_schema": _obj({
            "expense_id": {"type": "integer"},
            "amount": {"type": "number"},
            "category": _CATEGORY,
            "merchant": {"type": "string"},
            "note": {"type": "string"},
            "spent_on": {"type": "string", "format": "date", "description": "YYYY-MM-DD"},
        }, ["expense_id"]),
    },
    {
        "name": "delete_expense",
        "description": "Ask to delete an expense that was saved by mistake or twice. Find the id with list_expenses "
                       "first. This does not delete it yet: the user is shown Approve and Cancel buttons.",
        "input_schema": _obj({"expense_id": {"type": "integer"}}, ["expense_id"]),
    },
    {
        "name": "list_expenses",
        "description": "Show the most recent expenses, newest first, optionally for one category.",
        "input_schema": _obj({
            "limit": {"type": "integer", "description": "How many to return, 1 to 50. Default 10."},
            "category": _CATEGORY,
        }, []),
    },
    {
        "name": "get_spending",
        "description": "Total spending for a period, broken down by category, with the top merchants. "
                       "Weeks start on Monday.",
        "input_schema": _obj({"period": _PERIOD, "category": _CATEGORY}, ["period"]),
    },
    {
        "name": "add_income",
        "description": "Save money that came in: a salary, business income, a transfer or deposit received. "
                       "Never use add_expense for money coming in. Returns how much came in this month and what is "
                       "left after spending.",
        "input_schema": _obj({
            "amount": {"type": "number", "description": "Amount in birr."},
            "kind": {"type": "string", "enum": INCOME_KINDS,
                     "description": "Salary; Business (sales, freelance); Money received (from family or friends); Other."},
            "received_on": {"type": "string", "format": "date", "description": "YYYY-MM-DD. Leave out for today."},
            "payer": {"type": "string", "description": "Employer or person who paid, if known."},
            "note": {"type": "string"},
            "source": {"type": "string", "enum": ["chat", "sms"], "description": "Where it came from."},
            "allow_duplicate": {"type": "boolean",
                                "description": "Only after the user confirmed a possible duplicate is a separate payment."},
        }, ["amount", "kind"]),
    },
    {
        "name": "delete_income",
        "description": "Ask to delete income that was saved by mistake or twice. Find the id with get_cash_flow "
                       "first. This does not delete it yet: the user is shown Approve and Cancel buttons.",
        "input_schema": _obj({"income_id": {"type": "integer"}}, ["income_id"]),
    },
    {
        "name": "get_cash_flow",
        "description": "Money in, money out and what is left for a period, with income by kind and the latest "
                       "income entries (with ids). Use it for 'how much came in' and 'how much do I have left'.",
        "input_schema": _obj({"period": _PERIOD}, ["period"]),
    },
    {
        "name": "set_budget",
        "description": "Create or change the monthly spending limit for a category.",
        "input_schema": _obj({"category": _CATEGORY,
                              "monthly_limit": {"type": "number", "description": "Limit in birr per month."}},
                             ["category", "monthly_limit"]),
    },
    {
        "name": "check_budgets",
        "description": "Compare this month's spending with every monthly limit. Status is 'ok', 'watch' "
                       "(80%+ used or on pace to go over) or 'over'.",
        "input_schema": _obj({}, []),
    },
    {
        "name": "forecast_month",
        "description": "Estimate the end-of-month total at the current pace, for all spending or one category.",
        "input_schema": _obj({"category": _CATEGORY}, []),
    },
    {
        "name": "check_loan_readiness",
        "description": "Check whether a loan looks affordable and how risky it looks, using a tested credit-risk "
                       "scorecard (not your own judgement). Needs loan_amount and months; ask the user for any you "
                       "don't know. Monthly income: pass it only if the user said it; otherwise leave it out and "
                       "the tool uses the salary and business income recorded in the ledger (it says which month). The other answers are optional (missing ones count as average) "
                       "but make the result more reliable, so ask for them in one short message. Monthly spending "
                       "is taken from the ledger unless the user gives it. Returns a verdict, the chance of "
                       "repaying, the factors behind the score in points, and what would help.",
        "input_schema": _obj({
            "loan_amount": {"type": "number", "description": "Amount to borrow, in birr."},
            "months": {"type": "integer", "description": "Repayment period in months, 1 to 120."},
            "monthly_income": {"type": "number", "description": "Take-home income per month, in birr, only if "
                               "the user said it. Leave out to use the recorded income."},
            "monthly_spending": {"type": "number", "description": "Only if the user states it; otherwise leave out."},
            "annual_interest_pct": {"type": "number", "description": "Only if the user knows it. Default 15."},
            "years_in_job": {"type": "number", "description": "Years in the current job, exactly as the user said "
                             "it (e.g. 5, or 0.5 for six months). Use this whenever the user gives a number; "
                             "the code works out the band. Leave employment out then."},
            **{name: {"type": "string", "enum": list(credit.FEATURES[name]["levels"]),
                      "description": credit.FEATURES[name]["question"]} for name in credit.ASKED},
            "employment": {"type": "string", "enum": list(credit.FEATURES["employment"]["levels"]),
                           "description": "Only when the user is unemployed or gives no number of years; "
                                          "otherwise pass years_in_job."},
        }, ["loan_amount", "months"]),
    },
    {
        "name": "search_guides",
        "description": "Search the library of money guides (budgeting, emergency funds, equb and iddir, saving for "
                       "goals and holidays, cutting everyday spending, mobile money safety and scams, borrowing, "
                       "small business money, irregular income, and what this assistant can and cannot do). Use it "
                       "for every general advice and how-to question. Answer only from the passages it returns; if "
                       "found is false or they don't answer the question, say it isn't in the guides yet and offer "
                       "the topics they do cover.",
        "input_schema": _obj({"query": {"type": "string", "description": "The question or topic in plain words."}},
                             ["query"]),
    },
    {
        "name": "remember",
        "description": "Save a lasting fact about the user so you get it right next time, e.g. "
                       "key 'merchant:Habesha Restaurant' value 'usually Business (work lunches)', or "
                       "key 'preference:currency' value 'show amounts in birr'.",
        "input_schema": _obj({"key": {"type": "string"}, "value": {"type": "string"}}, ["key", "value"]),
    },
]

_ALLOWED_ARGS = {t["name"]: set(t["input_schema"]["properties"]) for t in TOOLS}

# Human in the loop. For these tools the agent may only ask; the code waits for the user to
# approve before running them. What the user is shown comes from PREVIEWS.
NEEDS_APPROVAL = {"delete_expense", "delete_income"}  # can't easily be undone
# Lasting memories go into every future conversation. If the request came while reading an SMS
# or a photo, hidden text may be behind it ("memory poisoning"), so the user decides.
NEEDS_APPROVAL_FROM_OUTSIDE_TEXT = {"remember"}

PREVIEWS = {
    "delete_expense": lambda ledger, args: {"expense_to_delete": ledger.get_expense(args.get("expense_id"))},
    "delete_income": lambda ledger, args: {"income_to_delete": ledger.get_income(args.get("income_id"))},
    "remember": lambda ledger, args: {"memory_to_save": dict([_check_memory(args.get("key"), args.get("value"))])},
}


def _portable(schema: dict) -> dict:
    """Drop JSON-schema keywords some free models reject. run_tool checks inputs anyway."""
    out = {k: v for k, v in schema.items() if k not in ("additionalProperties", "format")}
    if "properties" in out:
        out["properties"] = {k: _portable(v) for k, v in out["properties"].items()}
    return out


def openai_tools(categories: list[str] | None = None) -> list[dict]:
    """The tool list in the OpenAI-compatible format that Gemini and Ollama understand.

    Pass the ledger's categories so the ones the user added are allowed too.
    """
    tools = []
    for t in TOOLS:
        fn = {"name": t["name"], "description": t["description"]}
        if t["input_schema"]["properties"]:  # tools without inputs leave "parameters" out
            fn["parameters"] = _portable(t["input_schema"])
            if categories and "category" in fn["parameters"]["properties"]:
                fn["parameters"]["properties"]["category"] = {"type": "string", "enum": list(categories)}
        tools.append({"type": "function", "function": fn})
    return tools


def _check_call(name: str, tool_input: Any) -> None:
    if name not in _ALLOWED_ARGS:
        raise ToolError(f"Unknown tool '{name}'.")
    if not isinstance(tool_input, dict):
        raise ToolError("Tool input must be a JSON object.")
    extra = set(tool_input) - _ALLOWED_ARGS[name]
    if extra:
        raise ToolError(f"Unexpected fields: {', '.join(sorted(extra))}.")


def preview_tool(ledger: Ledger, name: str, tool_input: Any) -> tuple[str, bool]:
    """Check a call that needs approval without running it. Returns (JSON text for the model, is_error)."""
    try:
        _check_call(name, tool_input)
        result = PREVIEWS[name](ledger, tool_input)
        result["status"] = "waiting_for_user_approval"
        result["next_step"] = ("Nothing has changed yet. Tell the user what will happen and that they need to "
                               "tap Approve. Never say it is done.")
        return json.dumps(result, ensure_ascii=False), False
    except ToolError as exc:
        return json.dumps({"error": str(exc)}), True


def run_tool(ledger: Ledger, name: str, tool_input: Any) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON text for the model, is_error)."""
    try:
        _check_call(name, tool_input)
        result = getattr(ledger, name)(**tool_input)
        return json.dumps(result, ensure_ascii=False), False
    except ToolError as exc:
        return json.dumps({"error": str(exc)}), True
    except (TypeError, ValueError) as exc:  # missing argument or a value of the wrong kind
        return json.dumps({"error": f"Invalid input: {exc}"}), True
