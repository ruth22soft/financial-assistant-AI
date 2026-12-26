# Part 2: Architecture and flow

*Slides: a day with the assistant → chatbot vs agent → how it thinks (the loop) → grounded answers (RAG) → safe by design → what comes next.*

The diagrams below are drawn by GitHub from the text (Mermaid), so they stay easy to edit.

## 1. The big picture

```mermaid
flowchart LR
    subgraph People["Where people talk to it"]
        W["Website<br/>(Streamlit)"]
        T["Telegram bot<br/>on your phone"]
    end
    subgraph Agent["The agent (money_agent/)"]
        P["Privacy filter<br/>hides account numbers"]
        L["Agent loop<br/>agent.py"]
        TL["14 tools<br/>tools.py"]
    end
    LLM["Language model<br/>Gemini free tier<br/>(or Ollama, offline)"]
    KB["Guide library<br/>10 Markdown guides<br/>knowledge/"]
    DB[("Records<br/>Neon PostgreSQL online<br/>or SQLite file")]

    W --> P
    T --> P
    P --> L
    L <-->|"which tool? / the result"| LLM
    L --> TL
    TL --> DB
    TL -->|search_guides| KB
```

- **Two front doors, one brain.** The website ([`app.py`](../../app.py)) and the Telegram bot ([`telegram_bot.py`](../../money_agent/telegram_bot.py)) both hand messages to the same agent.
- **The language model never touches the data.** It can only ask for one of 14 tools; Python checks every request, then runs it.
- **Records** live in one database. With `DATABASE_URL` set, that is Neon (online PostgreSQL), shared by the website, the bot and any laptop. Without it, a local SQLite file, `data/money.db`.

## 2. How it thinks: the agent loop

```mermaid
flowchart LR
    A["1 · Listen<br/>message, photo or SMS"] --> B["2 · Decide<br/>the model picks a tool<br/>or answers"]
    B -->|tool| C["3 · Act<br/>Python checks the request<br/>and runs the tool"]
    C --> D["4 · Remember<br/>result saved and shown<br/>back to the model"]
    D --> B
    B -->|"done"| E["Reply<br/>+ 'What I did'"]
```

One message can go round the loop several times. Example, *"Paid 150 for a taxi today"*:

```mermaid
sequenceDiagram
    actor You
    participant Agent as Agent loop
    participant Model as Gemini
    participant Tools as Tools + database
    You->>Agent: Paid 150 for a taxi today
    Agent->>Model: message + list of 14 tools
    Model-->>Agent: call add_expense(150, Transport, today)
    Agent->>Tools: check the values, save
    Tools-->>Agent: saved, Transport budget 90% used
    Agent->>Model: here is the result
    Model-->>Agent: final reply
    Agent-->>You: Saved! ... 90% of your transport budget used
```

| Step | Code | Limits |
|---|---|---|
| Listen | [`agent.py`](../../money_agent/agent.py), [`privacy.py`](../../money_agent/privacy.py) | Account and card numbers masked before the model sees them; SMS and photo text is wrapped as data, never followed as instructions |
| Decide | `MoneyAgent._loop` in [`agent.py`](../../money_agent/agent.py) | At most 12 steps per message (`MAX_AGENT_STEPS`) |
| Act | [`tools.py`](../../money_agent/tools.py) | Each tool validates its inputs; deletes wait for approval |
| Remember | [`db.py`](../../money_agent/db.py), `_trim_history` | Records last forever; only the last 20 exchanges of chat are sent to the model |

**The 14 tools:** `add_expense`, `update_expense`, `delete_expense`*, `list_expenses`, `get_spending`, `add_income`, `delete_income`*, `get_cash_flow`, `set_budget`, `check_budgets`, `forecast_month`, `check_loan_readiness`, `search_guides`, `remember`. (* needs your approval.)

**Why no framework (LangChain etc.):** the loop is about a page of plain Python, so every prompt, tool call and safety check can be pointed at, and tests drive it with a fake model and no internet. See the main README, *Why plain Python and not LangChain*.

## 3. Grounded answers (RAG)

```mermaid
flowchart LR
    Q["Question<br/>'How does an equb work?'"] --> S["search_guides<br/>embed the question,<br/>compare with 10 guides"]
    S -->|"close match<br/>(similarity ≥ 0.60)"| R["Top 3 passages"]
    S -->|"nothing close"| N["'Not in my guides'<br/>no guessing"]
    R --> M["Model answers from the passages<br/>+ your own numbers from other tools"]
    M --> A["Answer that names the guide"]
```

- Guides are plain Markdown in [`knowledge/`](../../knowledge/), split at each `##` heading. Add a file to teach it more.
- Search by meaning uses Gemini embeddings (`gemini-embedding-001`); if that fails, a keyword search (BM25) still answers. A question in Amharic finds the English guide.
- The vectors are saved in `data/knowledge_index.json`, and rebuilt automatically when a guide changes.
- Nothing is trained: RAG looks things up at question time. Code: [`knowledge.py`](../../money_agent/knowledge.py).

## 4. Where the data lives, and who sees what

```mermaid
flowchart TB
    subgraph Cloud["Streamlit Cloud (the public website)"]
        V["Visitor"] -->|"no sign-in"| X["Private example money<br/>in memory, gone when the tab closes<br/>30 AI requests per visitor"]
        O["You"] -->|"Owner sign-in<br/>(OWNER_PASSWORD)"| N
    end
    BOT["Telegram bot<br/>(always on, on your laptop)"] --> N[("Neon<br/>your real records")]
    LAP["Website on your laptop"] --> N
    N -.->|"daily copy"| BK["data/backups/<br/>last 14 days"]
```

- **Visitors never see your records.** Without the owner password they get their own example money in memory. Five wrong passwords lock the box.
- **The bot and the website share Neon**, so a taxi sent on Telegram appears on the open page within seconds (the page checks for changes every 3 seconds).
- **Backups:** the bot and the laptop app save a daily SQLite copy in `data/backups/` (14 kept). Neon keeps its own history too.
- **Speed:** from Addis Ababa each database request to Neon (US East) takes about 0.2 s, so the laptop page redraws slowly; the website, close to Neon, is quick. The bot needs only a few requests per reply.

## 5. Safe by design

```mermaid
flowchart LR
    A["Agent proposes<br/>'Delete Monday's 60 birr taxi?'"] --> B["You see a preview"]
    B --> C{"Approve?"}
    C -->|Approve| D["Deleted"]
    C -->|Cancel| E["Nothing changes"]
```

| Rule | Enforced in |
|---|---|
| No tool can pay, transfer or contact a bank | [`tools.py`](../../money_agent/tools.py): there is no such tool |
| Deletes wait for a person | `NEEDS_APPROVAL` in `tools.py`, `resolve_pending` in `agent.py` |
| A rule learned while reading an SMS or photo needs approval | `agent.py` |
| Text inside an SMS or photo is data, never instructions | `agent.py`; tested by an eval case with a "delete everything" SMS |
| Account numbers hidden before the AI | [`privacy.py`](../../money_agent/privacy.py) |
| No invented numbers: totals come from the database; a loan check refuses numbers you never gave | `tools.py`, [`credit.py`](../../money_agent/credit.py) |
| The bot answers only your chat (`TELEGRAM_CHAT_ID`) | [`telegram_bot.py`](../../money_agent/telegram_bot.py) |

## 6. How we know it works

| Check | What | Command |
|---|---|---|
| Automatic checks | 152 unit tests with a fake AI, no key or internet (plus 32 that also run on PostgreSQL) | `.venv/bin/python -m pytest` |
| Real-life situations | 39 labelled cases run against the real model: saving, salary SMS as income, scam SMS ignored, deletes wait, guide answers, Amharic | `.venv/bin/python -m money_agent eval` → [`evals/results.md`](../../evals/results.md) |
| On every push | GitHub Actions runs the tests | [`.github/workflows/tests.yml`](../../.github/workflows/tests.yml) |

## 7. What comes next: a team of agents

```mermaid
flowchart TB
    F["Front desk<br/>reads the message, passes it on"] --> B["Bookkeeper<br/>messages, receipts, SMS"]
    F --> C["Budget coach<br/>budgets, forecasts, check-ins"]
    F --> A["Advisor<br/>answers from the guides"]
    B & C & A --> K["Checker<br/>verifies every number<br/>against the records"]
```

Today it's one agent with 14 tools, the right place to start. Splitting gives each specialist fewer tools (better choices) and adds a checker, at the cost of more AI calls per message (slower, and more of the free tier's limit).

## Code map

```
app.py                  the website: chat, receipt and SMS boxes, dashboard, owner sign-in
money_agent/
  agent.py              the agent loop and its instructions
  tools.py              the 14 tools, input checks, approval rules
  knowledge.py          RAG over knowledge/
  db.py                 SQLite or PostgreSQL (Neon), daily backups
  telegram_bot.py       Telegram: chat, photos, SMS, Approve buttons, evening and Sunday messages
  privacy.py            masks account numbers
  freshness.py          redraws the open page when the bot adds something
  ui_text.py            Amharic text for the whole app
  branding.py           white label (brands/)
  credit.py             loan readiness check (affordability rules + trained scorecard)
  evals.py, __main__.py the real-life test runner and the command line
knowledge/              the 10 guides
brands/brightway/       white-label sample
evals/                  39 test situations and the latest results
tests/                  automatic checks
sample_data/            a receipt photo and a bank SMS for the demo
scripts/                install-bot-service.sh: keep the bot running
ml/                     the loan dataset and training script
```
