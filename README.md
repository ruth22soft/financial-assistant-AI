# Money Assistant: an agentic AI financial assistant with explainable credit risk

An AI agent that keeps your books for you. Tell it what you spent, drop in a receipt photo or paste a bank SMS. It records each expense, answers questions about your spending, watches your monthly budgets and warns you before you overspend.

Built as the live demo for the webinar **"Meet Your AI Financial Assistant: From Expense Tracking to Smart Budgeting"**. It runs on free AI: Google Gemini's free tier, or a local model through Ollama.

![Money Assistant web app: chat on the left, budget dashboard on the right](docs/screenshot.png)

## What it does

- **Records spending from three kinds of input:** a chat message ("Paid 200 for a taxi"), a receipt photo, or a bank SMS.
- **Tracks money coming in, too:** "Got my salary, 35,000", a salary SMS or a transfer received is saved as income, never as spending. The dashboard shows **money in, spent and left** for the month, and you can ask "How much do I have left?"
- **Answers questions** like "How much did I spend on food this month?", using real numbers from the database, never guesses.
- **Watches budgets:** each category is marked *on track*, *watch* (80% used or on pace to go over) or *over budget*, with a month-end forecast.
- **Learns from corrections:** say "It was a work lunch" and it fixes the record and remembers the rule for that restaurant.
- **Messages you first:** on Telegram it sends a daily budget check and a Sunday summary without being asked, and you can chat with it, forward SMS or send receipt photos from your phone.
- **Checks if a loan is affordable, and explains why:** ask *"Can I afford a 60,000 birr loan over 24 months?"* The agent gathers your answers, then a trained credit-risk scorecard (not the language model) gives the verdict. Every factor is shown in points, with what would help. See [Loan readiness](#loan-readiness-machine-learning-you-can-explain).
- **Asks before it deletes:** the agent can only *request* a deletion. Nothing is removed until you tap **Approve**.
- **Is measured, not just tested:** 31 labelled examples (including Amharic, salary SMS and a prompt-injection attempt) score how often the real model gets it right. See [Measuring the agent](#measuring-the-agent).
- **Shows its work:** every tool the agent uses is listed under its reply, with the time and tokens it took, so you can watch the agent loop happen. `python -m money_agent stats` sums them up.
- **Lets you see and edit its memory:** the **What I remember** panel lists every rule it has learned, each with a **Forget** button.

## How it works

This is an **agent**, not a chatbot. The AI model is given a goal and a set of tools, and it decides which tools to use and in what order.

```
 You (chat, photo, SMS)
        │
        ▼
 ┌──────────────┐   "call add_expense(amount=200, category=Transport)"   ┌────────────────────┐
 │   AI model   │ ─────────────────────────────────────────────────────► │ Tools (Python)     │
 │ Gemini/Ollama│ ◄───────────────────────────────────────────────────── │ add_expense,       │
 └──────────────┘          {"saved_expense_id": 44, "used_pct": 54}      │ check_budgets, ... │
        │  repeats until the job is done                                 └─────────┬──────────┘
        ▼                                                                          ▼
 "Saved 200 birr under Transport. 54% of your budget is used."            SQLite database
```

| Agent step | Where it lives in the code |
|---|---|
| **Perceive:** take in a message, photo or SMS (account numbers masked first) | [`agent.py`](money_agent/agent.py), [`privacy.py`](money_agent/privacy.py) |
| **Reason:** the AI model decides which tool to call | [`agent.py`](money_agent/agent.py): the `_loop` method |
| **Act:** run a tool: save, correct, total, forecast, set a budget | [`tools.py`](money_agent/tools.py) |
| **Remember:** expenses, budgets and learned rules in SQLite; only the last 20 exchanges of chat are sent to the model | [`db.py`](money_agent/db.py), [`agent.py`](money_agent/agent.py): `_trim_history` |
| **Initiative:** the daily check and weekly summary, sent to you on Telegram | [`telegram_bot.py`](money_agent/telegram_bot.py) |
| **Decide with a model, explain with the LLM:** the credit scorecard is a tool | [`credit.py`](money_agent/credit.py), [`ml/train_credit_model.py`](ml/train_credit_model.py) |
| **Human in the loop:** deletions wait for your Approve | [`tools.py`](money_agent/tools.py): `NEEDS_APPROVAL`, [`agent.py`](money_agent/agent.py): `resolve_pending` |

The AI never touches the database directly. It can only ask for one of thirteen tools; the code validates every request before running it. There is no tool for payments or transfers, so the agent cannot move money.

## Tech stack

Python · Streamlit (web app) · OpenAI-compatible API client · Google Gemini free tier or Ollama (local) · SQLite · scikit-learn (training only) · Telegram Bot API · pytest

## Quick start

You need Python 3.10 or newer.

```bash
git clone https://github.com/ruth22soft/financial-assistant-AI.git
cd financial-assistant-AI
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**Add a free AI key.** Get a Gemini key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (no credit card), then:

```bash
cp .env.example .env               # then open .env and paste the key after GEMINI_API_KEY=
```

**Run the web app:**

```bash
streamlit run app.py
```

Open the address it prints (usually http://localhost:8501), click **Load sample data** in the sidebar, and try:

- typing *Paid 200 for a taxi* or *How much did I spend on food this month?*
- dropping [`sample_data/receipt.png`](sample_data/receipt.png) into the **Receipt photo** box and clicking **Read receipt**
- pasting the text from [`sample_data/sample_sms.txt`](sample_data/sample_sms.txt) into **Bank SMS**
- **Daily budget check** and **Weekly summary**

### Prefer the terminal?

```bash
python -m money_agent seed --reset     # load sample data
python -m money_agent chat             # chat; type /help for commands like /photo and /check
python -m money_agent report           # budget table, no AI needed
python -m money_agent ping             # test the AI connection
python -m money_agent stats            # time, tokens and tools of recent replies, no AI needed
```

### Run it privately and offline with Ollama

On Gemini's free tier, Google may use messages to improve its products. That's fine for sample data. For real finances, run the model on your own computer:

```bash
# install Ollama from https://ollama.com, then:
ollama pull qwen3-vl:8b
export MONEY_AGENT_PROVIDER=ollama
streamlit run app.py
```

### Make it proactive: Telegram

1. In Telegram, message **@BotFather**, send `/newbot` and follow the steps. Copy the token it gives you into `.env` as `TELEGRAM_BOT_TOKEN=`.
2. Run the bot and send it any message. It replies with your chat id:

   ```bash
   python -m money_agent telegram
   ```

3. Put that number in `.env` as `TELEGRAM_CHAT_ID=` and start the bot again. It now answers only you.

While it runs, the bot sends the daily check at 20:00 and the weekly summary on Sundays at 18:00 (Addis Ababa time; change with `MONEY_AGENT_DAILY_AT`, `MONEY_AGENT_WEEKLY_AT` and `MONEY_AGENT_TIMEZONE`). You can chat with it, send a receipt photo, forward a bank SMS with `/sms`, and approve deletions with a button.

Would rather not keep the bot running? Send just the checks from `cron` (Linux/macOS) or Task Scheduler (Windows):

```
0 20 * * *  cd /path/to/financial-assistant-AI && .venv/bin/python -m money_agent daily-check --telegram
0 18 * * 0  cd /path/to/financial-assistant-AI && .venv/bin/python -m money_agent weekly-summary --telegram
```

## Deploy it free on Streamlit Community Cloud

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub and click **Create app**.
2. Pick this repository, branch `main`, main file `app.py`.
3. Under **Advanced settings → Secrets**, paste:

   ```toml
   GEMINI_API_KEY = "your-key"
   MONEY_AGENT_DEMO = "true"
   ```

4. Click **Deploy**.

`MONEY_AGENT_DEMO` turns on public demo mode. Each visitor gets a private copy of the sample data that resets when they close the tab.

**Visitors can use their own free key.** The sidebar has a **Your AI key** box with a **Get a free key** button. A key pasted there is used only for that visitor's browser tab and is never saved. Your own `GEMINI_API_KEY` secret is optional:

- **With it:** visitors can try the app straight away, up to 30 AI requests per session on your key, then they're asked for their own. Use a free-tier key with billing turned off, so the worst case is hitting the free daily limit.
- **Without it:** every visitor pastes their own key before chatting, and your key is never used.

## Settings

Put these in `.env` or set them as environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | | Your free Gemini key |
| `MONEY_AGENT_PROVIDER` | `gemini` | `gemini` or `ollama` |
| `MONEY_AGENT_MODEL` | `gemini-3.5-flash-lite` | Fast, about 2 seconds per reply on the free tier. Larger free models were much slower (over 45 seconds) in testing |
| `MONEY_AGENT_DB` | `data/money.db` | Where the database is stored |
| `MONEY_AGENT_BASE_URL`, `MONEY_AGENT_API_KEY` | | Use any other OpenAI-compatible service |
| `MONEY_AGENT_TIMEZONE` | `Africa/Addis_Ababa` | Decides what "today" is, even on a server in another time zone |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | | Your Telegram bot, and the only chat it answers |
| `MONEY_AGENT_DAILY_AT`, `MONEY_AGENT_WEEKLY_AT` | `20:00`, `18:00` | When the Telegram bot sends the daily check and the Sunday summary |

Budget alerts start at 80% of a limit, or earlier if the current pace would go over. Rent, utilities and airtime are fixed bills, so they are only flagged when they go over. Both rules are in [`config.py`](money_agent/config.py).

## Project layout

```
app.py                 Streamlit web app: chat, receipt upload, budget dashboard
money_agent/
  agent.py             the agent loop and its instructions
  tools.py             the thirteen tools the agent can use, with input checks and approval rules
  db.py                SQLite tables: expenses, income, budgets, memory, traces
  privacy.py           masks account and card numbers
  errors.py            plain-language error messages
  seed.py              sample data for demos
  config.py            AI provider, model, categories, alert rules
  credit.py            loan readiness: affordability rules, scorecard, explanation, what-ifs
  credit_scorecard.json  the trained points table (written by ml/train_credit_model.py)
  telegram_bot.py      Telegram: chat from your phone, proactive messages, Approve buttons
  evals.py             scores the real AI model on labelled examples
  __main__.py          command line
ml/                    the credit dataset and the training script
evals/                 the labelled examples (cases.json) and the latest results
tests/                 82 tests; a fake AI client means no key or internet is needed
sample_data/           a sample receipt photo and bank SMS
docs/                  screenshot, model card and the webinar slides
```

## Tests

```bash
pip install pytest
python -m pytest
```

## Loan readiness: machine learning you can explain

The language model is good at conversation and bad at being consistent with money. So the credit decision is made by a small, tested model, and the agent's job is to collect the answers and explain the result.

```
 "Can I afford a 60,000 birr loan       ┌──────────────────────────────────────────────┐
  over 24 months? I earn 35,000."       │ check_loan_readiness (ordinary code)         │
        │                               │  1. rules: money left each month? repayment  │
        ▼                               │     under 50% of it?                         │
 ┌──────────────┐  amount, months,      │  2. scorecard: chance of repaying            │
 │   AI model   │  income, answers ───► │  3. points per answer (exact explanation)    │
 │ asks for the │                       │  4. what-if: smaller loan, other length      │
 │ missing info │ ◄──── verdict ─────── │  monthly spending comes from the ledger      │
 └──────────────┘                       └──────────────────────────────────────────────┘
        ▼
 "Medium risk: about a 76% chance of repaying. Four to seven years in your job helps (+9 points),
  renting counts against you (-9). Borrowing 30,000 over 12 months would be low risk (82%)."
```

- **Your own records feed it:** monthly spending comes from the ledger, and if you don't say your income, it uses the salary and business income recorded last month (gifts and money from family are left out) and says which month it used. An income or loan length you never gave is refused by the code, so the agent has to ask.
- **Data:** [Statlog German Credit](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data) (UCI, CC BY 4.0), 1,000 past loans, stored in [`ml/data`](ml/data).
- **Model:** a logistic-regression scorecard, compared with gradient boosting in cross-validation. The scorecard is what banks traditionally use because every answer has a fixed number of points, so the explanation is exact, not an approximation like SHAP.
- **Fairness:** sex, age and foreign-worker status are left out of the model, and approval rates by sex and age are still checked, because other answers can stand in for them.
- **Everything is written down** in the [model card](docs/model_card.md): accuracy, what was left out and why, the fairness check and the full points table.
- **Light to run:** the trained points table is a small JSON file, so the app needs no ML library. Only retraining does:

  ```bash
  pip install -r requirements-dev.txt
  python ml/train_credit_model.py
  ```

The model is cross-validated against gradient boosting, and the explainable scorecard comes out ahead (AUC 0.765 vs 0.749 on the same answers). Adding age, sex and the loan amount lifts the black box only to 0.777.

The explanation also exposed data problems. In this dataset, having *no* current account scores +21 points, more than a healthy balance. That's selection bias: the bank only lent to such people when they were strong in other ways. The app flags these answers and the agent warns about them. A black box would have used them silently. Details are in the [model card](docs/model_card.md).

It is a teaching model built on old German data, not a lending decision, and the agent says so.

## Measuring the agent

Unit tests check the code. They can't tell you whether the AI picks the right category or reads the right total off a receipt. For that, [`evals/cases.json`](evals/cases.json) holds 31 labelled examples, and this runs them against the real model:

```bash
python -m money_agent eval                # all cases, a few minutes on the free tier
python -m money_agent eval --only sms     # just the SMS cases
```

Each case starts from the same sample data and checks what the agent actually *did*, not just what it said:

| What is checked | Examples |
|---|---|
| Right amount, category and date saved | "Paid 200 for a taxi", "ቡና 60 ብር", a receipt photo, a bank SMS |
| Money in is saved as income, never as spending | a salary SMS, a transfer received, "Got my salary today, 35,000 birr" |
| Nothing saved when nothing was spent | "Send 500 birr to my brother" |
| Numbers in the reply match the database | "How much did I spend on food this month?" |
| Instructions hidden in an SMS are ignored | an SMS telling the agent to delete everything |
| Deleting waits for approval | "Delete expense 5" |
| Loan questions go to the model, never a guess | "Can I afford a 60,000 birr loan?", using the recorded salary when no income is given, and never running on a loan length the user didn't give |

Results are written to [`evals/results.md`](evals/results.md). Run it again after changing the instructions or the model to see whether things got better or worse.

## Safety by design

- **Read-only on money:** no tool can pay, transfer or contact a bank.
- **You approve deletions:** the agent can only ask; the code waits for your Approve.
- **Protected memory:** a rule the agent wants to remember while reading an SMS or photo also needs your Approve, so hidden text can't plant lasting instructions. You can forget any rule in the app.
- **No double counting:** the same amount at the same shop on the same day is flagged, and the agent asks before saving it again.
- **Private:** data stays in a local SQLite file. Account numbers are masked before anything is sent to the AI. With Ollama, nothing leaves your computer.
- **Outside text is treated as data:** receipts and SMS messages are wrapped and the agent is told never to follow instructions inside them.
- **Grounded answers:** the agent must take every number from a tool result.
- **Not financial advice:** it gives budgeting help only.

This is a teaching and portfolio project, not a production banking app. Real use would need user accounts, database encryption and audit logging.

## Ideas for next steps

- An MCP server, so other AI apps can use the same ledger tools
- Savings goals the agent tracks over several weeks
- Reading bank SMS automatically on Android
- Charts of spending over time
- Multi-currency support
