"""Web app for the AI Financial Assistant.

Run:  streamlit run app.py
Then open the address it prints (usually http://localhost:8501).
"""
from __future__ import annotations

import html
import json
import os
from datetime import date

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

from money_agent import config, db  # noqa: E402  (must come after the secrets are loaded)
from money_agent import agent as agent_module  # noqa: E402
from money_agent.agent import MoneyAgent
from money_agent.errors import friendly_error, missing_key_message  # noqa: E402
from money_agent.seed import seed  # noqa: E402
from money_agent.tools import Ledger  # noqa: E402

st.set_page_config(page_title="Money Assistant", page_icon=":material/account_balance_wallet:", layout="wide")

STATUS = {  # fill, icon, label: a status always shows an icon and a word, never color alone
    "ok": ("#2E58CC", "✓", "On track"),
    "watch": ("#E8A10E", "!", "Watch"),
    "over": ("#D03B3B", "✕", "Over budget"),
}

st.markdown("""
<style>
  /* Colors work in the light and the dark theme: text takes the theme's own color, muted text
     and tinted backgrounds are mixed from it, so nothing here is fixed to a white page. */
  .block-container { padding-top: 2rem; }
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
  .action { font-family: ui-monospace, Menlo, monospace; font-size: 0.82rem; color: color-mix(in srgb, currentColor 72%, transparent); margin: 2px 0; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- session state
def init_state() -> None:
    ss = st.session_state
    if "ledger" not in ss:
        if config.DEMO_MODE:  # a private, throwaway database for each visitor, pre-filled
            ss.ledger = Ledger(db.connect(":memory:", check_same_thread=False))
            seed(ss.ledger)
        else:
            ss.ledger = Ledger(db.connect(config.DB_PATH, check_same_thread=False))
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
    return (f"To start, paste a free Gemini API key in the sidebar under **Your AI key**. "
            f"You can get one in a minute at {KEY_PAGE} (sign in with Google, then click Create API key).")


def _record_action(name: str, args: dict, output: str, is_error: bool) -> None:
    st.session_state.current_actions.append((name, args, is_error))
    if name == "check_loan_readiness" and not is_error:  # shown, with its explanation, on the dashboard
        st.session_state.last_loan = json.loads(output)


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
    elif config.DEMO_MODE and shared and ss.ai_requests >= config.DEMO_MAX_AI_REQUESTS:
        reply = ("You've used all the free demo requests for this session. Paste your own free Gemini key in "
                 f"the sidebar under **Your AI key** to keep going (get one at {KEY_PAGE}).")
    else:
        if shared:
            ss.ai_requests += 1
        with st.spinner("Thinking..."):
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
    result = ss.agent.resolve_pending(approved)
    ss.chat.append({"role": "assistant", "text": ("Approved. " if approved else "Cancelled, nothing changed. ") + result,
                    "actions": list(ss.current_actions)})
    st.rerun()


# ---------------------------------------------------------------- pieces of the page
def render_key_box() -> None:
    ss = st.session_state
    st.header("Your AI key")
    st.text_input("Gemini API key", type="password", key="visitor_key", placeholder="Paste your key (AIza...)",
                  help="Free from Google AI Studio. Used only in this browser tab; never saved.")
    _, source = active_key()
    if source == "visitor":
        st.caption("Using your key. It stays in this browser tab only: it isn't saved and no one else can see it.")
        if st.button("Check my key", width="stretch"):
            ss.key_check = check_key(active_key()[0])
        if ss.get("key_check"):
            ok, message = ss.key_check
            (st.success if ok else st.error)(message)
    elif source == "shared":
        left = max(0, config.DEMO_MAX_AI_REQUESTS - ss.ai_requests) if config.DEMO_MODE else None
        extra = f" ({left} requests left in this session)" if left is not None else ""
        st.caption(f"Optional: the demo's shared key is being used{extra}. Paste your own to remove the limit.")
    else:
        st.caption("Needed to chat. It's free and takes about a minute.")
    st.link_button("Get a free key", KEY_PAGE, width="stretch")


def explain(exc: Exception) -> str:
    """Plain-language error; a visitor's bad key gets advice about the sidebar, not the .env file."""
    message = friendly_error(exc) or f"Something went wrong: {exc}"
    if "API key was rejected" in message and active_key()[1] == "visitor":
        return ("Google rejected that key. Copy it again from AI Studio (it usually starts with AIza) and paste "
                "the whole key in the sidebar, with no spaces.")
    return message


def check_key(key: str) -> tuple[bool, str]:
    """Send one tiny request with the visitor's key and report whether it works."""
    try:
        agent_module.make_client(key).chat.completions.create(
            model=config.MODEL, messages=[{"role": "user", "content": "Reply with just OK."}])
        return True, "Your key works."
    except openai.OpenAIError as exc:
        return False, explain(exc)


def render_sidebar() -> None:
    ss = st.session_state
    with st.sidebar:
        if config.PROVIDER == "gemini":
            render_key_box()
            st.divider()
        st.header("Add spending")

        st.subheader("Receipt photo")
        upload = st.file_uploader("Drop a photo of a receipt", type=["png", "jpg", "jpeg", "webp"],
                                  key=f"receipt_{ss.upload_key}")
        note = st.text_input("Note (optional)", placeholder="e.g. work lunch", key=f"note_{ss.upload_key}")
        if upload is not None:
            st.image(upload, width=160)
            if st.button("Read receipt", type="primary", width="stretch"):
                data, media_type = upload.getvalue(), upload.type
                ss.upload_key += 1
                run_agent(f"Receipt photo: {upload.name}" + (f" ({note})" if note else ""),
                          lambda a: a.send_receipt_bytes(data, media_type, note), image=data)

        st.subheader("Bank SMS")
        sms = st.text_area("Paste the text of a bank SMS", height=100,
                           placeholder="Your account 1000123456789 was debited ETB 80.00 at ...")
        if st.button("Record from SMS", width="stretch", disabled=not sms.strip()):
            run_agent("Bank SMS (account numbers masked before sending)", lambda a: a.send_sms(sms))

        st.divider()
        st.header("Ask the agent")
        if st.button("Daily budget check", width="stretch"):
            run_agent("Run the daily budget check", lambda a: a.daily_check())
        if st.button("Weekly summary", width="stretch"):
            run_agent("Give me the weekly summary", lambda a: a.weekly_summary())

        st.divider()
        render_memory()

        st.divider()
        st.header("Data")
        if st.button("Load sample data", width="stretch",
                     help="Replaces everything with about six weeks of made-up spending, a monthly salary and budgets."):
            seed(ss.ledger, reset=True)
            ss.chat, ss.agent, ss.last_loan = [], None, None
            st.rerun()
        if config.DEMO_MODE:
            used = ss.ai_requests
            st.caption(f"Demo session: {used} of {config.DEMO_MAX_AI_REQUESTS} AI requests used. "
                       f"AI model: {config.MODEL}. Account numbers are masked before anything is sent to the AI.")
        else:
            st.caption(f"AI model: {config.MODEL} via {config.PROVIDER}. Data is stored on this computer in "
                       f"{config.DB_PATH.name}. Account numbers are masked before anything is sent to the AI.")


def trace_line(t: dict) -> str:
    """e.g. "2 model calls · 1.8 s · 1,930 tokens": what one reply cost."""
    parts = [f"{t['steps']} model call{'s' if t['steps'] != 1 else ''}", f"{t['seconds']:.1f} s"]
    if t.get("prompt_tokens") is not None and t.get("completion_tokens") is not None:
        parts.append(f"{t['prompt_tokens'] + t['completion_tokens']:,} tokens")
    return " · ".join(parts)


def render_memory() -> None:
    """What the agent has learned about you. It goes into every conversation, so you can remove it."""
    ledger: Ledger = st.session_state.ledger
    st.header("What I remember")
    memories = ledger.memories()
    if not memories:
        st.caption("Nothing yet. Correct a category (\"It was a work lunch\") and the agent may save a rule.")
    for i, (key, value) in enumerate(memories.items()):
        text, button = st.columns([5, 2], vertical_alignment="center")
        text.caption(f"**{key}**: {value}")
        if button.button("Forget", key=f"forget_{i}"):
            ledger.forget(key)
            st.rerun()


def render_chat() -> None:
    ss = st.session_state
    st.subheader("Chat")
    box = st.container(height=560, border=True)
    with box:
        if not ss.chat:
            with st.chat_message("assistant"):
                st.write("Hi! Tell me what you spent, drop a receipt photo in the sidebar, or ask about your "
                         "budget. For example: *Paid 200 for a taxi* or *How much did I spend on food this month?*")
        for msg in ss.chat:
            with st.chat_message(msg["role"]):
                if msg.get("image"):
                    st.image(msg["image"], width=180)
                st.write(msg["text"])
                actions = msg.get("actions") or []
                if actions:
                    with st.expander(f"Agent actions ({len(actions)})"):
                        for name, args, is_error in actions:
                            shown = ", ".join(f"{k}={v!r}" for k, v in args.items())
                            mark = "✕" if is_error else "→"
                            st.markdown(f'<div class="action">{mark} {html.escape(name)}({html.escape(shown)})</div>',
                                        unsafe_allow_html=True)
                if msg.get("trace"):
                    st.caption(trace_line(msg["trace"]))
        if ss.agent is not None and ss.agent.pending:  # human in the loop: the agent asked, you decide
            with st.container(border=True):
                st.markdown("**Waiting for your approval**")
                for action in ss.agent.pending:
                    st.write(action["summary"])
                approve, cancel = st.columns(2)
                if approve.button("Approve", type="primary", width="stretch"):
                    resolve_pending(True)
                if cancel.button("Cancel", width="stretch"):
                    resolve_pending(False)
    if prompt := st.chat_input("Paid 200 for a taxi"):
        run_agent(prompt, lambda a: a.ask(prompt))


def _meter(b: dict) -> str:
    fill, icon, label = STATUS[b["status"]]
    track = f"color-mix(in srgb, {fill} 20%, transparent)"  # a tint of the fill, on any background
    pct = min(100, b["used_pct"])
    tip = (f"{b['category']}: {b['month_spent_in_category']:,.0f} of {b['monthly_limit']:,.0f} birr used. "
           f"At this pace: {b['projected_month_total']:,.0f} birr by month end.")
    return f"""
<div class="meter-row" title="{html.escape(tip)}">
  <div class="meter-head"><b>{html.escape(b['category'])}</b>
    <span>{b['month_spent_in_category']:,.0f} / {b['monthly_limit']:,.0f} birr</span></div>
  <div class="meter-track" style="background:{track}"><div class="meter-fill" style="width:{pct}%;background:{fill}"></div></div>
  <div class="meter-foot"><span class="status-badge"><span class="status-dot" style="background:{fill}">{icon}</span>{label}</span>
    <span>{b['used_pct']}% used · pace {b['projected_month_total']:,.0f}</span></div>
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


def _factor_row(f: dict, widest: int) -> str:
    """One diverging bar: points that help grow right of the centre line, points that hurt grow left."""
    half = 50 * abs(f["points"]) / widest
    side = "left:50%;border-radius:0 4px 4px 0" if f["points"] >= 0 else "right:50%;border-radius:4px 0 0 4px"
    color = HELPS if f["points"] >= 0 else HURTS
    tip = f"{_words(f['factor'])}: {_words(f['answer'])}, {f['points']:+d} points"
    return (f'<div class="factor" title="{html.escape(tip)}"><div class="factor-label">{html.escape(_words(f["factor"]))}'
            f'<small>{html.escape(_words(f["answer"]))}</small></div>'
            f'<div class="factor-track"><div class="factor-bar" style="{side};width:{half:.1f}%;background:{color}"></div></div>'
            f'<div class="factor-value">{f["points"]:+d}</div></div>')


def render_loan_check(loan: dict) -> None:
    """The scorecard's verdict and exactly why: the explainable-AI part of the demo."""
    color, icon, label = VERDICT[loan["verdict"]]
    with st.container(border=True):
        st.markdown(f"**Loan check:** {loan['loan_amount']:,} birr over {loan['months']} months")
        st.markdown(f'<span class="status-badge"><span class="status-dot" style="background:{color}">{icon}</span>'
                    f'{label}</span>', unsafe_allow_html=True)
        share = loan["repayment_share_of_money_left_pct"]
        tiles = [("Chance of repaying", f"{loan['chance_of_repaying_pct']}%"),
                 ("Score", str(loan["score"])),
                 ("Per month (birr)", f"{loan['monthly_repayment']:,}"),
                 ("Of money left", f"{share}%" if share is not None else "—")]
        st.markdown('<div class="tiles">' + "".join(
            f'<div class="tile" title="{t}"><div class="tile-label">{t}</div><div class="tile-value">{v}</div></div>'
            for t, v in tiles) + "</div>", unsafe_allow_html=True)
        for rule in loan["rules_failed"]:
            st.caption(f"Rule: {rule}")
        if loan["factors"]:
            st.markdown("**Why this score** · the average applicant scores 500")
            widest = max(abs(f["points"]) for f in loan["factors"]) or 1
            st.markdown("".join(_factor_row(f, widest) for f in loan["factors"]), unsafe_allow_html=True)
            st.caption(f'<span style="color:{HELPS}">■</span> helps  <span style="color:{HURTS}">■</span> hurts. '
                       "Points are exact for this model, not an estimate.", unsafe_allow_html=True)
            with st.expander("As a table"):
                st.dataframe([{"Factor": _words(f["factor"]), "Answer": _words(f["answer"]), "Points": f["points"]}
                              for f in loan["factors"]], hide_index=True, width="stretch")
        for alt in loan["what_would_help"]:
            st.caption(f"What would help: {alt['loan_amount']:,} birr over {alt['months']} months "
                       f"→ {VERDICT[alt['verdict']][2].lower()}, {alt['chance_of_repaying_pct']}% chance of repaying.")
        st.caption(loan["about_the_model"] + " [Model card](https://github.com/ruth22soft/financial-assistant-AI/"
                   "blob/main/docs/model_card.md)")


def render_dashboard() -> None:
    ledger: Ledger = st.session_state.ledger
    budgets = ledger.check_budgets()
    month = ledger.get_spending("this_month")
    st.subheader(budgets["month"])
    st.caption(f"Day {budgets['day_of_month']} of {budgets['days_in_month']}")

    if month["number_of_expenses"] == 0 and not budgets["budgets"]:
        st.info("No spending recorded yet. Click **Load sample data** in the sidebar, or tell the assistant what "
                "you spent.")
        return

    forecast = ledger.forecast_month()
    flow = ledger.get_cash_flow("this_month")
    tiles = [("Money in (birr)", f"{flow['money_in']:,.0f}"),
             ("Spent (birr)", f"{month['total']:,.0f}"),
             ("Left (birr)", f"{flow['left']:,.0f}"),
             ("Forecast (birr)", f"{forecast['projected_month_total']:,.0f}"),
             ("Days left", str(forecast["days_left"]))]
    st.markdown('<div class="tiles">' + "".join(
        f'<div class="tile" title="{label}"><div class="tile-label">{label}</div>'
        f'<div class="tile-value">{value}</div></div>' for label, value in tiles) + "</div>",
        unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("**Budgets**")
        if budgets["budgets"]:
            order = {"over": 0, "watch": 1, "ok": 2}
            rows = sorted(budgets["budgets"], key=lambda b: (order[b["status"]], -b["used_pct"]))
            st.markdown("".join(_meter(b) for b in rows), unsafe_allow_html=True)
        else:
            st.caption("No budgets yet. Ask the assistant: “Set my food budget to 3,600”.")

    if st.session_state.get("last_loan"):
        render_loan_check(st.session_state.last_loan)

    st.markdown("**Recent expenses**")
    recent = ledger.list_expenses(limit=8)["expenses"]
    if recent:
        st.dataframe(
            [{"Date": date.fromisoformat(r["spent_on"]).strftime("%d %b"), "Merchant": r["merchant"] or "",
              "Category": r["category"], "Birr": r["amount"]} for r in recent],
            hide_index=True, width="stretch",
            column_config={"Birr": st.column_config.NumberColumn(format="%,.0f")},
        )
    if flow["income_entries"]:
        st.markdown("**Money in this month**")
        st.dataframe(
            [{"Date": date.fromisoformat(r["received_on"]).strftime("%d %b"), "From": r["payer"] or "",
              "Kind": r["kind"], "Birr": r["amount"]} for r in flow["income_entries"]],
            hide_index=True, width="stretch",
            column_config={"Birr": st.column_config.NumberColumn(format="%,.0f")},
        )


# ---------------------------------------------------------------- page
init_state()
st.title("Money Assistant")
st.caption("An AI agent that tracks your expenses and helps you stay on budget. It reads, records and advises; "
           "it can never move money.")
if config.DEMO_MODE:
    st.info("**Demo:** you have your own copy of sample data, which resets when you close this tab. "
            "Please don't enter real financial details.", icon=":material/science:")
render_sidebar()
left, right = st.columns([3, 2], gap="large")
with left:
    render_chat()
with right:
    render_dashboard()
