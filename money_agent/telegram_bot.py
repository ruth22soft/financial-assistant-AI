"""Telegram: the agent messages you first, and you can chat with it from your phone.

    python -m money_agent telegram                    # run the bot (keep it running)
    python -m money_agent daily-check --telegram      # one-off: send the daily check (for cron)

Only the standard library is used. The bot asks Telegram for new messages ("long polling"),
so it works from a laptop with no public address. It only answers TELEGRAM_CHAT_ID: anyone
else who finds the bot gets their chat id back and nothing more.
"""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime
from typing import Any, Callable

import openai

from . import config
from .agent import LANGUAGE_KEY, MoneyAgent
from .errors import friendly_error

API = "https://api.telegram.org"
HELP = ("Send me what you spent (\"Paid 200 for a taxi\"), money you received (\"Got my salary, 35,000\"), "
        "a photo of a receipt, or a bank SMS starting with /sms. Ask anything about your money, or for advice "
        "(\"How does an equb work?\", \"How do I build an emergency fund?\").\n\n/check  daily budget check\n/weekly  weekly summary"
        "\n/amharic  check-ins and summaries in Amharic (/english to switch back)")
APPROVE, CANCEL = "approve", "cancel"
MAX_MESSAGE = 4096  # Telegram's limit for one message


def call(method: str, http_timeout: float = 15, **params) -> Any:
    """Call one Telegram Bot API method and return its result.

    http_timeout is how long to wait for the network. It can't be called `timeout`: getUpdates
    has its own `timeout` parameter, and the two clashed, so the bot never received a message.
    """
    req = urllib.request.Request(f"{API}/bot{config.TELEGRAM_BOT_TOKEN}/{method}",
                                 data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=http_timeout) as resp:
        body = json.load(resp)
    if not body.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {body.get('description')}")
    return body["result"]


def download(file_id: str) -> bytes:
    path = call("getFile", file_id=file_id)["file_path"]
    with urllib.request.urlopen(f"{API}/file/bot{config.TELEGRAM_BOT_TOKEN}/{path}", timeout=30) as resp:
        return resp.read()


def send(text: str) -> None:
    """Send one message to you (used by the cron jobs)."""
    if len(text) > MAX_MESSAGE:
        text = text[:MAX_MESSAGE - 1] + "…"
    call("sendMessage", chat_id=config.TELEGRAM_CHAT_ID, text=text)


class TelegramBot:
    """Turns Telegram updates into agent calls. `api` and `fetch_file` can be swapped out in tests."""

    def __init__(self, agent: MoneyAgent, chat_id: str, api: Callable = call,
                 fetch_file: Callable[[str], bytes] = download, now: Callable[[], datetime] = config.now):
        self.agent = agent
        self.chat_id = str(chat_id)
        self.api = api
        self.fetch_file = fetch_file
        self.now = now
        self.offset: int | None = None
        self.last_sent: dict[str, str] = {}  # job name -> date it last ran, so each runs once a day

    def say(self, text: str, chat_id: str | int | None = None, buttons: bool = False) -> None:
        if len(text) > MAX_MESSAGE:  # Telegram refuses longer messages
            text = text[:MAX_MESSAGE - 1] + "…"
        params: dict = {"chat_id": chat_id or self.chat_id, "text": text}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[{"text": "Approve", "callback_data": APPROVE},
                                                           {"text": "Cancel", "callback_data": CANCEL}]]}
        self.api("sendMessage", **params)

    # ---------------------------------------------------------- incoming updates
    def poll_once(self, wait: int = 25) -> None:
        params = {"timeout": wait, "allowed_updates": ["message", "callback_query"]}
        if self.offset is not None:
            params["offset"] = self.offset
        for update in self.api("getUpdates", http_timeout=wait + 10, **params):
            self.offset = update["update_id"] + 1
            self.handle(update)

    def handle(self, update: dict) -> None:
        if "callback_query" in update:
            self._on_button(update["callback_query"])
        elif "message" in update:
            self._on_message(update["message"])

    def _on_message(self, msg: dict) -> None:
        chat_id = str(msg["chat"]["id"])
        if chat_id != self.chat_id:  # a stranger, or setup: tell them their id and do nothing else
            self.say(f"This is a private money assistant. Your chat id is {chat_id}. If this is your bot, put "
                     f"TELEGRAM_CHAT_ID={chat_id} in the .env file and restart it.", chat_id=chat_id)
            return
        text = (msg.get("text") or msg.get("caption") or "").strip()
        cmd, _, rest = text.partition(" ")
        image = self._image_file(msg)
        if image:
            file_id, media_type = image
            data = self.fetch_file(file_id)
            self._reply(lambda: self.agent.send_receipt_bytes(data, media_type, text))
        elif cmd in ("/start", "/help"):
            self.say(HELP)
        elif cmd == "/check":
            self._reply(self.agent.daily_check)
        elif cmd == "/weekly":
            self._reply(self.agent.weekly_summary)
        elif cmd in ("/amharic", "/english"):
            self.agent.ledger.remember(LANGUAGE_KEY, "Amharic" if cmd == "/amharic" else "English")
            self.say("እሺ! የምሽቱ የበጀት ፍተሻ እና የእሁድ ማጠቃለያ ከአሁን ጀምሮ በአማርኛ ይመጣሉ። (/english ወደ እንግሊዝኛ ይመልሳል)"
                     if cmd == "/amharic" else "Done! Your evening check and Sunday summary will come in English.")
        elif cmd == "/sms" and rest.strip():
            self._reply(lambda: self.agent.send_sms(rest))
        elif text and (msg.get("forward_origin") or msg.get("forward_date")):
            # Forwarded from the bank's chat or anywhere else: outside text, so it gets the SMS protection.
            self._reply(lambda: self.agent.send_sms(text))
        elif text:
            self._reply(lambda: self.agent.ask(text))

    @staticmethod
    def _image_file(msg: dict) -> tuple[str, str] | None:
        """The file id and type of a photo, or of an image sent as a file."""
        if msg.get("photo"):  # Telegram sends several sizes, always as JPEG; the last is the largest
            return msg["photo"][-1]["file_id"], "image/jpeg"
        doc = msg.get("document") or {}
        if doc.get("mime_type") in ("image/jpeg", "image/png", "image/webp"):
            return doc["file_id"], doc["mime_type"]
        return None

    def _on_button(self, query: dict) -> None:
        self.api("answerCallbackQuery", callback_query_id=query["id"])
        if str(query["message"]["chat"]["id"]) != self.chat_id:
            return
        if not self.agent.pending:
            self.say("That request has expired. Ask again if you still want it.")
            return
        approved = query.get("data") == APPROVE
        result = self.agent.resolve_pending(approved)
        self.say(("Approved. " if approved else "Cancelled, nothing was changed. ") + result)

    def _reply(self, fn: Callable[[], str]) -> None:
        self.api("sendChatAction", chat_id=self.chat_id, action="typing")
        try:
            reply = fn()
        except openai.OpenAIError as exc:
            reply = friendly_error(exc) or f"Something went wrong: {exc}"
        self.say(reply, buttons=bool(self.agent.pending))

    # ---------------------------------------------------------- initiative
    def _due_jobs(self) -> list[tuple[str, Callable[[], str]]]:
        now = self.now()
        jobs = [("daily", config.DAILY_CHECK_AT, self.agent.daily_check)]
        if now.weekday() == 6:
            jobs.append(("weekly", config.WEEKLY_SUMMARY_AT, self.agent.weekly_summary))
        today = now.date().isoformat()
        return [(name, job) for name, at, job in jobs
                if now.strftime("%H:%M") >= at and self.last_sent.get(name) != today]

    def run_schedule(self) -> None:
        """Start the loop without being asked: the daily check, and the weekly summary on Sundays."""
        for name, job in self._due_jobs():
            self.last_sent[name] = self.now().date().isoformat()
            self._reply(job)

    def run_forever(self) -> None:
        print(f"Telegram bot running. Daily check at {config.DAILY_CHECK_AT}, weekly summary Sundays at "
              f"{config.WEEKLY_SUMMARY_AT} ({config.TIMEZONE}). Press Ctrl+C to stop.")
        # Started after 20:00? Skip today's check rather than sending it the moment the bot starts.
        for name, _ in self._due_jobs():
            self.last_sent[name] = self.now().date().isoformat()
        while True:
            try:
                self.run_schedule()
                self.poll_once()
            except KeyboardInterrupt:
                return
            except Exception as exc:  # network blip: wait and carry on rather than crash overnight
                print(f"Telegram error: {exc}. Retrying in 10 seconds.")
                time.sleep(10)
