# Part 1: The business side

*For a non-technical audience. Slides: cover → problem → who it helps → the idea → business value → ways it could earn.*

## The problem

Ask a room: *"How much did you spend on transport last month?"* Almost nobody knows.

- **Nobody keeps the notebook.** Writing down every taxi and coffee is tedious, so people stop after a week.
- **Money is scattered.** Cash, bank SMS, mobile money (telebirr, M-Pesa), paper receipts, equb contributions. There is no single picture.
- **Help comes too late.** You find out you overspent at month end, when it can't be fixed.

## Who it helps

| Who | What they get |
|---|---|
| Individuals and families | See where the salary goes, stay inside a budget, build an emergency fund |
| Small traders | Keep shop money and home money apart without a bookkeeper |
| Irregular earners (drivers, freelancers) | Plan a month when income comes in waves |
| Partners: banks, microfinance institutions, fintechs | A useful daily coach inside channels their customers already use, under their own brand |

## The idea in one sentence

An assistant that keeps the books for you: tell it what you spent the way you'd tell a friend, send a receipt photo or forward a bank SMS, and it records everything, watches your budget, warns you early and answers money questions from a trusted guide library.

## What makes it useful, not just clever

- **No forms.** You write "taxi 60" and it's saved under Transport.
- **Where people already are.** Telegram on any phone, plus a website. No app to install.
- **English or Amharic**, on the website and on Telegram.
- **It speaks first.** An evening budget check (20:00) and a Sunday summary, without being asked. `/off` pauses them.
- **Advice you can check.** Money questions are answered from ten guides written for life in Ethiopia (equb, iddir, telebirr safety, holidays, irregular income), and the answer names the guide. If the guides don't cover it, it says so instead of guessing.
- **Safe.** It can't move money, asks before deleting anything, and hides account numbers before the AI sees them.

## Business value

| For | Value |
|---|---|
| People | Minutes a week instead of a notebook. Warnings before the money is gone |
| Banks and MFIs | A daily reason for customers to engage; financial education at scale; a clearer picture of customers' cash flow (with consent) |
| Small businesses | Clean income and spending records without hiring a bookkeeper |

**Low cost to run:** it runs on Google Gemini's free tier and Telegram today. The language model is called through a standard API, so it can switch to a paid tier, another provider or a local model (Ollama) without rewriting the app.

## Ways it could become a business (ideas, not built)

1. **Free for individuals, paid extras:** family budgets, savings goals, export for tax time.
2. **White label for banks and MFIs:** their name, colours and product guides. A working sample is in [`brands/brightway/`](../../brands/brightway/) (Brightway Bank, a made-up bank): set `MONEY_AGENT_BRAND=brightway`.
3. **Small-business plan:** shop and home money apart, simple monthly statements.
4. **Financial literacy programmes:** NGOs and employers sponsor access for the people they serve.

## What's real today, and what isn't

| Real, in this repo | Not built yet |
|---|---|
| Chat, receipt photo and bank SMS input; income and spending; budgets and forecasts; ten guides; English and Amharic; Telegram with evening and Sunday messages; online records (Neon) shared by website and bot; owner sign-in; white-label sample; 39 test situations | Payments, savings goals, family accounts, voice notes, a team of specialist agents, any bank integration |
