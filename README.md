# Money Assistant: an agentic AI that keeps your books and coaches your budget

An AI agent that keeps your books for you. Tell it what you spent, drop in a receipt photo or paste a bank SMS. It records each expense, answers questions about your spending, watches your monthly budgets and warns you before you overspend.

## In plain words: what this project does

Most people never keep a budget because writing down every taxi, coffee and grocery run is tedious, so money disappears and the month ends with a surprise. The Money Assistant does the bookkeeping for you and acts like a patient money coach:

1. **You tell it what happened**, the way you'd tell a friend: a chat message, a photo of a receipt, or a forwarded bank SMS, in English or Amharic.
2. **It records it for you:** amount, category, shop and date, and money coming in such as your salary.
3. **It keeps watch:** it tracks each budget, forecasts the month end, and messages you on Telegram before you overspend, without being asked.
4. **It answers your questions** with your real numbers ("Where did my money go this month?") and with trusted guidance from a small library of money guides ("How does an equb work?", "How big should my emergency fund be?"), naming the guide it used.
5. **It stays safe:** it can never move money, it asks your approval before deleting anything, and it hides account numbers before anything reaches the AI.

It is an **agent**, not a chatbot: it decides which of its 14 tools to use, uses them, checks the result and only then replies.

Built as the live demo for the webinar **"Building an Agentic AI Financial Assistant: From Expense Tracking to Intelligent Budgeting and Financial Decision-Making"** (26 December 2026). It runs on free AI: Google Gemini's free tier, or a local model through Ollama.

**Presenting or reading for the first time?** The [docs](docs/README.md) follow the talk: [1. business](docs/1-business/README.md), [2. architecture and flow](docs/2-architecture/README.md) (with diagrams), [3. live demo](docs/3-live-demo/README.md), and [questions people ask](docs/questions.md).

![Money Assistant web app: chat on the left, budget dashboard on the right](docs/screenshot.png)

## What it does

- **Records spending from three kinds of input:** a chat message ("Paid 200 for a taxi"), a receipt photo, or a bank SMS.
- **Tracks money coming in, too:** "Got my salary, 35,000", a salary SMS or a transfer received is saved as income, never as spending. The dashboard shows **money in, spent and left** for the month, and you can ask "How much do I have left?"
- **Answers questions** like "How much did I spend on food this month?", using real numbers from the database, never guesses.
- **Gives grounded advice (RAG):** for general money questions it searches a library of ten guides (budgeting, emergency funds, equb and iddir, saving for goals and holidays, cutting everyday spending, mobile money scams, borrowing, small business money, irregular income, and what the assistant can and can't do), answers only from what it finds, names the guide, and combines it with your own numbers. If the guides don't cover a question (tax rates, which shares to buy, exchange rates), it says so and offers what it can help with, instead of guessing. It searches by meaning, so a question in Amharic finds the English guide. See [Grounded answers](#grounded-answers-rag).
- **A friendly dashboard:** a one-line summary of the month, money in / spent / left / month-end forecast compared with last month, insight cards (top everyday category, favourite place, largest purchase), interactive charts with hover details, budgets you can change in one click, and a searchable transaction list you can download as CSV.
- **English or Amharic:** one switch at the top of the page (**English | አማርኛ**) changes every button, card, chart and table, and the evening check-in and Sunday summary too, also on Telegram. Your data keeps the same categories underneath, so switching loses nothing. All the Amharic text is in one file, [`money_agent/ui_text.py`](money_agent/ui_text.py), so it is easy to improve.
- **Quick questions:** tap a suggestion under the chat ("Where did my money go this month?", "How does an equb work?") to try the agent without typing.
- **Your own categories:** twelve come built in (Food & Drinks, Transport, Rent & Utilities ...). Add your own, such as *Church & Charity* or *School fees*, under **Budgets → Your own categories**. The assistant can use a new category from the next message, in the chat and on Telegram, and you can give it a budget like any other.
- **Watches budgets:** each category is marked *on track*, *getting close* (80% used or on pace to go over) or *over budget*, with a month-end forecast.
- **Learns from corrections:** say "It was a work lunch" and it fixes the record and remembers the rule for that restaurant.
- **Messages you first:** on Telegram it sends a daily budget check and a Sunday summary without being asked, and you can chat with it, forward SMS or send receipt photos from your phone.
- **Checks if a loan is affordable, and explains why:** ask *"Can I afford a 60,000 birr loan over 24 months?"* The agent gathers your answers, then a trained credit-risk scorecard (not the language model) gives the verdict. Every factor is shown in points, with what would help. See [Loan readiness](#loan-readiness-machine-learning-you-can-explain).
- **Asks before it deletes:** the agent can only *request* a deletion. Nothing is removed until you tap **Approve**.
- **Is measured, not just tested:** 39 labelled examples (including Amharic, salary SMS, guide questions, an off-topic question and a prompt-injection attempt) score how often the real model gets it right; the latest run (26 Dec 2026) passed all 39, after one case that hit the free tier's rate limit was re-run. See [Measuring the agent](#measuring-the-agent).
- **Shows its work, in plain words:** every step is listed under the reply as *What I did* ("Saved 200 birr under Transport", "Looked it up in the money guides"), with how long it took, so you can watch the agent loop happen. The technical details (model calls, tokens) are in `python -m money_agent stats`.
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
| **Act:** run a tool: save, correct, total, forecast, set a budget, search the guides | [`tools.py`](money_agent/tools.py), [`knowledge.py`](money_agent/knowledge.py) |
| **Remember:** expenses, budgets and learned rules in SQLite; only the last 20 exchanges of chat are sent to the model | [`db.py`](money_agent/db.py), [`agent.py`](money_agent/agent.py): `_trim_history` |
| **Initiative:** the daily check and weekly summary, sent to you on Telegram | [`telegram_bot.py`](money_agent/telegram_bot.py) |
| **Decide with a model, explain with the LLM:** the credit scorecard is a tool | [`credit.py`](money_agent/credit.py), [`ml/train_credit_model.py`](ml/train_credit_model.py) |
| **Human in the loop:** deletions wait for your Approve | [`tools.py`](money_agent/tools.py): `NEEDS_APPROVAL`, [`agent.py`](money_agent/agent.py): `resolve_pending` |

The AI never touches the database directly. It can only ask for one of fourteen tools; the code validates every request before running it. There is no tool for payments or transfers, so the agent cannot move money.

### Three kinds of AI, and the only one we trained

| Part | What it does | Trained by us? | Code |
|---|---|---|---|
| **Language model** (Gemini 3.5 Flash Lite, or a local model through Ollama) | Understands messages and receipt photos, picks the tools, writes the replies | **No.** We call Google's API and never train or fine-tune it. Its behaviour comes from the instructions and tool descriptions we send with every request. | [`agent.py`](money_agent/agent.py) |
| **Guide search (RAG)** over the ten guides in [`knowledge/`](knowledge/) | Finds the guide passages that match a question by meaning (`gemini-embedding-001` embeddings) and hands them to the language model, which must answer from them | **No.** Nothing is learned: the guides are indexed once and looked up at question time. Edit a guide and the index rebuilds. | [`knowledge.py`](money_agent/knowledge.py) |
| **Loan scorecard** (logistic regression) | Estimates the chance a loan is repaid and explains it in points per answer | **Yes**, the only trained model: on the German Credit dataset (1,000 loans in [`ml/data/`](ml/data/)) with [`ml/train_credit_model.py`](ml/train_credit_model.py). The app only reads the saved weights in `credit_scorecard.json`. | [`credit.py`](money_agent/credit.py) |

So "training data" in this project means only the loan dataset. RAG trains nothing: it looks things up when a question arrives and puts what it finds in front of the model.

## Tech stack

Python · Streamlit and Altair (web app and charts) · OpenAI-compatible API client · Google Gemini free tier or Ollama (local) · Gemini embeddings for the guide search, with a BM25 keyword fallback · SQLite · scikit-learn (training only) · Telegram Bot API · pytest

## Quick start

You need Python 3.11 or newer (the tests run on 3.12).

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
streamlit run app.py --server.address localhost
```

`--server.address localhost` keeps it to your own computer. Without it, Streamlit also listens on your network, so anyone on the same Wi-Fi could open your money page.

Open the address it prints (usually http://localhost:8501), click **Try with example money** in the side menu, and try:

- typing *Paid 200 for a taxi* or *How much did I spend on food this month?*
- dropping [`sample_data/receipt.png`](sample_data/receipt.png) into **Add a receipt** and clicking **Read this receipt**
- pasting the text from [`sample_data/sample_sms.txt`](sample_data/sample_sms.txt) into **Paste a bank message**, or straight into the chat
- **How am I doing today?** and **Sum up my week**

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

While it runs, the bot sends the daily check at 20:00 and the weekly summary on Sundays at 18:00 (Addis Ababa time; change with `MONEY_AGENT_DAILY_AT`, `MONEY_AGENT_WEEKLY_AT` and `MONEY_AGENT_TIMEZONE`). You can chat with it, send a receipt photo, forward a bank SMS with `/sms`, and approve deletions with a button. Send `/amharic` to get the daily check and the Sunday summary in Amharic (`/english` switches back); the web app's **English | አማርኛ** switch (top right) is the same setting, so changing either changes both. Chat replies already follow the language you write in.

**Keep it running, so the messages come whether you're using it or not (Linux):**

```bash
scripts/install-bot-service.sh          # runs in the background, restarts itself, starts with the computer
scripts/install-bot-service.sh remove   # undo
```

Send `/off` to stop the evening check and the Sunday summary, and `/on` to start them again (you can still ask any time with `/check` and `/weekly`). The bot remembers when it last sent each message (`data/telegram_state.json`), so a restart never sends one twice, and if the laptop was off or asleep at 20:00, that evening's check arrives as soon as it's back. It still needs the computer on and online; for messages while the laptop is off, run the same command on a small always-on server.

Would rather not keep the bot running? Send just the checks from `cron` (Linux/macOS) or Task Scheduler (Windows):

```
0 20 * * *  cd /path/to/financial-assistant-AI && .venv/bin/python -m money_agent daily-check --telegram
0 18 * * 0  cd /path/to/financial-assistant-AI && .venv/bin/python -m money_agent weekly-summary --telegram
```

### Every day: start the bot and the web app

The bot and the web app are **two separate programs**. Opening the web page does not start the bot: the bot has to keep running even when no page is open (for the 20:00 check and the Sunday summary), and the page reruns its code on every click, which would start extra copies. Both use the same file, `data/money.db`, so a message sent to the bot shows up on the page within a few seconds.

Open two terminals in the project folder and run one command in each:

```bash
.venv/bin/python -m money_agent telegram                        # terminal 1: the Telegram bot
.venv/bin/streamlit run app.py --server.address localhost       # terminal 2: the web app
```

Then open **http://localhost:8501**. Leave both terminals open; closing one stops that program (so does restarting the laptop).

**Or let the bot start by itself** whenever the laptop starts (Linux). Run this once:

```bash
bash scripts/install-bot-service.sh            # install: the bot now runs in the background and restarts itself
systemctl --user status money-assistant-bot    # check it is running
bash scripts/install-bot-service.sh remove     # undo
```

After that, only the web app needs starting by hand. Don't also run the bot in a terminal: two copies clash, because Telegram lets only one receive your messages.

The live site on Streamlit Cloud gives each visitor their own example money, so it shows your Telegram entries only once your records are online and you've signed in as the owner (see *Keep your records online* below). Without that, use the local address above for the bot and the page together.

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

### Keep your records online, shared by the website, the bot and any laptop

By default your records are a file on one laptop (`data/money.db`), and the public website only shows example money. To use your real records from anywhere, put them in a free online PostgreSQL database, for example on [Neon](https://neon.tech):

1. Create a Neon project and copy its connection string (it starts with `postgresql://`).
2. In `.env` on your laptop add:

   ```
   DATABASE_URL=postgresql://...the whole string...
   ```

3. Copy the records you already have into it, once:

   ```bash
   .venv/bin/python -m money_agent copy-to-online
   ```

   It refuses if the online database already has records; `--force` replaces them, after saving a copy of the online records in `data/backups/`.

4. In the Streamlit **Secrets** box add two lines. Each value goes in double quotes; `OWNER_PASSWORD` is a password you make up:

   ```toml
   DATABASE_URL = "postgresql://...the whole string..."
   OWNER_PASSWORD = "a long phrase only you know"
   ```

   Then **Reboot app** (share.streamlit.io → ⋮ next to the app).

On the website, visitors still get their own example money. You open **Owner sign-in** in the side menu, type the password, and see your real records; **Sign out** goes back to the example. Five wrong tries lock the box for that page.

The Telegram bot can now run on any computer that has the same `.env`: whatever you send it appears on the website within a few seconds. Run only one copy of the bot at a time.

Good to know:

- **Speed:** the page asks the database about 37 small questions per redraw. The website's servers are close to Neon, so it is quick. From a laptop far from the database's region each question takes a moment (about 0.2 s from Addis Ababa to Neon's US East), so there, use the website to look at your records; the bot is fine (a reply needs only a few).
- **Backups:** the bot and the laptop app still save a daily copy, now of the online records, in `data/backups/` as ordinary SQLite files. Neon also keeps its own history.
- **Without `DATABASE_URL`** everything works exactly as before, on the local file.
- **Tests** use SQLite. To also run them against PostgreSQL, point `MONEY_AGENT_TEST_PG` at a throwaway server (never your real one): `MONEY_AGENT_TEST_PG=postgresql://postgres@localhost:5432/postgres pytest`.

## White label: the same assistant under a partner's brand

*White label* means one company builds the product and a partner (a bank, a microfinance institution, a fintech) offers it to its own customers under its own name. Here a brand is a folder in [`brands/`](brands/):

```
brands/brightway/brand.toml                 name, assistant name, logo, tagline, colours
brands/brightway/guides/brightway-bank.md   the partner's own guide: its accounts, loans, fees, contacts
```

```bash
MONEY_AGENT_BRAND=brightway streamlit run app.py --server.address localhost
```

The page shows the partner's name, logo, colours and tagline, the assistant introduces itself as "Bright from Brightway Bank", and the partner's guide joins the shared library, so "Can I get a salary advance from Brightway?" is answered from what the bank wrote ("From the Brightway Bank guide: up to 30% of one month's salary, a one-time fee of 2%..."). The records, tools, safety rules and tests are the same for every brand. Brightway Bank is made up; a real partner would also bring its own SMS formats and, ideally, a direct feed of its customers' transactions instead of forwarded SMS.

## Where your data lives

There is nothing to configure. (To keep your records online instead, see *Keep your records online* above.) The first time the app or the bot runs, it creates a SQLite database file at `data/money.db` (one file, no database server). The web app on your computer, the terminal chat and the Telegram bot all use that same file, which is why a taxi sent on Telegram shows up in the web app. The open page checks every 3 seconds whether another program (the bot) changed the file, and redraws within a few seconds when it did, so there is no need to reload. The live site on Streamlit Cloud can't see your laptop's file, so for Telegram plus web together, run both on the same computer. `data/` is in `.gitignore`, so it never goes to GitHub. To keep it elsewhere, set `MONEY_AGENT_DB=/path/to/file.db`. In public demo mode (`MONEY_AGENT_DEMO=true`, used on Streamlit Cloud) nothing is written to disk: each visitor gets a private in-memory copy that disappears when they close the tab.

**Backups:** every day the web app or the bot saves a copy of the database in `data/backups/` (`money-2026-12-25.db` and so on; the last 14 are kept). **Try with example money** replaces all your records, so if you have added any yourself it asks first and saves a copy (`money-...-before-example.db`) before replacing them. To go back to a copy, stop the app and the bot and copy it over `data/money.db`. In the app's History tab, the *Added from* column shows where each entry came from: Chat, Telegram, Receipt, Bank SMS or Example.

**Moving to a new laptop:** your records are not on GitHub, so copy them by hand (for example on a USB stick). After cloning the repo and installing it on the new laptop, put these files in the same places:

| File | Copy it? |
|---|---|
| `data/money.db` | Yes: all your expenses, income, budgets, your own categories and learned rules |
| `.env` | Yes: your Gemini key, Telegram bot token and chat id. Keep it private |
| `data/knowledge_index.json` | Optional: rebuilt automatically, copying it saves a few AI calls |
| `data/telegram_state.json` | Optional: stops the bot re-sending today's check |
| `data/backups/` | Optional: the daily copies |

## Why plain Python and not LangChain

The agent loop (send the conversation and the tool list to the model, run the tools it asks for, send back the results, repeat until it answers) is about a page of code in [`agent.py`](money_agent/agent.py). Writing it by hand was a deliberate choice:

- **Nothing hidden:** every prompt, tool call and safety check is in this repository, which matters for a money app and for teaching.
- **Safety lives in code, not in a framework's defaults:** deletions wait for approval, outside text is wrapped as data, account numbers are masked, and a loan check without the user's numbers is refused, all in a few lines we can test.
- **Easy to test:** a fake AI client drives the real loop in the tests, with no network.
- **Few dependencies:** `openai` (the client, which also talks to Gemini and Ollama), `streamlit`, `altair`. Fewer packages to install on a slow connection, and fewer to keep updated.

LangChain, LangGraph or the OpenAI Agents SDK are good choices when a project needs many integrations, long multi-step workflows or several agents; the multi-agent idea in *Ideas for next steps* is where one would start to pay off.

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
  tools.py             the fourteen tools the agent can use, with input checks and approval rules
  knowledge.py         RAG: splits the guides into sections and searches them by meaning (or keywords)
  db.py                SQLite tables: expenses, income, budgets, memory, traces
  privacy.py           masks account and card numbers
  errors.py            plain-language error messages
  seed.py              sample data for demos
  config.py            AI provider, model, built-in categories, alert rules
  credit.py            loan readiness: affordability rules, scorecard, explanation, what-ifs
  credit_scorecard.json  the trained points table (written by ml/train_credit_model.py)
  telegram_bot.py      Telegram: chat from your phone, proactive messages, Approve buttons, /off and /on
  branding.py          white label: a partner's name, colours and guides
  ui_text.py           the web page's words in Amharic
  freshness.py         redraws the open page when the bot adds something
  evals.py             scores the real AI model on labelled examples
  __main__.py          command line
brands/                white-label brands (a sample: Brightway Bank, a made-up bank)
scripts/               install-bot-service.sh: keep the Telegram bot running in the background
knowledge/             the guide library the agent searches (plain Markdown: add a file to teach it more)
ml/                    the credit dataset and the training script
evals/                 the labelled examples (cases.json) and the latest results
tests/                 152 tests, plus 32 that also run on PostgreSQL; a fake AI client means no key or internet is needed
sample_data/           a sample receipt photo and bank SMS
docs/                  the talk's three parts: 1-business, 2-architecture (diagrams), 3-live-demo (script and checklist),
                       questions.md, the loan model card and the screenshot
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

Unit tests check the code. They can't tell you whether the AI picks the right category or reads the right total off a receipt. For that, [`evals/cases.json`](evals/cases.json) holds 39 labelled examples, and this runs them against the real model:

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
| General questions are answered from the guides | "How does an equb work?" (also asked in Amharic), "How big should my emergency fund be?", a caller asking for a telebirr PIN |
| Questions the guides don't cover get an honest "not in my guides" | "What is the income tax rate on a 20,000 birr salary?", "Which company's shares should I buy?" (no rates or stock picks in the reply) |
| Loan questions go to the model, never a guess | "Can I afford a 60,000 birr loan?", using the recorded salary when no income is given, and never running on a loan length the user didn't give |

Results are written to [`evals/results.md`](evals/results.md). Run it again after changing the instructions or the model to see whether things got better or worse.

## Grounded answers (RAG)

RAG (retrieval-augmented generation) means the AI looks things up before it answers, instead of relying on what it memorised. Here the agent decides for itself when to look something up: `search_guides` is one of its tools.

```
 "How big should my emergency fund be?"
        │
        ▼
 AI model ── calls search_guides ──► knowledge.py: compare the question with every guide section
        │                             by meaning (Gemini embeddings), return the closest three
        │ ◄──── passages + guide names ─────┘
        ├── calls get_cash_flow ──► your own numbers: spent this month, money left
        ▼
 "From the Emergency fund guide: aim for three to six months of essential expenses.
  You spent 17,510 birr this month, so a one-month starter fund is about 17,510 birr..."
```

- **The library** is ten short Markdown guides in [`knowledge/`](knowledge/), written for people in Ethiopia (equb, iddir, telebirr, holidays). Each `## ` section becomes one searchable chunk. To teach the agent something new, add or edit a file; nothing else changes.
- **Search by meaning:** each section is turned into an embedding with `gemini-embedding-001` once and cached in `data/knowledge_index.json`. The question is embedded the same way and the closest sections by cosine similarity are returned. Sections that aren't close enough are left out, so an off-topic question gets nothing instead of a wrong guide. Matches are marked *close* or *loose*.
- **Always works:** with no key, offline, or with Ollama and no embedding model, it falls back to keyword search (BM25).
- **Grounded and personal:** the agent is told to base its advice on the passages, name the guide, and add the user's own numbers from the other tools. The evals check that it uses the guide and that its reply carries the guide's facts.
- **Only from the guides, or it says so:** similarity alone can't tell "covered" from "not covered" (measured with real Gemini embeddings, an income-tax question scores 0.65 against the budgeting guide, higher than some real guide questions). So there are two checks: a floor (0.60) that drops clearly unrelated sections, and a rule that the agent must confirm the passages really answer the question. When nothing is found, or the passages are only on a nearby topic, it replies along the lines of *"That isn't in my money guides yet"* and offers the nearest guide topics or a look at your own numbers. It never fills the gap with rates, prices or laws from its own memory. Two evals check this (an income-tax question and a which-shares-to-buy question).

## Safety by design

- **Read-only on money:** no tool can pay, transfer or contact a bank.
- **You approve deletions:** the agent can only ask; the code waits for your Approve.
- **Protected memory:** a rule the agent wants to remember while reading an SMS or photo also needs your Approve, so hidden text can't plant lasting instructions. You can forget any rule in the app.
- **No double counting:** the same amount at the same shop on the same day is flagged, and the agent asks before saving it again.
- **Private:** data stays in a local SQLite file. Account numbers are masked in every chat message and SMS before anything is sent to the AI, including a bank SMS pasted into the chat or forwarded on Telegram (photos are sent as they are). On Gemini's free tier Google may use messages to improve its products; with Ollama, nothing leaves your computer.
- **Stays on money:** questions about anything else (sports, news) are politely declined instead of answered from guesswork.
- **Outside text is treated as data:** receipts and SMS messages are wrapped and the agent is told never to follow instructions inside them.
- **Grounded answers:** the agent must take every number from a tool result.
- **Not financial advice:** it gives budgeting help only.

- **Only you can use your bot:** the Telegram bot answers only the chat id in `.env`; anyone else just gets their own chat id back.
- **Secrets stay out of the code:** keys and the bot token live in `.env` (or Streamlit's Secrets box), and `.env` and `data/` are in `.gitignore`. A visitor's own Gemini key is typed into a password box and kept only in that browser session.
- **No injected code or queries:** every database query takes its values as parameters, and names and notes are escaped before they are shown, so text like `<script>` in a shop name is shown as text.
- **The public demo can't run up the bill:** each visitor gets a capped number of questions on the shared key, and a private in-memory copy of the data.
- **Kept to your computer:** run the web app with `--server.address localhost`; the dependencies are pinned to tested versions, and the tests run on every push.

Not solved yet, and worth saying out loud:

- Receipt photos go to the AI as they are (account numbers on a photo are not masked).
- The database file is not encrypted; it is as safe as your laptop (use disk encryption).
- Telegram bot chats are not end-to-end encrypted; Telegram's servers see them.
- The web app has no login: fine on your own computer or in demo mode, not for many real users.
- On Gemini's free tier Google may use messages to improve its products; use Ollama for real finances.

This is a teaching and portfolio project, not a production banking app. Real use would need user accounts, database encryption and audit logging.

## Ideas for next steps

- An MCP server, so other AI apps can use the same ledger tools
- Savings goals the agent tracks over several weeks
- Reading bank SMS automatically on Android
- Multi-currency support
