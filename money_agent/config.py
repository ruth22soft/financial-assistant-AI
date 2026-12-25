"""Settings, read from environment variables with sensible defaults."""
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_env_file(path: Path) -> None:
    """Read KEY=value lines from a .env file. Values already set in the terminal win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(PROJECT_ROOT / ".env")

# ---------------------------------------------------------------- AI provider
# Both providers are free and speak the same "OpenAI-compatible" API, so the code is identical.
#   gemini: Google's Gemini API free tier. Needs a free key from https://aistudio.google.com/apikey
#           Note: on the free tier Google may use your messages to improve its products.
#   ollama: runs a model on your own computer. Free, private and works offline, but needs a
#           reasonably powerful laptop. Install from https://ollama.com, then `ollama pull <model>`.
PROVIDERS = {
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.5-flash-lite",
        "embed_model": "gemini-embedding-001",
        "key_env": "GEMINI_API_KEY",
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "model": "qwen3-vl:8b",
        "embed_model": "nomic-embed-text",  # optional: `ollama pull nomic-embed-text`, else keyword search
        "key_env": None,  # Ollama doesn't need a key
    },
}

PROVIDER = os.environ.get("MONEY_AGENT_PROVIDER", "gemini").strip().lower()
_preset = PROVIDERS.get(PROVIDER, {})
BASE_URL = os.environ.get("MONEY_AGENT_BASE_URL") or _preset.get("base_url")
MODEL = os.environ.get("MONEY_AGENT_MODEL") or _preset.get("model")
# For the guide library (RAG): turns text into numbers that capture its meaning.
EMBED_MODEL = os.environ.get("MONEY_AGENT_EMBED_MODEL") or _preset.get("embed_model") or "text-embedding-3-small"
KEY_ENV = _preset.get("key_env")


def api_key() -> str | None:
    """The key for the chosen provider, or None if it is missing."""
    if os.environ.get("MONEY_AGENT_API_KEY"):
        return os.environ["MONEY_AGENT_API_KEY"]
    if PROVIDER == "ollama":
        return "ollama"  # any non-empty value works
    return os.environ.get(KEY_ENV) if KEY_ENV else None


# ---------------------------------------------------------------- app settings
DB_PATH = Path(os.environ.get("MONEY_AGENT_DB", PROJECT_ROOT / "data" / "money.db"))
# Online database (PostgreSQL, e.g. on Neon). When set, the website, the Telegram bot and any laptop
# all use the same records instead of the local file above.
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
# On the public website: the password that opens your own records. Visitors without it get example money.
OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "").strip()


def database() -> Path | str:
    """Where the records are: the online database if DATABASE_URL is set, otherwise the local file."""
    return DATABASE_URL or DB_PATH


def data_dir() -> Path:
    """Backups and the bot's memory of what it sent live next to the local database file."""
    return DB_PATH.parent
# The guide library's embeddings, saved so a restart doesn't compute them again.
KNOWLEDGE_CACHE = PROJECT_ROOT / "data" / "knowledge_index.json"

# Public demo mode, for the deployed web app: every visitor gets a private copy of the sample
# data that disappears when they close the tab, and a cap on AI requests (your key pays for them).
DEMO_MODE = os.environ.get("MONEY_AGENT_DEMO", "").strip().lower() in ("1", "true", "yes")
# White label: which brand in brands/ to show (empty = our own Money Assistant). See branding.py.
BRAND = os.environ.get("MONEY_AGENT_BRAND", "").strip()
DEMO_MAX_AI_REQUESTS = int(os.environ.get("MONEY_AGENT_DEMO_MAX_REQUESTS", "30"))

# "Today" is the user's date, not the server's: a cloud server on UTC is still on yesterday
# between midnight and 03:00 in Addis Ababa.
TIMEZONE = os.environ.get("MONEY_AGENT_TIMEZONE", "Africa/Addis_Ababa")


def now() -> datetime:
    return datetime.now(ZoneInfo(TIMEZONE))


def local_today() -> date:
    return now().date()

# A category is flagged once it has used this share of its monthly limit.
ALERT_THRESHOLD = 0.8

# Safety net for the agent loop: the most tool rounds allowed for one user message.
MAX_AGENT_STEPS = 12

# Short-term memory: how many recent exchanges are sent to the model. Older ones are dropped;
# lasting facts live in the database (expenses, budgets, remembered rules) instead.
MAX_HISTORY_TURNS = 20

# ---------------------------------------------------------------- Telegram (optional)
# Lets the agent message you first. Create a bot with @BotFather to get the token, then run
# `python -m money_agent telegram` and send the bot any message: it replies with your chat id.
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
# When the running Telegram bot sends the proactive messages (24-hour clock, local time).
DAILY_CHECK_AT = os.environ.get("MONEY_AGENT_DAILY_AT", "20:00")
WEEKLY_SUMMARY_AT = os.environ.get("MONEY_AGENT_WEEKLY_AT", "18:00")  # on Sundays

CATEGORIES = [
    "Food & Drinks",
    "Groceries",
    "Transport",
    "Rent & Utilities",
    "Airtime & Internet",
    "Health",
    "Shopping",
    "Entertainment",
    "Education",
    "Business",
    "Family & Gifts",
    "Other",
]

# Money coming in. Kept apart from expenses, so a salary never counts as spending.
# "Regular" kinds are the ones the loan check may use as monthly income.
INCOME_KINDS = ["Salary", "Business", "Money received", "Other"]
REGULAR_INCOME_KINDS = ("Salary", "Business")

# Bills paid once or twice a month. Their month-end estimate is what has been spent so far,
# and they are only flagged when they go over the limit.
FIXED_CATEGORIES = {"Rent & Utilities", "Airtime & Internet", "Education"}
