"""Command line for the AI Financial Assistant.

    python -m money_agent seed --reset      # load six weeks of sample data
    python -m money_agent report            # budgets and spending, no AI needed
    python -m money_agent chat              # talk to the assistant
    python -m money_agent daily-check       # the proactive check (schedule this daily)
    python -m money_agent weekly-summary    # the Sunday summary (schedule this weekly)
    python -m money_agent telegram          # chat on Telegram; it also sends the checks itself
    python -m money_agent eval              # score the agent on labelled examples (uses the AI)
    python -m money_agent stats             # time, tokens and tools of recent replies (no AI)
    python -m money_agent copy-to-online    # copy data/money.db into the online database (DATABASE_URL), once
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import openai

from . import config, db
from .agent import MoneyAgent, make_client
from .errors import friendly_error, missing_key_message
from .config import DB_PATH
from .seed import seed
from .tools import Ledger

HELP = """Type a message, or use a command:
  /photo PATH [note]   send a receipt photo, e.g. /photo sample_data/receipt.png
  /sms TEXT            forward a bank SMS (account numbers are masked first)
  /check               run the daily budget check
  /weekly              get the weekly summary
  /report              show budgets and spending (no AI)
  /help                show this help
  /quit                leave"""

_TTY = sys.stdout.isatty()


def _dim(s: str) -> str:
    return f"\033[2m{s}\033[0m" if _TTY else s


def _bold(s: str) -> str:
    return f"\033[1m{s}\033[0m" if _TTY else s


def print_tool_call(name: str, tool_input: dict, output: str, is_error: bool) -> None:
    """Show each action the agent takes, so the audience can watch the loop."""
    args = ", ".join(f"{k}={v!r}" for k, v in tool_input.items())
    mark = "x" if is_error else "->"
    print(_dim(f"   {mark} {name}({args})"))
    if is_error:
        print(_dim(f"     {json.loads(output).get('error')}"))


def report(ledger: Ledger) -> str:
    data = ledger.check_budgets()
    lines = [f"{data['month']}: day {data['day_of_month']} of {data['days_in_month']}", ""]
    lines.append(f"{'Category':<20}{'Spent':>10}{'Limit':>10}{'Used':>7}  {'Pace':>10}  Status")
    for b in data["budgets"]:
        lines.append(f"{b['category']:<20}{b['month_spent_in_category']:>10,.0f}{b['monthly_limit']:>10,.0f}"
                     f"{b['used_pct']:>6}%  {b['projected_month_total']:>10,.0f}  {b['status']}")
    month = ledger.get_spending("this_month")
    flow = ledger.get_cash_flow("this_month")
    lines += ["", f"Total this month: {month['total']:,.0f} birr across {month['number_of_expenses']} expenses",
              f"Money in: {flow['money_in']:,.0f} birr · left after spending: {flow['left']:,.0f} birr"]
    return "\n".join(lines)


def _call(fn, *args) -> str:
    """Run one agent call and turn API errors into plain advice."""
    print(_dim("   (thinking... press Ctrl+C to cancel)"))
    try:
        return fn(*args)
    except KeyboardInterrupt:
        return "Cancelled. You can type a new message."
    except openai.OpenAIError as exc:
        message = friendly_error(exc)
        if message is None:
            raise
        if isinstance(exc, openai.APITimeoutError):
            message += " Run `python -m money_agent ping` to test the connection."
        return message


def chat(agent: MoneyAgent, ledger: Ledger) -> None:
    print(_bold("Money Assistant") + "  (type /help for commands)")
    while True:
        try:
            line = input("\nyou > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        cmd, _, rest = line.partition(" ")
        if cmd in ("/quit", "/exit"):
            return
        if cmd == "/help":
            print(HELP)
            continue
        if cmd == "/report":
            print(report(ledger))
            continue
        if cmd == "/photo":
            path, _, note = rest.strip().partition(" ")
            if not path:
                print("Usage: /photo PATH [note]")
                continue
            reply = _call(agent.send_receipt, path, note)
        elif cmd == "/sms":
            if not rest.strip():
                print("Usage: /sms TEXT")
                continue
            reply = _call(agent.send_sms, rest)
        elif cmd == "/check":
            reply = _call(agent.daily_check)
        elif cmd == "/weekly":
            reply = _call(agent.weekly_summary)
        else:
            reply = _call(agent.ask, line)
        print(_bold("assistant > ") + reply)
        if agent.last_trace:
            t = agent.last_trace
            tokens = (t["prompt_tokens"] or 0) + (t["completion_tokens"] or 0)
            print(_dim(f"   ({t['steps']} model calls, {t['seconds']:.1f} s" + (f", {tokens:,} tokens)" if tokens else ")")))
        if agent.pending:  # human in the loop: nothing is deleted until you say yes
            answer = input("   Approve? [y/N] ").strip().lower()
            print(_dim("   " + agent.resolve_pending(answer in ("y", "yes"))))


def ping() -> int:
    """Send one tiny request to check that the key, model and connection all work."""
    client = make_client()
    started = time.monotonic()

    def one_request() -> str:
        r = client.chat.completions.create(
            model=config.MODEL, messages=[{"role": "user", "content": "Reply with just the word OK."}])
        return f"OK: the AI answered \"{(r.choices[0].message.content or '').strip()}\""

    result = _call(one_request)
    print(f"{result}  ({time.monotonic() - started:.1f} seconds)")
    return 0 if result.startswith("OK:") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="money_agent", description="AI Financial Assistant")
    parser.add_argument("command", nargs="?", default="chat",
                        choices=["chat", "seed", "report", "daily-check", "weekly-summary", "ping", "telegram",
                                 "eval", "stats", "copy-to-online"])
    parser.add_argument("--force", action="store_true",
                        help="with copy-to-online: replace records that are already in the online database")
    parser.add_argument("--reset", action="store_true", help="with seed: clear the database first")
    parser.add_argument("--quiet", action="store_true", help="hide the tool calls the agent makes")
    parser.add_argument("--telegram", action="store_true",
                        help="with daily-check or weekly-summary: send the result to Telegram")
    parser.add_argument("--only", help="with eval: run only cases whose id contains this text")
    parser.add_argument("--pause", type=float, default=4.0,
                        help="with eval: seconds between cases, to stay under free-tier rate limits")
    args = parser.parse_args(argv)

    if args.command == "copy-to-online":
        return copy_to_online(args.force)
    ledger = Ledger(db.connect(config.database()))

    if args.command == "seed":
        n = seed(ledger, reset=args.reset)
        print(f"Added {n} sample records (spending and a monthly salary) and 6 budgets to "
              f"{'the online database' if config.DATABASE_URL else DB_PATH}")
        return 0
    if args.command == "report":
        print(report(ledger))
        return 0
    if args.command == "stats":
        print(json.dumps(ledger.trace_stats(), indent=2, ensure_ascii=False))
        return 0

    if config.PROVIDER not in config.PROVIDERS and not (config.BASE_URL and config.MODEL):
        print(f"Unknown provider '{config.PROVIDER}'. Use gemini or ollama, or set MONEY_AGENT_BASE_URL "
              "and MONEY_AGENT_MODEL for another OpenAI-compatible service.")
        return 2
    if not config.api_key():
        print(missing_key_message())
        return 2
    print(_dim(f"Using {config.MODEL} via {config.PROVIDER}"))
    if args.command == "ping":
        return ping()
    if args.command == "eval":
        return run_evals(args.only, args.pause)
    if (args.telegram or args.command == "telegram") and not config.TELEGRAM_BOT_TOKEN:
        print("No TELEGRAM_BOT_TOKEN. Create a bot with @BotFather in Telegram and put the token in .env.")
        return 2
    if args.telegram and not config.TELEGRAM_CHAT_ID:
        print("No TELEGRAM_CHAT_ID. Run `python -m money_agent telegram` and message your bot to get it.")
        return 2
    agent = MoneyAgent(ledger, on_tool_call=None if args.quiet else print_tool_call)

    if args.command == "telegram":
        from .telegram_bot import TelegramBot
        ledger.channel = "telegram"  # what you type to the bot is labelled Telegram in the app's history
        if not config.TELEGRAM_CHAT_ID:
            print("No TELEGRAM_CHAT_ID yet: send your bot any message and it will reply with your chat id.")
        TelegramBot(agent, config.TELEGRAM_CHAT_ID,
                    state_path=config.data_dir() / "telegram_state.json").run_forever()
    elif args.command in ("daily-check", "weekly-summary"):
        reply = _call(agent.daily_check if args.command == "daily-check" else agent.weekly_summary)
        print(reply)
        if args.telegram:
            from .telegram_bot import send
            send(reply)
    else:
        chat(agent, ledger)
    return 0


def copy_to_online(force: bool = False) -> int:
    """Copy the records in the local file (data/money.db) into the online database, once."""
    if not config.DATABASE_URL:
        print("No DATABASE_URL. Put your online database's address in .env as DATABASE_URL=postgresql://...")
        return 2
    if not DB_PATH.exists():
        print(f"No local database at {DB_PATH}, so there is nothing to copy.")
        return 2
    local = db.connect(DB_PATH)
    online = db.connect(config.DATABASE_URL)
    # Every table the copy empties counts, not only expenses and income: budgets, your own categories and
    # settings such as /off or /amharic would otherwise be replaced without a backup.
    already = sum(online.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in db.TABLES if t != "traces")
    if already and not force:
        print(f"The online database already has {already} records. Nothing was copied. To replace them with the "
              "local ones, run again with --force (a copy of the online records is saved in data/backups first).")
        return 1
    if already:
        saved = db.backup_before(online, config.data_dir() / "backups", "copy-to-online")
        print(f"Saved the online records first: {saved}")
    counts = db.copy_records(local, online)
    print("Copied to the online database: " + ", ".join(f"{n} {table}" for table, n in counts.items()))
    return 0


def run_evals(only: str | None, pause: float) -> int:
    from .evals import run_all, write_report

    def show(r: dict) -> None:
        print(f"{'pass' if r['passed'] else 'FAIL'}  {r['id']:<28} {r['seconds']:>5}s  {', '.join(r['tools'])}")
        for why in r["failures"]:
            print(_dim(f"      {why}"))

    results = run_all(only, pause, on_result=show)
    if not results:
        print(f"No cases match '{only}'.")
        return 2
    write_report(results, config.MODEL)
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed} of {len(results)} passed. Details in evals/results.md")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
