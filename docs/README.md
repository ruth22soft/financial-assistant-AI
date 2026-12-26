# Documentation

These docs follow the three parts of the webinar talk, in the same order as the slides.

**The slides:** [Building_an_Agentic_AI_Financial_Assistant_Ruth_Tamiru.pptx](Building_an_Agentic_AI_Financial_Assistant_Ruth_Tamiru.pptx), one deck with all three parts: business (slides 1–11), architecture and flow (12–24), then results, next steps and Q&A (25–30). The live demo happens in the browser between slides 24 and 25.

| Part of the talk | Read | What's in it |
|---|---|---|
| **1. The business side** | [1-business/](1-business/README.md) | The real-world problem, who it helps, the value for people and for banks, ways it could earn |
| **2. Architecture and flow** | [2-architecture/](2-architecture/README.md) | How the pieces fit, the agent loop, grounded answers (RAG), where data lives, safety, with diagrams |
| **3. Live technical demo** | [3-live-demo/](3-live-demo/README.md) | The demo script step by step, a checklist for the hour before, and what to do if something fails; also as a presenter deck, [Live_Demo_Presenter_Guide.pptx](3-live-demo/Live_Demo_Presenter_Guide.pptx) |
| **Questions** | [questions.md](questions.md) | Answers to the questions people ask most: what is trained, where numbers come from, why one agent |

Also here:

- [model_card.md](model_card.md): the loan scorecard's accuracy, fairness check and full points table (written by `ml/train_credit_model.py`).
- [screenshot.png](screenshot.png): the web app, used in the main README.

The main [README](../README.md) is the full reference: setup, settings, tests and every feature.

## Where each part of the talk lives in the code

| Talk | Code |
|---|---|
| Business: what people see | [`app.py`](../app.py) (website), [`money_agent/telegram_bot.py`](../money_agent/telegram_bot.py) (Telegram), [`brands/`](../brands/) (white label for a partner) |
| Architecture: how it thinks | [`money_agent/agent.py`](../money_agent/agent.py) (the loop), [`money_agent/tools.py`](../money_agent/tools.py) (14 tools), [`money_agent/knowledge.py`](../money_agent/knowledge.py) + [`knowledge/`](../knowledge/) (RAG), [`money_agent/db.py`](../money_agent/db.py) (SQLite or Neon) |
| Demo: proof it works | [`sample_data/`](../sample_data/) (receipt and SMS to try), [`evals/`](../evals/) (39 real-life test situations), [`tests/`](../tests/) (automatic checks) |
