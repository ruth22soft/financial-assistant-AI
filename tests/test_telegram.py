"""The Telegram bot with a fake Telegram API and a fake AI, so no network is needed."""
import json
from datetime import date, datetime

from money_agent import config, db
from money_agent.agent import MoneyAgent
from money_agent.telegram_bot import TelegramBot
from money_agent.tools import Ledger
from test_agent_loop import FakeClient, call, completion

ME = 111


def make_bot(responses, now=datetime(2026, 11, 18, 9, 0)):
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 11, 18))
    agent = MoneyAgent(ledger, client=FakeClient(responses), model="m")
    sent = []

    def api(method, **params):
        sent.append((method, params))
        return []

    bot = TelegramBot(agent, str(ME), api=api, fetch_file=lambda file_id: b"\xff\xd8 fake jpeg", now=lambda: now)
    return bot, ledger, sent


def messages(sent):
    return [p for m, p in sent if m == "sendMessage"]


def text(chat_id, body):
    return {"message": {"chat": {"id": chat_id}, "text": body}}


def test_strangers_only_get_their_chat_id():
    bot, _, sent = make_bot([])
    bot.handle(text(999, "Paid 200 for a taxi"))
    (msg,) = messages(sent)
    assert msg["chat_id"] == "999" and "TELEGRAM_CHAT_ID=999" in msg["text"]


def test_message_goes_to_the_agent():
    bot, ledger, sent = make_bot([
        completion(tool_calls=[call("c1", "add_expense", {"amount": 200, "category": "Transport"})]),
        completion(content="Saved 200 birr."),
    ])
    bot.handle(text(ME, "Paid 200 for a taxi"))
    assert messages(sent)[-1]["text"] == "Saved 200 birr."
    assert ledger.get_spending("today")["total"] == 200


def test_photo_is_read_as_a_receipt():
    bot, _, sent = make_bot([completion(content="Receipt saved.")])
    bot.handle({"message": {"chat": {"id": ME}, "caption": "work lunch",
                            "photo": [{"file_id": "small"}, {"file_id": "big"}]}})
    request = bot.agent.client.calls[0]["messages"][-1]["content"]
    assert any(p["type"] == "image_url" for p in request)
    assert messages(sent)[-1]["text"] == "Receipt saved."


def test_image_sent_as_a_file_keeps_its_type():
    bot, _, _ = make_bot([completion(content="Receipt saved.")])
    bot.handle({"message": {"chat": {"id": ME}, "document": {"file_id": "f", "mime_type": "image/png"}}})
    request = bot.agent.client.calls[0]["messages"][-1]["content"]
    (image,) = [p for p in request if p["type"] == "image_url"]
    assert image["image_url"]["url"].startswith("data:image/png;base64,")


def test_long_replies_fit_in_one_telegram_message():
    bot, _, sent = make_bot([completion(content="x" * 5000)])
    bot.handle(text(ME, "Tell me everything"))
    assert len(messages(sent)[-1]["text"]) == 4096


def test_delete_shows_buttons_and_approve_runs_it():
    bot, ledger, sent = make_bot([
        completion(tool_calls=[call("c1", "delete_expense", {"expense_id": 1})]),
        completion(content="Tap Approve to delete it."),
    ])
    ledger.add_expense(200, "Transport")
    bot.handle(text(ME, "delete the taxi"))
    assert "reply_markup" in messages(sent)[-1]
    bot.handle({"callback_query": {"id": "q", "data": "approve", "message": {"chat": {"id": ME}}}})
    assert ledger.list_expenses()["expenses"] == []
    assert messages(sent)[-1]["text"].startswith("Approved.")


def test_daily_check_is_sent_once_after_its_time(monkeypatch):
    monkeypatch.setattr(config, "DAILY_CHECK_AT", "20:00")
    bot, _, sent = make_bot([completion(content="All on track.")], now=datetime(2026, 11, 18, 20, 5))
    bot.run_schedule()
    bot.run_schedule()  # a second poll the same evening sends nothing more
    assert [m["text"] for m in messages(sent)] == ["All on track."]
    assert "Daily check" in bot.agent.client.calls[0]["messages"][-1]["content"]


def test_nothing_is_sent_before_its_time(monkeypatch):
    monkeypatch.setattr(config, "DAILY_CHECK_AT", "20:00")
    bot, _, sent = make_bot([], now=datetime(2026, 11, 18, 9, 0))
    bot.run_schedule()
    assert messages(sent) == []


def test_polling_uses_the_real_call_function(monkeypatch):
    # The fake api above accepts anything, which hid a crash: Telegram's own `timeout` parameter
    # clashed with call()'s network timeout, so the real bot never received a message.
    import io
    import urllib.request
    from money_agent import telegram_bot

    seen = {}

    def fake_urlopen(req, timeout):
        seen["body"], seen["http_timeout"] = json.loads(req.data), timeout
        return io.BytesIO(b'{"ok": true, "result": []}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    bot = TelegramBot(agent=None, chat_id=str(ME), api=telegram_bot.call)
    bot.poll_once(wait=25)
    assert seen["body"]["timeout"] == 25        # how long Telegram holds the request open
    assert seen["http_timeout"] == 35          # how long we wait for the network, a little longer


def test_a_forwarded_message_gets_the_sms_protection():
    bot, ledger, sent = make_bot([completion(content="Saved 80 birr.")])
    msg = text(ME, "Your account 1000123456789 was debited ETB 80.00 at Bole Cafe.")
    msg["message"]["forward_origin"] = {"type": "user", "date": 0}
    bot.handle(msg)
    first_request = bot.agent.client.calls[0]["messages"][-1]["content"]
    assert first_request.startswith("<bank_sms>") and "1000123456789" not in first_request



def test_amharic_command_makes_the_evening_check_amharic(monkeypatch):
    from money_agent.agent import LANGUAGE_KEY
    monkeypatch.setattr(config, "DAILY_CHECK_AT", "20:00")
    bot, ledger, sent = make_bot([completion(content="ሁሉም በጀት ላይ ነው።")], now=datetime(2026, 11, 18, 20, 5))
    bot.handle(text(ME, "/amharic"))
    assert ledger.memories()[LANGUAGE_KEY] == "Amharic"
    assert "በአማርኛ" in messages(sent)[-1]["text"]
    bot.run_schedule()
    assert "Write the whole message in Amharic" in bot.agent.client.calls[0]["messages"][-1]["content"]
    bot.handle(text(ME, "/english"))
    assert ledger.memories()[LANGUAGE_KEY] == "English"


def test_off_stops_the_evening_check_until_on(monkeypatch):
    monkeypatch.setattr(config, "DAILY_CHECK_AT", "20:00")
    bot, _, sent = make_bot([completion(content="All on track.")], now=datetime(2026, 11, 18, 20, 5))
    bot.handle(text(ME, "/off"))
    bot.run_schedule()
    assert bot.agent.client.calls == []                     # nothing sent while off
    assert "/on" in messages(sent)[-1]["text"]
    bot.handle(text(ME, "/on"))
    bot.run_schedule()
    assert bot.agent.client.calls == []                     # switching on at 20:05 doesn't fire tonight's at once
    bot.now = lambda: datetime(2026, 11, 19, 20, 1)
    bot.run_schedule()
    assert messages(sent)[-1]["text"] == "All on track."     # the next evening it's back


def test_a_restart_neither_repeats_nor_forgets_the_evening_check(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DAILY_CHECK_AT", "20:00")
    state = tmp_path / "telegram_state.json"
    late = datetime(2026, 11, 18, 21, 30)  # the laptop was off at 20:00 and woke up at 21:30
    bot, ledger, sent = make_bot([completion(content="Late, but here's tonight's check.")], now=late)
    bot.state_path, bot.last_sent = state, {}
    bot.run_schedule()
    assert messages(sent)[-1]["text"] == "Late, but here's tonight's check."
    again = TelegramBot(bot.agent, str(ME), api=bot.api, now=lambda: late, state_path=state)  # a restart
    again.run_schedule()
    assert len(bot.agent.client.calls) == 1                 # not sent a second time


def test_bot_keeps_a_daily_copy_of_the_database(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    bot, ledger, sent = make_bot([])
    ledger.add_expense(300, "Transport")
    bot.backup_once_a_day()
    bot.backup_once_a_day()
    assert [p.name for p in (tmp_path / "backups").iterdir()] == ["money-2026-11-18.db"]


def test_an_old_approve_button_does_not_approve_a_newer_request():
    """Request 1 is shown with buttons, a new message cancels it and makes request 2: tapping request 1's
    Approve must not delete what request 2 asked about."""
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 11, 18))
    agent = MoneyAgent(ledger, client=FakeClient([
        completion(tool_calls=[call("c1", "delete_expense", {"expense_id": 1})]),
        completion(content="Tap Approve to delete the taxi."),
        completion(tool_calls=[call("c2", "delete_expense", {"expense_id": 2})]),
        completion(content="Tap Approve to delete the rent."),
    ]), model="m")
    sent, ids = [], iter(range(100, 200))

    def api(method, **params):
        sent.append((method, params))
        return {"message_id": next(ids)} if method == "sendMessage" else []

    bot = TelegramBot(agent, str(ME), api=api, now=lambda: datetime(2026, 11, 18, 9, 0))
    ledger.add_expense(200, "Transport")
    ledger.add_expense(9000, "Rent & Utilities")
    bot.handle(text(ME, "delete the taxi"))
    first_buttons = bot.buttons_message_id
    bot.handle(text(ME, "actually delete the rent"))
    bot.handle({"callback_query": {"id": "q", "data": "approve",
                                   "message": {"chat": {"id": ME}, "message_id": first_buttons}}})
    assert len(ledger.list_expenses()["expenses"]) == 2                      # nothing deleted
    assert "expired" in messages(sent)[-1]["text"]
    bot.handle({"callback_query": {"id": "q2", "data": "approve",
                                   "message": {"chat": {"id": ME}, "message_id": bot.buttons_message_id}}})
    assert [e["category"] for e in ledger.list_expenses()["expenses"]] == ["Transport"]   # the rent went
