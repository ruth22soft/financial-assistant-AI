"""Web app for the AI Financial Assistant.

Run:  streamlit run app.py
Then open the address it prints (usually http://localhost:8501).
"""
from __future__ import annotations

import hmac
import html
import json
import os
import time
from datetime import date, timedelta

import altair as alt
import openai
import streamlit as st

# On Streamlit Community Cloud, settings live in the app's "Secrets" box. Copy them into the
# environment before money_agent reads its settings. Locally, the .env file is used instead.
try:
    for _key, _value in st.secrets.items():
        _pairs = _value.items() if hasattr(_value, "items") else [(_key, _value)]  # also accept a [section]
        for _k, _v in _pairs:
            if isinstance(_v, (str, int, float, bool)):
                os.environ.setdefault(_k, str(_v))
except Exception:  # no secrets file: running locally
    pass

from money_agent.freshness import reload_if_changed  # noqa: E402

reload_if_changed()  # after an update, never mix the new page with old money_agent code

from money_agent import config, db  # noqa: E402  (must come after the secrets are loaded)
from money_agent import agent as agent_module  # noqa: E402
from money_agent.agent import LANGUAGE_KEY, MoneyAgent
from money_agent.errors import friendly_error, missing_key_message  # noqa: E402
from money_agent.seed import seed  # noqa: E402
from money_agent.tools import Ledger, ToolError  # noqa: E402

from money_agent import branding, ui_text  # noqa: E402

# Secrets saved on Streamlit Cloud while the app is running reach os.environ (above) on the next page load,
# but config read its settings once, at start. Read the two that switch on the owner's online records again.
for _name in ("DATABASE_URL", "OWNER_PASSWORD"):
    if not getattr(config, _name):
        setattr(config, _name, os.environ.get(_name, "").strip())

BRAND = branding.current()  # white label: MONEY_AGENT_BRAND=brightway shows a partner's brand
st.set_page_config(page_title=BRAND.app_title, page_icon=":material/account_balance_wallet:", layout="wide")

def tr(text: str, **values) -> str:
    """The page's words in the chosen language (English or Amharic). The Amharic is in money_agent/ui_text.py."""
    return ui_text.translate(text, st.session_state.get("lang", "English"), **values)


def amharic() -> bool:
    return st.session_state.get("lang") == "Amharic"


def cat_name(category: str) -> str:
    """A category's name to show. Saved data always keeps the English name."""
    return ui_text.CATEGORIES_AM.get(category, category) if amharic() else category


def lang_key(name: str) -> str:
    """A widget key per language, for choices shown under translated names (Streamlit remembers a choice
    by its shown name, so a name that changes would break it). The choice is carried over on a switch."""
    ss = st.session_state
    key = f"{name}_{ss.get('lang', 'English')}"
    if key not in ss:
        for other in (f"{name}_English", f"{name}_Amharic"):
            if other != key and ss.get(other) is not None:
                ss[key] = ss[other]
    return key


def day_text(d: date, weekday: bool = False) -> str:
    """e.g. "18 Nov" or "Wed 18 Nov"; in Amharic "18 ኖቬምበር" or "ረቡዕ 18 ኖቬምበር" (the calendar stays Gregorian)."""
    if amharic():
        text = f"{d.day} {ui_text.MONTHS_AM[d.month - 1]}"
        return f"{ui_text.WEEKDAYS_AM[d.weekday()]} {text}" if weekday else text
    return d.strftime("%a %d %b" if weekday else "%d %b")


STATUS = {  # fill, icon, label: a status always shows an icon and a word, never color alone
    "ok": ("#2E58CC", "✓", "On track"),
    "watch": ("#E8A10E", "!", "Getting close"),
    "over": ("#D03B3B", "✕", "Over budget"),
}
# A picture for each category, so lists and charts can be read at a glance.
CATEGORY_EMOJI = {
    "Food & Drinks": "🍲", "Groceries": "🛒", "Transport": "🚕", "Rent & Utilities": "🏠",
    "Airtime & Internet": "📱", "Health": "💊", "Shopping": "🛍️", "Entertainment": "🎬",
    "Education": "🎓", "Business": "💼", "Family & Gifts": "🎁", "Other": "📦",
}


def with_emoji(category: str) -> str:
    return f"{CATEGORY_EMOJI.get(category, '🏷️')} {cat_name(category)}"

st.markdown("""
<style>
  /* Colors work in the light and the dark theme: text takes the theme's own color, muted text
     and tinted backgrounds are mixed from it, so nothing here is fixed to a white page. */
  .meter-row { margin: 0 0 14px; }
  .meter-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 8px; font-size: 0.92rem; }
  .meter-head b { font-weight: 600; color: inherit; }
  .meter-head span { color: color-mix(in srgb, currentColor 72%, transparent); font-variant-numeric: tabular-nums; }
  .meter-track { height: 8px; border-radius: 99px; margin: 6px 0 4px; overflow: hidden; }
  .meter-fill { height: 100%; border-radius: 99px; }
  .meter-foot { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 8px; font-size: 0.8rem; color: color-mix(in srgb, currentColor 72%, transparent); }
  .status-badge { display: inline-flex; white-space: nowrap; align-items: center; gap: 5px; font-weight: 600; color: inherit; }
  .status-dot { width: 16px; height: 16px; border-radius: 50%; color: #fff; font-size: 10px; line-height: 16px;
                text-align: center; display: inline-block; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(105px, 1fr)); gap: 12px; margin: 4px 0 16px; }
  .tile { background: color-mix(in srgb, currentColor 7%, transparent); border-radius: 10px; padding: 10px 12px; min-width: 0; }
  .tile-label { font-size: 0.78rem; color: color-mix(in srgb, currentColor 72%, transparent); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tile-value { white-space: nowrap; font-size: 1.45rem; font-weight: 600; color: inherit; font-variant-numeric: tabular-nums; }
  .factor { display: grid; grid-template-columns: minmax(0, 11rem) 1fr 3rem; align-items: center; gap: 8px;
            font-size: 0.85rem; color: inherit; padding: 3px 0; }
  .factor-label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .factor-label small { display: block; color: color-mix(in srgb, currentColor 72%, transparent); font-size: 0.75rem; }
  .factor-track { position: relative; height: 12px; }
  .factor-track::before { content: ""; position: absolute; left: 50%; top: -3px; bottom: -3px; width: 1px; background: color-mix(in srgb, currentColor 30%, transparent); }
  .factor-bar { position: absolute; top: 0; height: 12px; }
  .factor-value { text-align: right; font-variant-numeric: tabular-nums; color: color-mix(in srgb, currentColor 72%, transparent); }
  /* Friendly look: a colourful welcome banner, soft rounded cards, and a coloured summary card. */
  .block-container { padding-top: 3.4rem; }
  .hero { position: relative; overflow: hidden; border-radius: 22px; padding: 24px 30px 22px; margin-bottom: 18px;
          color: #fff; background: linear-gradient(115deg, #2443A8 0%, #2E58CC 40%, #1F9D63 100%);
          box-shadow: 0 10px 30px -12px rgba(46, 88, 204, .55); }
  .hero::before, .hero::after { content: ""; position: absolute; border-radius: 50%; background: rgba(255,255,255,.09); }
  .hero::before { width: 260px; height: 260px; right: -60px; top: -120px; }
  .hero::after { width: 160px; height: 160px; right: 140px; bottom: -110px; }
  .hero-hi { font-size: .98rem; font-weight: 600; opacity: .92; }
  .hero h1 { font-size: 2.25rem; margin: 2px 0 0; padding: 0; line-height: 1.2; color: #fff; }
  .hero p { margin: 6px 0 14px; max-width: 44rem; font-size: 1.02rem; color: rgba(255,255,255,.9); }
  .hero-chips { display: flex; flex-wrap: wrap; gap: 8px; position: relative; z-index: 1; }
  .hero-chip { background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.25); border-radius: 99px;
               padding: 4px 12px; font-size: .84rem; white-space: nowrap; }
  .section-title { font-size: 1.3rem; font-weight: 700; margin: 4px 0 2px; }
  .section-sub { font-size: .88rem; color: color-mix(in srgb, currentColor 65%, transparent); margin-bottom: 10px; }
  /* The four money cards */
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 6px 0 12px; }
  .stat { display: flex; gap: 12px; align-items: flex-start; border-radius: 16px; padding: 14px 16px;
          background: color-mix(in srgb, currentColor 3%, transparent);
          border: 1px solid color-mix(in srgb, currentColor 10%, transparent); }
  .stat-icon { flex: none; width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center; font-size: 1.3rem; }
  .stat-body { min-width: 0; }
  .stat-label { font-size: .84rem; color: color-mix(in srgb, currentColor 68%, transparent); }
  .stat-value { font-size: 1.55rem; font-weight: 700; line-height: 1.25; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .stat-value small { font-size: .9rem; font-weight: 600; opacity: .7; margin-left: 3px; }
  .stat-note { font-size: .8rem; color: color-mix(in srgb, currentColor 64%, transparent); margin-top: 1px; }
  .stat-note b { font-weight: 600; }
  /* Money used vs. month gone */
  .pace { border-radius: 16px; padding: 12px 16px 14px; margin: 0 0 14px;
          border: 1px solid color-mix(in srgb, currentColor 10%, transparent); }
  .pace-head { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px 10px; font-size: .9rem; }
  .pace-head span { color: color-mix(in srgb, currentColor 68%, transparent); }
  .pace-track { position: relative; height: 12px; border-radius: 99px; margin: 9px 0 4px;
                background: color-mix(in srgb, currentColor 9%, transparent); }
  .pace-fill { height: 100%; border-radius: 99px; }
  .pace-today { position: absolute; top: -5px; bottom: -5px; width: 3px; border-radius: 2px; background: currentColor; opacity: .55; }
  .pace-foot { font-size: .78rem; color: color-mix(in srgb, currentColor 64%, transparent); }
  /* Insight cards */
  .insights { display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 12px; margin: 2px 0 18px; }
  .insight { border-radius: 16px; padding: 12px 14px; background: color-mix(in srgb, #2E58CC 7%, transparent); }
  .insight-emoji { font-size: 1.35rem; }
  .insight-label { font-size: .78rem; color: color-mix(in srgb, currentColor 66%, transparent); margin-top: 2px; }
  .insight-value { font-weight: 700; font-size: 1.02rem; margin: 1px 0; }
  .insight-note { font-size: .78rem; color: color-mix(in srgb, currentColor 66%, transparent); }
  /* Ranked places */
  .places { margin: 4px 0 6px; }
  .place { display: flex; align-items: center; gap: 10px; padding: 7px 0;
           border-bottom: 1px solid color-mix(in srgb, currentColor 8%, transparent); font-size: .92rem; }
  .place-rank { flex: none; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; font-size: .75rem;
                font-weight: 700; color: #fff; background: #2E58CC; }
  .place-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .place-amount { font-variant-numeric: tabular-nums; font-weight: 600; }
  [data-testid="stChatMessage"] { border-radius: 16px; }
  [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stExpander"] details { border-radius: 14px; }
  .stTabs [data-baseweb="tab-list"] { gap: 6px; }
  .stTabs [data-baseweb="tab"] { padding: 6px 12px; border-radius: 10px 10px 0 0; }
  /* Question chips wrap onto the next line instead of running off the edge. */
  .stButtonGroup [role="radiogroup"] { flex-wrap: wrap; row-gap: 8px; }
  /* The upload box: the "200MB per file" line means nothing to most people. */
  [data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
  /* Loan check: labels wrap rather than being cut off with "..." */
  .tile-label, .factor-label { white-space: normal; overflow: visible; text-overflow: clip; line-height: 1.25; }
  /* Getting started, shown before there is any money to show */
  .start { border-radius: 18px; padding: 18px 20px 6px; background: color-mix(in srgb, #2E58CC 7%, transparent);
           border: 1px solid color-mix(in srgb, #2E58CC 18%, transparent); }
  .start h3 { margin: 0 0 4px; padding: 0; font-size: 1.2rem; }
  .start-step { display: flex; gap: 12px; align-items: flex-start; margin: 12px 0; }
  .start-num { flex: none; width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center;
               background: #2E58CC; color: #fff; font-weight: 700; font-size: .9rem; }
  .start-step b { display: block; }
  .start-step span { font-size: .88rem; color: color-mix(in srgb, currentColor 70%, transparent); }
  .loan-hint { font-size: .85rem; margin-top: 4px; }
  /* The chat box grows with the conversation, up to a scrolling height. */
  div:has(> .st-key-chat_box) { height: auto !important; flex: 0 1 auto !important; min-height: 240px; max-height: 560px; }
  .st-key-chat_box { height: auto !important; flex: 1 1 auto !important; min-height: 0; }
  @media (max-width: 640px) {
    .block-container { padding-left: 1rem; padding-right: 1rem; }
    .hero { padding: 18px 18px 16px; border-radius: 18px; }
    .hero h1 { font-size: 1.75rem; }
    .hero p { font-size: .94rem; margin-bottom: 10px; }
    .hero-chip { font-size: .74rem; padding: 3px 9px; }
    div:has(> .st-key-chat_box) { max-height: 70vh; }
    .stat-value { font-size: 1.3rem; }
  }
  [class*="st-key-headline_"] { border-radius: 14px; padding: 12px 16px 2px; border-left: 6px solid; margin-bottom: 6px; }
  .st-key-headline_good { border-left-color: #1F9D63; background: color-mix(in srgb, #1F9D63 12%, transparent); }
  .st-key-headline_careful { border-left-color: #E8A10E; background: color-mix(in srgb, #E8A10E 14%, transparent); }
  .st-key-headline_over { border-left-color: #D03B3B; background: color-mix(in srgb, #D03B3B 12%, transparent); }
  [data-testid="stSidebar"] h3 { font-size: 1.05rem; padding-top: 0.4rem; }
  .stButton button, .stDownloadButton button, .stLinkButton a { border-radius: 10px; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- session state
def is_demo() -> bool:
    """Visitors to the public website get private example money. The owner, signed in with the password, doesn't."""
    return config.DEMO_MODE and not st.session_state.get("owner")


def init_state() -> None:
    ss = st.session_state
    if "ledger" in ss and type(ss.ledger) is not Ledger:
        # The app was updated while this tab was open, so this ledger was made by the old code and lacks
        # the new methods (it crashed with AttributeError once). Start the session again on the new code.
        for name in ("ledger", "agent", "last_loan"):
            ss.pop(name, None)
    if "ledger" not in ss:
        if is_demo():  # a private, throwaway database for each visitor, pre-filled
            ss.ledger = Ledger(db.connect(":memory:", check_same_thread=False))
            seed(ss.ledger)
        else:  # your own records: the online database if DATABASE_URL is set, otherwise data/money.db
            try:
                ss.ledger = Ledger(db.connect(config.database(), check_same_thread=False))
            except Exception:
                ss.pop("owner", None)
                st.error(tr("Couldn't reach the online database. Check DATABASE_URL and the internet connection, "
                            "then reload the page."), icon=":material/cloud_off:")
                st.stop()
            try:
                db.daily_backup(ss.ledger.conn, BACKUP_FOLDER, ss.ledger.today)  # one copy a day, last 14 kept
            except Exception:  # a failed copy must never stop the page
                pass
        ss.ai_requests = 0
        ss.chat = []        # what the page shows: {"role", "text", "actions", "image"}
        ss.agent = None     # created on first use, so the page works without a key
        ss.upload_key = 0   # changing this clears the upload box after a receipt is sent


KEY_PAGE = "https://aistudio.google.com/apikey"


def active_key() -> tuple[str | None, str]:
    """Which key to use: the visitor's own (pasted in the sidebar) first, then the app owner's."""
    own = (st.session_state.get("visitor_key") or "").strip()
    if own:
        return own, "visitor"
    if config.api_key():
        return config.api_key(), "shared"
    return None, "none"


def get_agent() -> MoneyAgent | None:
    ss = st.session_state
    key, _ = active_key()
    if key is None:
        return None
    if ss.agent is None:
        ss.agent = MoneyAgent(ss.ledger, client=agent_module.make_client(key), on_tool_call=_record_action)
    elif ss.get("agent_key") != key:  # the visitor added or changed their key: keep the chat, swap the key
        ss.agent.client = agent_module.make_client(key)
    ss.agent_key = key
    return ss.agent


def no_key_message() -> str:
    if config.PROVIDER != "gemini":
        return missing_key_message()
    return tr("To start chatting, I need a free key from Google. Open **Your free Google key** in the side menu: "
              "you can get one in a minute at {page} (sign in with Google, then click Create API key).", page=KEY_PAGE)


def _record_action(name: str, args: dict, output: str, is_error: bool) -> None:
    st.session_state.current_actions.append((name, args, is_error))
    if name == "check_loan_readiness" and not is_error:  # shown, with its explanation, on the dashboard
        st.session_state.last_loan = json.loads(output)
        st.session_state.open_loan_tab = True  # so the full explanation opens next to the reply


def run_agent(user_text: str, call, image: bytes | None = None) -> None:
    """Show the user's message, let the agent work, show its reply with the actions it took."""
    ss = st.session_state
    ss.chat.append({"role": "user", "text": user_text, "image": image})
    agent = get_agent()
    ss.current_actions = []
    trace = None
    shared = active_key()[1] == "shared"
    if agent is None:
        reply = no_key_message()
    elif is_demo() and shared and ss.ai_requests >= config.DEMO_MAX_AI_REQUESTS:
        reply = tr("You've used all the free questions in this demo. To keep going, add your own free key under "
                   "**Your free Google key** in the side menu (get one at {page}).", page=KEY_PAGE)
    else:
        if shared:
            ss.ai_requests += 1
        with st.spinner(tr("Thinking...")):
            try:
                reply = call(agent)
            except openai.OpenAIError as exc:
                reply = explain(exc)
            trace = agent.last_trace
    ss.chat.append({"role": "assistant", "text": reply, "actions": list(ss.current_actions), "trace": trace})
    st.rerun()


def resolve_pending(approved: bool) -> None:
    """The user answered the approval box: run or drop what the agent asked for."""
    ss = st.session_state
    ss.current_actions = []
    result = "  \n".join(ui_text.approval_text(line, ss.lang) for line in ss.agent.resolve_pending(approved).splitlines())
    ss.chat.append({"role": "assistant", "text": tr("Approved.") + " " + result if approved
                    else tr("Cancelled, nothing changed.") + " " + result,
                    "actions": list(ss.current_actions)})
    st.rerun()


# ---------------------------------------------------------------- pieces of the page
def render_key_box() -> None:
    """The Google key. Tucked away when the demo already has one; open when chatting needs it."""
    ss = st.session_state
    _, source = active_key()
    title = tr("Your free Google key") + ("" if source == "none" else " " + tr("(optional)"))
    with st.expander(title, icon=":material/key:", expanded=source == "none"):
        if source == "none":
            st.caption(tr("The assistant needs a free key from Google to chat. It takes about a minute: sign in "
                          "with Google, click **Create API key**, and paste it here."))
        elif source == "shared":
            left = max(0, config.DEMO_MAX_AI_REQUESTS - ss.ai_requests) if is_demo() else None
            extra = " " + tr("You have {n} free questions left.", n=left) if left is not None else ""
            st.caption(tr("You can chat right away.") + extra + " "
                       + tr("Add your own free key to keep going without a limit."))
        st.text_input(tr("Key"), type="password", key="visitor_key", placeholder=tr("Paste your key here (AIza...)"),
                      help=tr("Used only in this browser tab. It's never saved and no one else can see it."))
        if source == "visitor":
            st.caption(tr("Using your key. It stays in this tab only."))
            if st.button(tr("Check my key"), width="stretch"):
                ss.key_check = check_key(active_key()[0])
            if ss.get("key_check"):
                ok, message = ss.key_check
                (st.success if ok else st.error)(message)
        st.link_button(tr("Get a free key"), KEY_PAGE, width="stretch", icon=":material/open_in_new:")


def explain(exc: Exception) -> str:
    """Plain-language error; a visitor's bad key gets advice about the sidebar, not the .env file."""
    message = friendly_error(exc) or f"Something went wrong: {exc}"
    if "API key was rejected" in message and active_key()[1] == "visitor":
        return tr("Google rejected that key. Copy it again from AI Studio (it usually starts with AIza) and paste "
                  "the whole key under **Your free Google key**, with no spaces.")
    if any(w in message for w in (".env", "MONEY_AGENT_", "isn't allowed to use that model")):
        # A setup problem on the app owner's side: nothing the visitor can fix, so don't show settings names.
        return tr("Sorry, I can't reach my AI helper right now. Please try again in a few minutes, or add your own "
                  "free key under **Your free Google key** in the side menu.")
    return message


def check_key(key: str) -> tuple[bool, str]:
    """Send one tiny request with the visitor's key and report whether it works."""
    try:
        agent_module.make_client(key).chat.completions.create(
            model=config.MODEL, messages=[{"role": "user", "content": "Reply with just OK."}])
        return True, tr("Your key works.")
    except openai.OpenAIError as exc:
        return False, explain(exc)


LANGUAGES = {"English": "English", "አማርኛ": "Amharic"}  # label shown -> language saved


def _save_language() -> None:
    """One setting for everything: this page, the assistant's check-ins and the Sunday summary, here and
    on Telegram. It is kept with the user's other preferences, so it is still set next time."""
    choice = st.session_state.get("ui_language")
    if choice:
        st.session_state.ledger.remember(LANGUAGE_KEY, LANGUAGES[choice])


def render_language_switch() -> None:
    ss = st.session_state
    # Follow the saved choice, also when it was changed another way (/amharic on Telegram, or by asking).
    ss.ui_language = next((k for k, v in LANGUAGES.items() if v == ss.lang), "English")
    _, right = st.columns([3, 1])
    right.segmented_control("Language", list(LANGUAGES), key="ui_language", on_change=_save_language,
                            label_visibility="collapsed", width="stretch",
                            help=tr("Changes this page, the check-ins and the Sunday summary (also on Telegram)."))


BACKUP_FOLDER = config.DB_PATH.parent / "backups"


def example_allowed() -> bool:
    """Example money replaces every record. Never allowed on the online database (Neon): it holds the owner's
    real records, shared with the Telegram bot, and a backup on Streamlit Cloud's disk would be lost."""
    return is_demo() or not config.DATABASE_URL


def load_example() -> None:
    """Fill the app with six weeks of made-up money, so people can see how it works."""
    ss = st.session_state
    ss.pop("confirm_example", None)
    if not example_allowed():
        return
    if not is_demo():  # your own records: keep a copy before they are replaced
        db.backup_before(ss.ledger.conn, BACKUP_FOLDER, "example")
    kept = {k: v for k, v in ss.ledger.memories().items() if k.startswith("preference:")}  # language, reminders
    seed(ss.ledger, reset=True)
    for key, value in kept.items():
        ss.ledger.remember(key, value)
    ss.chat, ss.agent, ss.last_loan = [], None, None


MAX_PASSWORD_TRIES = 5
LOCKOUT_SECONDS = 15 * 60


@st.cache_resource
def _failed_sign_ins() -> list[float]:
    """Times of recent wrong passwords, shared by every visitor of this server (a page reload doesn't reset it)."""
    return []


def sign_in_locked() -> bool:
    fails = _failed_sign_ins()
    cutoff = time.time() - LOCKOUT_SECONDS
    fails[:] = [t for t in fails if t > cutoff]
    return len(fails) >= MAX_PASSWORD_TRIES


def switch_records(owner: bool) -> None:
    """Swap between the visitor's example money and the owner's own records."""
    ss = st.session_state
    ss.owner = owner
    for name in ("ledger", "agent", "last_loan", "data_version", "confirm_example"):
        ss.pop(name, None)
    ss.chat = []
    st.rerun()


def render_owner_box() -> None:
    """On the public website: the owner types the password to open their own records (the online database)."""
    ss = st.session_state
    if ss.get("owner"):
        st.caption(":material/verified_user: " + tr("Signed in: these are your own records."))
        if st.button(tr("Sign out"), width="stretch", key="owner_out", icon=":material/logout:"):
            switch_records(owner=False)
        return
    with st.expander(tr("Owner sign-in"), icon=":material/lock:"):
        with st.form("owner_form", border=False, clear_on_submit=True):
            password = st.text_input(tr("Password"), type="password")
            if st.form_submit_button(tr("Open my records"), width="stretch"):
                if sign_in_locked():
                    st.error(tr("Too many tries. Close the page and try again later."))
                elif hmac.compare_digest(password.encode(), config.OWNER_PASSWORD.encode()):
                    switch_records(owner=True)
                else:
                    _failed_sign_ins().append(time.time())
                    st.error(tr("That password isn't right."))


def ask_before_example() -> None:
    """Example money replaces everything. If there are records you added yourself, ask first."""
    ss = st.session_state
    if is_demo() or ss.ledger.real_record_count() == 0:
        load_example()
    else:
        ss.confirm_example = True


def render_sidebar() -> None:
    ss = st.session_state
    with st.sidebar:
        st.subheader(":material/receipt_long: " + tr("Add a receipt"))
        upload = st.file_uploader(tr("Take or choose a photo of a receipt"), type=["png", "jpg", "jpeg", "webp"],
                                  key=f"receipt_{ss.upload_key}")
        if upload is not None:
            st.image(upload, width=160)
            note = st.text_input(tr("Anything to add? (optional)"), placeholder=tr("e.g. work lunch"),
                                 key=f"note_{ss.upload_key}")
            if st.button(tr("Read this receipt"), type="primary", width="stretch", icon=":material/document_scanner:"):
                data, media_type = upload.getvalue(), upload.type
                ss.upload_key += 1
                run_agent(tr("Here's a receipt") + (f" ({note})" if note else ""),
                          lambda a: a.send_receipt_bytes(data, media_type, note), image=data)

        st.subheader(":material/sms: " + tr("Paste a bank message"))
        # Not disabled while empty: the box only reports its text when it loses focus, so a disabled button
        # stayed grey after a paste and the first click did nothing. The key changes after a message is added,
        # which empties the box, so the same SMS isn't added twice by accident.
        sms = st.text_area(tr("Copy a text message from your bank or telebirr and paste it here"), height=96,
                           placeholder="Your account 1000123456789 was debited ETB 80.00 at ...",
                           key=f"sms_{ss.get('sms_key', 0)}")
        if st.button(tr("Add from this message"), width="stretch"):
            if sms.strip():
                ss.sms_key = ss.get("sms_key", 0) + 1
                run_agent(tr("Here's a message from my bank"), lambda a: a.send_sms(sms))
            else:
                st.caption(tr("Paste the message in the box first."))

        st.divider()
        st.subheader(":material/forum: " + tr("Quick check-ins"))
        if st.button(tr("How am I doing today?"), width="stretch", icon=":material/today:"):
            run_agent(tr("How am I doing today?"), lambda a: a.daily_check())
        if st.button(tr("Sum up my week"), width="stretch", icon=":material/date_range:"):
            run_agent(tr("Sum up my week"), lambda a: a.weekly_summary())

        st.divider()
        render_memory()

        st.divider()
        if example_allowed():
            st.button(tr("Try with example money"), width="stretch", icon=":material/auto_awesome:",
                      on_click=ask_before_example, key="example_from_sidebar",
                      help=tr("Fills the app with about six weeks of made-up spending, a monthly salary and budgets. "
                              "It replaces what's there now."))
        if ss.get("confirm_example") and example_allowed():
            st.warning(tr("This replaces all {n} of your own records with made-up ones. A copy is saved first "
                          "in data/backups.", n=ss.ledger.real_record_count()))
            yes, no = st.columns(2)
            yes.button(tr("Replace"), type="primary", width="stretch", on_click=load_example, key="example_yes")
            no.button(tr("Cancel"), width="stretch", key="example_no", on_click=lambda: ss.pop("confirm_example", None))
        if config.DEMO_MODE and config.DATABASE_URL and config.OWNER_PASSWORD:
            render_owner_box()
        if config.PROVIDER == "gemini":
            render_key_box()
        st.caption(":material/lock: " + tr("Your account numbers are hidden before anything is sent to the AI, "
                                           "and the assistant can never move money."))


def trace_line(t: dict) -> str:
    """e.g. "Answered in 1.8 seconds". The technical details (model calls, tokens) are in
    `python -m money_agent stats`, not on the page."""
    return tr("Answered in {s} seconds", s=f"{t['seconds']:.1f}")


def _amount(value) -> str:
    return f"{value:,.0f}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)


# What each tool did, in words anyone can follow. Shown under a reply as "What I did".
DID = {
    "add_expense": lambda a: tr("Saved {amount} birr under {category}", amount=_amount(a.get("amount")),
                                category=cat_name(a["category"]) if a.get("category") else tr("spending")),
    "update_expense": lambda a: tr("Corrected a saved payment"),
    "delete_expense": lambda a: tr("Asked you before deleting a payment"),
    "list_expenses": lambda a: tr("Looked at your recent payments"),
    "get_spending": lambda a: tr("Added up your spending"),
    "add_income": lambda a: tr("Saved {amount} birr as money in", amount=_amount(a.get("amount"))),
    "delete_income": lambda a: tr("Asked you before deleting money in"),
    "get_cash_flow": lambda a: tr("Checked your money in and what's left"),
    "set_budget": lambda a: tr("Set the {category} budget to {amount} birr", category=cat_name(a.get("category", "")),
                               amount=_amount(a.get("monthly_limit"))),
    "check_budgets": lambda a: tr("Checked your budgets"),
    "forecast_month": lambda a: tr("Worked out where this month is heading"),
    "check_loan_readiness": lambda a: tr("Ran the loan check"),
    "search_guides": lambda a: tr("Looked it up in the money guides"),
    "remember": lambda a: tr("Remembered this for next time"),
}


def did_line(name: str, args: dict, is_error: bool) -> str:
    try:
        text = DID[name](args)
    except Exception:  # an unexpected argument shape: still say something sensible
        text = name.replace("_", " ").capitalize()
    if not is_error:
        return f":material/check: {text}"
    if amharic():
        return ":material/warning: " + tr("{what}: I tried, but something was missing", what=text)
    return f":material/warning: Tried to {text[0].lower() + text[1:]}, but something was missing"


# Settings saved in memory, shown in words (and translated) instead of "language: Amharic".
PREFERENCES = {"preference:language": "Language", "preference:reminders": "Evening and Sunday messages"}
PREFERENCE_VALUES = {"amharic": "Amharic", "english": "English", "on": "On", "off": "Off"}


def render_memory() -> None:
    """What the agent has learned about you. It goes into every conversation, so you can remove it."""
    ledger: Ledger = st.session_state.ledger
    st.subheader(":material/psychology: " + tr("Things I remember"))
    memories = ledger.memories()
    if not memories:
        st.caption(tr("Nothing yet. If you correct me (\"That was a work lunch\"), I'll remember it for next time."))
    for i, (key, value) in enumerate(memories.items()):
        text, button = st.columns([5, 2], vertical_alignment="center")
        name = key.split(":", 1)[-1].strip()  # "merchant:Habesha Restaurant" -> "Habesha Restaurant"
        if key in PREFERENCES:
            name = tr(PREFERENCES[key])
            value = tr(PREFERENCE_VALUES.get(value.strip().lower(), value))
        text.caption(f"**{name}**: {value}")
        if button.button(tr("Forget"), key=f"forget_{i}"):
            ledger.forget(key)
            st.rerun()


AVATARS = {"assistant": ":material/savings:", "user": ":material/person:"}


def render_chat() -> None:
    ss = st.session_state
    st.markdown(f'<div class="section-title">💬 {tr("Chat with your assistant")}</div>'
                f'<div class="section-sub">{tr("Write the way you talk. It saves, checks and explains for you.")}</div>',
                unsafe_allow_html=True)
    box = st.container(height=560, border=True, key="chat_box")
    with box:
        if not ss.chat:
            with st.chat_message("assistant", avatar=AVATARS["assistant"]):
                name = BRAND.assistant_name if BRAND.white_label else tr("your money assistant")
                st.markdown(tr("Hi! 👋 I'm {name}. Just tell me about your money in your own words:\n\n"
                               "- *Paid 200 for a taxi*\n- *Got my salary, 35,000*\n"
                               "- *How much did I spend on food this month?*\n\n"
                               "You can also add a receipt photo or paste a message from your bank, from the menu "
                               "on the left (on a phone, tap **»** at the top left to open it).", name=name))
        for msg in ss.chat:
            with st.chat_message(msg["role"], avatar=AVATARS.get(msg["role"])):
                if msg.get("image"):
                    st.image(msg["image"], width=180)
                st.write(msg["text"])
                actions = msg.get("actions") or []
                if actions:
                    n = len(actions)
                    with st.expander(tr("What I did ({n} step)", n=n) if n == 1 else tr("What I did ({n} steps)", n=n)):
                        for name, args, is_error in actions:
                            st.markdown(did_line(name, args, is_error))
                if msg.get("trace"):
                    st.caption(trace_line(msg["trace"]))
        if ss.agent is not None and ss.agent.pending:  # human in the loop: the agent asked, you decide
            with st.container(border=True):
                st.markdown("**:material/front_hand: " + tr("Please confirm before I do this") + "**")
                for action in ss.agent.pending:
                    st.write(ui_text.approval_text(action["summary"], ss.lang))
                approve, cancel = st.columns(2)
                if approve.button(tr("Approve"), type="primary", width="stretch"):
                    resolve_pending(True)
                if cancel.button(tr("Cancel"), width="stretch"):
                    resolve_pending(False)
    for row, chips in enumerate(quick_questions()):  # two rows of chips; each row wraps on narrow screens
        key = f"quick_pick_{ss.lang}_{row}"
        st.pills(tr("Try asking"), list(chips), key=key, on_change=_queue_quick_question,
                 args=(key,), label_visibility="collapsed")
    if prompt := st.chat_input(tr("Type here, e.g. Paid 200 for a taxi")):
        run_agent(prompt, lambda a: a.ask(prompt))
    if queued := ss.pop("queued_question", None):
        run_agent(queued, lambda a: a.ask(queued))


QUICK_QUESTIONS = [  # chip label -> the question sent to the agent
    {"Where did my money go?": "Where did my money go this month?",
     "Am I on budget?": "Am I on track with my budgets this month?"},
    {"Emergency fund tips": "How can I build an emergency fund with what I earn and spend?",
     "How does equb work?": "How does an equb work?",
     "Is my data private?": "Is my data private?"},
]


def quick_questions() -> list[dict]:
    return ui_text.QUICK_QUESTIONS_AM if amharic() else QUICK_QUESTIONS


def _queue_quick_question(key: str) -> None:
    """A chip was tapped: ask its question once, then clear the chip so it can be tapped again."""
    ss = st.session_state
    label = ss.get(key)
    if label:
        ss.queued_question = next(row[label] for row in QUICK_QUESTIONS + ui_text.QUICK_QUESTIONS_AM if label in row)
    ss[key] = None


def _meter(b: dict) -> str:
    fill, icon, label = STATUS[b["status"]]
    label = tr(label)
    track = f"color-mix(in srgb, {fill} 20%, transparent)"  # a tint of the fill, on any background
    pct = min(100, b["used_pct"])
    foot = (tr("Nothing spent yet") if not b["month_spent_in_category"] else
            tr("{pct}% used · heading for {total} birr", pct=b["used_pct"], total=f"{b['projected_month_total']:,.0f}"))
    tip = tr("{category}: {spent} of {limit} birr used. At this rate: about {total} birr by the end of the month.",
             category=cat_name(b["category"]), spent=f"{b['month_spent_in_category']:,.0f}",
             limit=f"{b['monthly_limit']:,.0f}", total=f"{b['projected_month_total']:,.0f}")
    return f"""
<div class="meter-row" title="{html.escape(tip)}">
  <div class="meter-head"><b>{html.escape(with_emoji(b['category']))}</b>
    <span>{b['month_spent_in_category']:,.0f} / {b['monthly_limit']:,.0f} {tr("birr")}</span></div>
  <div class="meter-track" style="background:{track}"><div class="meter-fill" style="width:{pct}%;background:{fill}"></div></div>
  <div class="meter-foot"><span class="status-badge"><span class="status-dot" style="background:{fill}">{icon}</span>{label}</span>
    <span>{foot}</span></div>
</div>"""


VERDICT = {  # same rule as budgets: an icon and a word, never color alone
    "low_risk": ("#2E58CC", "✓", "Low risk"),
    "medium_risk": ("#E8A10E", "!", "Medium risk"),
    "high_risk": ("#D03B3B", "✕", "High risk"),
    "not_affordable": ("#D03B3B", "✕", "Not affordable"),
}
HELPS, HURTS = "#2E58CC", "#D03B3B"


def _words(key: str) -> str:
    return key.replace("_", " ").replace(" pct", "%").capitalize()


FACTOR_NAMES = {  # the scorecard's questions, in everyday words
    "checking_account": "Bank balance", "credit_history": "Past loans", "purpose": "What the loan is for",
    "savings": "Savings", "employment": "Time in your job", "guarantor": "Someone backing you",
    "property": "Things you own", "other_loans": "Other repayments", "housing": "Your home",
    "loans_at_this_bank": "Loans with this lender", "job": "Kind of work", "loan_length": "How long the loan is",
    "repayment_burden": "Monthly payment vs. spare money",
}


def _factor(key: str) -> str:
    return tr(FACTOR_NAMES[key]) if key in FACTOR_NAMES else _words(key)


def _answer(level: str) -> str:
    return ui_text.ANSWERS_AM.get(level, _words(level)) if amharic() else _words(level)


def _factor_row(f: dict, widest: int) -> str:
    """One diverging bar: points that help grow right of the centre line, points that hurt grow left."""
    half = 50 * abs(f["points"]) / widest
    side = "left:50%;border-radius:0 4px 4px 0" if f["points"] >= 0 else "right:50%;border-radius:4px 0 0 4px"
    color = HELPS if f["points"] >= 0 else HURTS
    points = tr("{n} points", n=f"{f['points']:+d}")
    tip = f"{_factor(f['factor'])}: {_answer(f['answer'])}, {points}"
    return (f'<div class="factor" title="{html.escape(tip)}"><div class="factor-label">{html.escape(_factor(f["factor"]))}'
            f'<small>{html.escape(_answer(f["answer"]))}</small></div>'
            f'<div class="factor-track"><div class="factor-bar" style="{side};width:{half:.1f}%;background:{color}"></div></div>'
            f'<div class="factor-value">{f["points"]:+d}</div></div>')


def render_loan_check(loan: dict) -> None:
    """The scorecard's verdict and exactly why: the explainable-AI part of the demo."""
    color, icon, label = VERDICT[loan["verdict"]]
    with st.container(border=True):
        st.markdown(tr("**Can I afford it?** {amount} birr, paid back over {months} months",
                       amount=f"{loan['loan_amount']:,}", months=loan["months"]))
        st.markdown(f'<span class="status-badge"><span class="status-dot" style="background:{color}">{icon}</span>'
                    f'{tr(label)}</span>', unsafe_allow_html=True)
        share = loan["repayment_share_of_money_left_pct"]
        tiles = [(tr("Chance of paying it back"), f"{loan['chance_of_repaying_pct']}%"),
                 (tr("Monthly payment (birr)"), f"{loan['monthly_repayment']:,}"),
                 (tr("Of your spare money"), f"{share}%" if share is not None else "—"),
                 (tr("Score (average: 500)"), str(loan["score"]))]
        st.markdown('<div class="tiles">' + "".join(
            f'<div class="tile" title="{t}"><div class="tile-label">{t}</div><div class="tile-value">{v}</div></div>'
            for t, v in tiles) + "</div>", unsafe_allow_html=True)
        for rule in loan["rules_failed"]:
            st.caption(f":material/info: {ui_text.rule_text(rule, st.session_state.lang)}")
        if loan["factors"]:
            st.markdown(tr("**Why?** What helped and what held it back"))
            widest = max(abs(f["points"]) for f in loan["factors"]) or 1
            st.markdown("".join(_factor_row(f, widest) for f in loan["factors"]), unsafe_allow_html=True)
            st.caption(f'<span style="color:{HELPS}">■</span> {tr("helps")}  '
                       f'<span style="color:{HURTS}">■</span> {tr("hurts")}. '
                       + tr("Each bar shows exactly how many points that answer added or took away."),
                       unsafe_allow_html=True)
            with st.expander(tr("Show as a list")):
                st.dataframe([{tr("About"): _factor(f["factor"]), tr("Your answer"): _answer(f["answer"]),
                               tr("Points"): f["points"]} for f in loan["factors"]], hide_index=True, width="stretch")
        for option in loan["what_would_help"]:
            verdict = tr(VERDICT[option["verdict"]][2])
            st.caption(":material/lightbulb: " + tr(
                "What would help: {amount} birr over {months} months would be {verdict}, a {pct}% chance of "
                "paying it back.", amount=f"{option['loan_amount']:,}", months=option["months"],
                verdict=verdict if amharic() else verdict.lower(), pct=option["chance_of_repaying_pct"]))
        st.caption(tr("This is a learning tool built from old example loans, not a bank's decision.")
                   + " [" + tr("How this check works") + "](https://github.com/ruth22soft/financial-assistant-AI/"
                   "blob/main/docs/model_card.md)")


SERIES = "#257de0"  # one blue for every spending chart: one series, so no legend is needed
SOURCES = {"chat": "💬 Chat", "telegram": "📱 Telegram", "sms": "✉️ Bank SMS", "receipt": "🧾 Receipt",
           "seed": "🧪 Example"}
PERIODS = {"This week": "this_week", "This month": "this_month", "Last month": "last_month",
           "Last 30 days": "last_30_days"}


def _birr(x: float) -> str:
    return tr("{amount} birr", amount=f"{x:,.0f}")


def _spent_by_same_day_last_month(ledger: Ledger) -> float:
    """Last month's spending from its 1st up to today's day number, for a fair comparison."""
    today = ledger.today
    last_end = today.replace(day=1) - timedelta(days=1)
    upto = last_end.replace(day=min(today.day, last_end.day))
    row = ledger.conn.execute("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE spent_on BETWEEN ? AND ?",
                              (last_end.replace(day=1).isoformat(), upto.isoformat())).fetchone()
    return row[0]


def _headline(flow: dict, budgets: dict) -> tuple[str, str]:
    """How the month is going, in one or two plain sentences, and its mood: good, careful or over."""
    over = [cat_name(b["category"]) for b in budgets["budgets"] if b["status"] == "over"]
    watch = [b for b in budgets["budgets"] if b["status"] == "watch"]
    left = tr("You have **{amount}** left this month.", amount=_birr(flow["left"])) if flow["money_in"] else ""
    if over:
        mood = "over"
        cats = tr(" and ").join(over)
        state = (tr("**{cats}** has gone over budget.", cats=cats) if len(over) == 1
                 else tr("**{cats}** have gone over budget.", cats=cats))
    elif watch:
        b = watch[0]
        mood = "careful"
        state = tr("Careful with **{category}**: at this rate it will reach {total}, more than your {limit} budget.",
                   category=cat_name(b["category"]), total=_birr(b["projected_month_total"]),
                   limit=_birr(b["monthly_limit"]))
    elif budgets["budgets"]:
        mood, state = "good", tr("Every budget is on track. Nice work!")
    else:
        mood, state = "good", tr("Set a budget and I'll warn you before you overspend.")
    return f"{left} {state}".strip(), mood


MOODS = {"good": ":material/sentiment_satisfied:", "careful": ":material/visibility:", "over": ":material/priority_high:"}


def _has_last_month_from_the_start(ledger: Ledger) -> bool:
    """Only compare with last month when records go back to its first days; otherwise the
    comparison is unfair (sample data, or someone who started using the app mid-month)."""
    first = ledger.conn.execute("SELECT MIN(spent_on) FROM expenses").fetchone()[0]
    last_start = (ledger.today.replace(day=1) - timedelta(days=1)).replace(day=1)
    return bool(first) and date.fromisoformat(first) <= last_start  # rent on the 1st must be in it


def _bar_chart(rows: list[dict], x: str, y: str, x_title: str, tooltip: list, horizontal: bool = False,
               height: int = 260) -> alt.Chart:
    data = alt.Data(values=rows)
    if horizontal:
        top = max((r[x] for r in rows), default=0) * 1.18  # room for the value labels at the bar ends
        bars = alt.Chart(data).mark_bar(color=SERIES, cornerRadiusEnd=4, size=20).encode(
            y=alt.Y(f"{y}:N", sort="-x", title=None, axis=alt.Axis(labelLimit=170, labelOverlap=False)),
            x=alt.X(f"{x}:Q", title=x_title, scale=alt.Scale(domain=[0, top], nice=False),
                    axis=alt.Axis(grid=False, format=",.0f", tickCount=4)),
            tooltip=tooltip)
        labels = bars.mark_text(align="left", dx=4).encode(
            text=alt.Text(f"{x}:Q", format=",.0f"))
        return (bars + labels).properties(height=max(120, 36 * len(rows)))
    return alt.Chart(data).mark_bar(color=SERIES, cornerRadiusEnd=3).encode(
        x=alt.X(f"{x}:O", title=None, sort=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        y=alt.Y(f"{y}:Q", title=x_title, axis=alt.Axis(format=",.0f", tickCount=4)),
        tooltip=tooltip).properties(height=height)


def _stat(icon: str, tint: str, label: str, amount: float, note: str = "", tip: str = "",
          value_color: str | None = None) -> str:
    """One money card: a coloured icon, what it is, the amount in birr, and a short note."""
    style = f' style="color:{value_color}"' if value_color else ""
    return (f'<div class="stat" title="{html.escape(tip)}">'
            f'<div class="stat-icon" style="background:color-mix(in srgb, {tint} 17%, transparent)">{icon}</div>'
            f'<div class="stat-body"><div class="stat-label">{label}</div>'
            f'<div class="stat-value"{style}>{amount:,.0f}<small>{tr("birr")}</small></div>'
            f'<div class="stat-note">{note}</div></div></div>')


GOOD, CAREFUL, OVER = "#1F9D63", "#E8A10E", "#D03B3B"


def _pace(flow: dict, budgets: dict) -> str:
    """How much of this month's money is used, next to how much of the month has gone."""
    used = round(100 * flow["money_out"] / flow["money_in"])
    gone = round(100 * budgets["day_of_month"] / budgets["days_in_month"])
    if used > 100:
        color, words = OVER, tr("You've spent more than came in this month.")
    elif used > gone + 5:
        color, words = CAREFUL, tr("A little fast: your money is going quicker than the month.")
    else:
        color, words = GOOD, tr("Good pace: your money is lasting as long as the month.")
    return (f'<div class="pace"><div class="pace-head"><b>{tr("You\'ve used {pct}% of this month\'s money", pct=used)}</b>'
            f'<span>{tr("{pct}% of the month has gone", pct=gone)}</span></div>'
            f'<div class="pace-track"><div class="pace-fill" style="width:{min(used, 100)}%;background:{color}"></div>'
            f'<div class="pace-today" style="left:calc({gone}% - 1px)" title="{tr("Today")}"></div></div>'
            f'<div class="pace-foot">{words} {tr("The line marks today.")}</div></div>')


def _daily_chart(days: list[dict], today_label: str) -> alt.Chart:
    """Bars for each day, today's in green, and a dashed line at the daily average."""
    data = alt.Data(values=[dict(d, when="Today" if d["label"] == today_label else "Earlier") for d in days])
    spent_days = [d["total"] for d in days if d["total"]]
    average = sum(spent_days) / len(spent_days) if spent_days else 0
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("label:O", title=None, sort=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        y=alt.Y("total:Q", title=tr("Birr"), axis=alt.Axis(format=",.0f", tickCount=4)),
        color=alt.Color("when:N", scale=alt.Scale(domain=["Earlier", "Today"], range=[SERIES, GOOD]), legend=None),
        tooltip=[alt.Tooltip("date:N", title=tr("Day")), alt.Tooltip("total:Q", title=tr("Spent"), format=",.0f")])
    if not average:
        return bars.properties(height=240)
    line = alt.Chart(alt.Data(values=[{"avg": average}])).mark_rule(color=CAREFUL, strokeDash=[5, 4], size=2).encode(
        y="avg:Q", tooltip=[alt.Tooltip("avg:Q", title=tr("Average on days you spent"), format=",.0f")])
    return (bars + line).properties(height=240)


def render_overview(ledger: Ledger, budgets: dict) -> None:
    flow = ledger.get_cash_flow("this_month")
    month = ledger.get_spending("this_month")
    forecast = ledger.forecast_month()
    text, mood = _headline(flow, budgets)
    with st.container(key=f"headline_{mood}"):  # styled by its key in the CSS at the top
        st.markdown(f"{MOODS[mood]} {text}")

    if _has_last_month_from_the_start(ledger):
        last = _spent_by_same_day_last_month(ledger)
        diff = month["total"] - last
        spent_note = (tr("{arrow} more than last month by now", arrow=f'<b style="color:{OVER}">▲ {diff:,.0f}</b>')
                      if diff > 0 else
                      tr("{arrow} less than last month by now", arrow=f'<b style="color:{GOOD}">▼ {-diff:,.0f}</b>'))
        spent_tip = tr("Last month by the same day: {amount}", amount=_birr(last))
    else:
        spent_note, spent_tip = tr("this month so far"), tr("Spent this month so far")
    left = flow["left"]
    cards = [
        _stat("💰", GOOD, tr("Money in"), flow["money_in"], tr("received this month"),
              tr("Money you received this month")),
        _stat("🧾", "#2E58CC", tr("Spent"), month["total"], spent_note, spent_tip),
        _stat("👛", GOOD if left >= 0 else OVER, tr("Left"), left,
              tr("money in, minus spending") if left >= 0 else tr("more spent than came in"),
              tr("Money in, minus what you spent"), value_color=None if left >= 0 else OVER),
        _stat("📅", "#7A5AF8", tr("By month end"), forecast["projected_month_total"],
              tr("spent if you keep this pace · {days} days to go", days=forecast["days_left"]),
              tr("What you'll have spent by the end of the month if you keep going like this")),
    ]
    st.markdown(f'<div class="stats">{"".join(cards)}</div>', unsafe_allow_html=True)
    if flow["money_in"]:
        st.markdown(_pace(flow, budgets), unsafe_allow_html=True)

    # Insights about everyday spending: fixed bills like rent are known in advance, so they're left out.
    everyday = [e for e in ledger.expenses_in("this_month") if e["category"] not in config.FIXED_CATEGORIES]
    if everyday:
        total = sum(e["amount"] for e in everyday)
        by_cat, by_shop = {}, {}
        for e in everyday:
            by_cat[e["category"]] = by_cat.get(e["category"], 0) + e["amount"]
            if e["merchant"]:
                by_shop[e["merchant"]] = by_shop.get(e["merchant"], 0) + e["amount"]
        top_cat = max(by_cat, key=by_cat.get)
        biggest = max(everyday, key=lambda e: e["amount"])
        cards = [(CATEGORY_EMOJI.get(top_cat, "📦"), tr("Where most of it goes"), cat_name(top_cat),
                  tr("{amount} · {pct}% of everyday spending", amount=_birr(by_cat[top_cat]),
                     pct=round(100 * by_cat[top_cat] / total)))]
        if by_shop:
            shop = max(by_shop, key=by_shop.get)
            cards.append(("📍", tr("Favourite place"), shop, tr("{amount} this month", amount=_birr(by_shop[shop]))))
        cards.append(("🏷️", tr("Biggest single buy"), _birr(biggest["amount"]),
                      f"{biggest['merchant'] or cat_name(biggest['category'])}, "
                      f"{day_text(date.fromisoformat(biggest['spent_on']))}"))
        st.markdown('<div class="insights">' + "".join(
            f'<div class="insight"><div class="insight-emoji">{emoji}</div><div class="insight-label">{label}</div>'
            f'<div class="insight-value">{html.escape(value)}</div><div class="insight-note">{html.escape(note)}</div></div>'
            for emoji, label, value, note in cards) + "</div>", unsafe_allow_html=True)

    st.markdown(f'**{tr("What you spent each day")}**')
    st.caption(tr("Rent and other fixed bills are left out, so your day-to-day habits are easy to see. "
                  "Today is green; the dashed line is your average on days you spent."))
    days = [dict(r, label=date.fromisoformat(r["day"]).strftime("%-d"),
                 date=day_text(date.fromisoformat(r["day"]), weekday=True))
            for r in ledger.daily_spending("this_month", exclude=config.FIXED_CATEGORIES)]
    st.altair_chart(_daily_chart(days, ledger.today.strftime("%-d")), width="stretch")


def render_spending(ledger: Ledger) -> None:
    key = lang_key("spend_period")
    choice = st.segmented_control("Period", list(PERIODS), default=None if key in st.session_state else "This month",
                                  key=key, format_func=tr, label_visibility="collapsed") or "This month"
    data = ledger.get_spending(PERIODS[choice])
    if not data["by_category"]:
        st.caption(tr("No spending recorded for {period}.", period=tr(choice) if amharic() else choice.lower()))
        return
    st.markdown(tr("**{amount}** spent, over {n} payments", amount=_birr(data["total"]), n=data["number_of_expenses"]))
    rows = [dict(r, share=round(100 * r["total"] / data["total"]), category=with_emoji(r["category"]))
            for r in data["by_category"]]
    st.altair_chart(_bar_chart(rows, "total", "category", tr("Birr"),
                               [alt.Tooltip("category:N", title=tr("Category")),
                                alt.Tooltip("total:Q", title=tr("Spent"), format=",.0f"),
                                alt.Tooltip("share:Q", title=tr("% of total")),
                                alt.Tooltip("count:Q", title=tr("Purchases"))], horizontal=True),
                    width="stretch")
    if data["top_merchants"]:
        st.markdown(f'**{tr("The places you spent the most")}**')
        st.markdown('<div class="places">' + "".join(
            f'<div class="place"><span class="place-rank">{i}</span>'
            f'<span class="place-name">{html.escape(m["merchant"])}</span>'
            f'<span class="place-amount">{_birr(m["total"])}</span></div>'
            for i, m in enumerate(data["top_merchants"], 1)) + "</div>", unsafe_allow_html=True)


def render_budgets(ledger: Ledger, budgets: dict) -> None:
    if budgets["budgets"]:
        order = {"over": 0, "watch": 1, "ok": 2}
        rows = sorted(budgets["budgets"], key=lambda b: (order[b["status"]], -b["used_pct"]))
        st.markdown("".join(_meter(b) for b in rows), unsafe_allow_html=True)
    else:
        st.caption(tr("No budgets yet. Set one below, or just tell the assistant: “Set my food budget to 3,600”."))
    with st.form("budget_form", border=True):
        st.markdown("**:material/edit: " + tr("Set or change a budget") + "**")
        cat_col, amount_col = st.columns([3, 2])
        category = cat_col.selectbox(tr("Category"), ledger.categories(), format_func=with_emoji)
        limit = amount_col.number_input(tr("Monthly limit (birr)"), min_value=0, step=100, value=None,
                                        placeholder=tr("e.g. 3,000"))
        if st.form_submit_button(tr("Save budget"), type="primary"):
            if limit:
                ledger.set_budget(category, limit)
                st.toast(tr("{category} budget set to {amount}", category=cat_name(category), amount=_birr(limit)),
                         icon=":material/check:")
                st.rerun()
            else:
                st.warning(tr("Enter a monthly limit above 0."))
    render_own_categories(ledger)


def render_own_categories(ledger: Ledger) -> None:
    """Let people add the kinds of spending that matter to them (church, school fees, a car ...)."""
    own = ledger.own_categories()
    with st.expander(":material/sell: " + tr("Your own categories"), expanded=False):
        st.caption(tr("Add a category the list doesn't have. The assistant will use it straight away."))
        with st.form("category_form", border=False, clear_on_submit=True):
            name_col, button_col = st.columns([3, 1], vertical_alignment="bottom")
            name = name_col.text_input(tr("New category"), placeholder=tr("e.g. Church & Charity"), max_chars=30)
            if button_col.form_submit_button(tr("Add"), type="primary", use_container_width=True):
                try:
                    added = ledger.add_category(name)["added_category"]
                    st.toast(tr("Added {category}", category=added), icon=":material/check:")
                    st.rerun()
                except ToolError as exc:
                    st.warning(ui_text.category_problem(str(exc), st.session_state.get("lang", "English")))
        if not own:
            st.caption(tr("You haven't added any yet."))
        for i, category in enumerate(own):
            text, button = st.columns([5, 2], vertical_alignment="center")
            text.markdown(with_emoji(category))
            if button.button(tr("Remove"), key=f"remove_cat_{i}"):
                try:
                    ledger.remove_category(category)
                    st.toast(tr("Removed {category}", category=category), icon=":material/check:")
                    st.rerun()
                except ToolError as exc:
                    st.warning(ui_text.category_problem(str(exc), st.session_state.get("lang", "English")))


def render_transactions(ledger: Ledger) -> None:
    period_col, cat_col = st.columns([2, 3])
    key = lang_key("tx_period")
    choice = period_col.selectbox(tr("Period"), list(PERIODS), index=None if key in st.session_state else 1,
                                  key=key, format_func=tr) or "This month"
    cats = cat_col.multiselect(tr("Categories"), ledger.categories(), key=lang_key("tx_cats"), format_func=with_emoji,
                               placeholder=tr("All categories"))
    search = st.text_input(tr("Search"), key="tx_search", placeholder=tr("Search a shop or note, e.g. Tomoca"),
                           label_visibility="collapsed")
    rows = ledger.expenses_in(PERIODS[choice])
    if cats:
        rows = [r for r in rows if r["category"] in cats]
    if search.strip():
        q = search.strip().lower()
        rows = [r for r in rows if q in (r["merchant"] or "").lower() or q in (r["note"] or "").lower()]
    col = {name: tr(name) for name in ("Date", "Where", "Birr", "Category", "Added from", "Note")}
    table = [{col["Date"]: day_text(date.fromisoformat(r["spent_on"])), col["Where"]: r["merchant"] or "",
              col["Birr"]: r["amount"], col["Category"]: with_emoji(r["category"]),  # amount early: seen on a phone
              col["Added from"]: tr(SOURCES.get(r["source"], r["source"])),
              col["Note"]: r["note"] or ""}
             for r in rows]
    st.caption(tr("{n} payments · {amount}", n=len(table), amount=_birr(sum(r["amount"] for r in rows))))
    st.dataframe(table, hide_index=True, width="stretch", height=360,
                 column_config={col["Date"]: st.column_config.TextColumn(width=90 if amharic() else 58),
                                col["Where"]: st.column_config.TextColumn(width=130),
                                col["Category"]: st.column_config.TextColumn(width="medium"),
                                col["Birr"]: st.column_config.NumberColumn(format="%,.0f", width=62),
                                col["Added from"]: st.column_config.TextColumn(width=96),
                                col["Note"]: st.column_config.TextColumn(width="small")})
    if table:  # the file keeps the English names, so it opens the same in any spreadsheet
        csv = "Date,Where,Category,Birr,Added from,Note\n" + "\n".join(
            ",".join(f'"{str(v).replace(chr(34), chr(39))}"' for v in (r["spent_on"], r["merchant"] or "",
                     r["category"], r["amount"], SOURCES.get(r["source"], r["source"]).split(" ", 1)[-1],
                     r["note"] or "")) for r in rows)
        st.download_button(tr("Download (opens in Excel)"), csv, file_name=f"expenses-{PERIODS[choice]}.csv",
                           mime="text/csv", icon=":material/download:")
    flow = ledger.get_cash_flow(PERIODS[choice])
    if flow["income_entries"]:
        st.markdown(f'**{tr("Money in")}**')
        kind = (lambda k: ui_text.INCOME_KINDS_AM.get(k, k)) if amharic() else (lambda k: k)
        st.dataframe(
            [{tr("Date"): day_text(date.fromisoformat(r["received_on"])), tr("From"): r["payer"] or "",
              tr("Type"): kind(r["kind"]), tr("Birr"): r["amount"]} for r in flow["income_entries"]],
            hide_index=True, width="stretch",
            column_config={tr("Birr"): st.column_config.NumberColumn(format="%,.0f")})


def render_getting_started() -> None:
    steps = [(tr("Tell me what you spend"),
              tr("Type it in the chat, the way you'd text a friend: “Paid 200 for a taxi”.")),
             (tr("Snap a receipt or paste a bank message"),
              tr("From the menu on the left. On a phone, tap » at the top left to open it.")),
             (tr("Set a budget"), tr("Say “Set my food budget to 3,000” and I'll warn you before you overspend."))]
    st.markdown(f'<div class="start"><h3>{tr("Let\'s get started 👋")}</h3>'
                f'<span>{tr("Nothing here yet. Here\'s how it works:")}</span>' + "".join(
                    f'<div class="start-step"><div class="start-num">{i}</div><div><b>{t}</b><span>{d}</span></div></div>'
                    for i, (t, d) in enumerate(steps, 1)) + "</div>", unsafe_allow_html=True)
    if example_allowed():
        st.write("")
        st.button(tr("Just looking? See it with example money"), type="primary", icon=":material/auto_awesome:",
                  on_click=load_example, width="stretch", key="example_from_start")


TABS = [":material/space_dashboard: Overview", ":material/donut_large: Spending",
        ":material/savings: Budgets", ":material/receipt_long: History", ":material/account_balance: Loan check"]


def tab_names(lang: str) -> list[str]:
    icon_and_name = (name.split(": ", 1) for name in TABS)
    return [f"{icon}: {ui_text.translate(name, lang)}" for icon, name in icon_and_name]


def render_dashboard() -> None:
    ss = st.session_state
    ledger: Ledger = ss.ledger
    budgets = ledger.check_budgets()
    days_to_go = budgets["days_in_month"] - budgets["day_of_month"]
    today = ledger.today
    month = f"{ui_text.MONTHS_AM[today.month - 1]} {today.year}" if amharic() else budgets["month"]
    st.markdown(f'<div class="section-title">📅 {html.escape(month)}</div>'
                f'<div class="section-sub">{tr("Day {day} of {days} · {left} days to go", day=budgets["day_of_month"], days=budgets["days_in_month"], left=days_to_go)}</div>',
                unsafe_allow_html=True)
    if ledger.get_spending("this_month")["number_of_expenses"] == 0 and not budgets["budgets"] \
            and not ledger.expenses_in("last_30_days"):
        render_getting_started()
        return
    loan = ss.get("last_loan")
    all_names = tab_names(ss.lang)
    names = all_names if loan else all_names[:4]
    for other in ("English", "Amharic"):  # the language changed: stay on the same tab
        if ss.get("dash_tab") in tab_names(other) and ss.get("dash_tab") not in names:
            index = tab_names(other).index(ss.dash_tab)
            ss.dash_tab = names[index] if index < len(names) else names[0]
    if ss.pop("open_loan_tab", False) and loan:
        ss.dash_tab = names[4]  # a new loan check: show it straight away
    tabs = st.tabs(names, key="dash_tab", on_change="rerun")
    with tabs[0]:
        render_overview(ledger, budgets)
    with tabs[1]:
        render_spending(ledger)
    with tabs[2]:
        render_budgets(ledger, budgets)
    with tabs[3]:
        render_transactions(ledger)
    if loan:
        with tabs[4]:
            render_loan_check(loan)


# ---------------------------------------------------------------- page
init_state()
_saved_language = st.session_state.ledger.memories().get(LANGUAGE_KEY, "English").strip().capitalize()
st.session_state.lang = "Amharic" if _saved_language == "Amharic" else "English"
_hour = config.now().hour
_greeting = tr("Good morning") if _hour < 12 else tr("Good afternoon") if _hour < 18 else tr("Good evening")
if BRAND.white_label:  # the partner's colours on the banner and the main buttons
    st.markdown(f"<style>.hero {{ background: linear-gradient(115deg, {', '.join(BRAND.gradient)}); }} "
                f'.stButton button[kind="primary"], .stFormSubmitButton button {{ background: {BRAND.accent}; '
                f"border-color: {BRAND.accent}; }} .start-num, .place-rank {{ background: {BRAND.accent}; }}</style>",
                unsafe_allow_html=True)
render_language_switch()
# A partner's own title and tagline are shown as written; ours are translated.
_title = BRAND.app_title if BRAND.white_label else tr(BRAND.app_title)
_tagline = BRAND.tagline if BRAND.white_label else tr(BRAND.tagline)
st.markdown(f'<div class="hero"><div class="hero-hi">{_greeting} 👋</div>'
            f'<h1>{BRAND.logo} {html.escape(_title)}</h1>'
            f'<p>{html.escape(_tagline)}</p>'
            f'<div class="hero-chips"><span class="hero-chip">🔒 {tr("Account numbers hidden")}</span>'
            f'<span class="hero-chip">🙋 {tr("Asks before deleting")}</span>'
            f'<span class="hero-chip">📚 {tr("Advice from trusted guides")}</span>'
            f'<span class="hero-chip">🛡️ {tr("Can never move your money")}</span></div></div>',
            unsafe_allow_html=True)
if BRAND.white_label:
    st.caption(tr("Offered by {partner} · powered by Money Assistant", partner=BRAND.partner))
if is_demo():
    st.info(tr("You're trying the demo with **example money**. It resets when you close this page, so please don't "
               "type real bank details."), icon=":material/science:")
render_sidebar()
left, right = st.columns([10, 11], gap="large")
with left:
    render_chat()
with right:
    render_dashboard()


# ---------------------------------------------------------------- live updates from Telegram
# The Telegram bot writes to the same database (the local file or the online one). Streamlit only redraws after a click, so without this a
# payment sent from the phone wouldn't show here until the page was touched. SQLite's data_version changes only
# when another program (the bot) writes to the file, never for this page's own writes, so the page redraws
# just when there is something new. In the demo every visitor has a private in-memory copy: nothing to watch.
LIVE_CHECK_SECONDS = 3


@st.fragment(run_every=LIVE_CHECK_SECONDS)
def follow_outside_changes() -> None:
    ss = st.session_state
    version = ss.ledger.data_version()
    if ss.setdefault("data_version", version) != version:
        ss.data_version = version
        st.rerun(scope="app")


if not is_demo():
    follow_outside_changes()
