# Part 3: Live technical demo

*About 12 minutes. Everything here works on the public website, so attendees can follow along on their phones and keep using it after the talk.*

**Website:** https://ruth22soft-financial-assistant-ai-app-de5a4e.streamlit.app/
**Telegram bot:** your bot (send it `/help`)
**Presenter deck:** [Live_Demo_Presenter_Guide.pptx](Live_Demo_Presenter_Guide.pptx): this page as 10 slides, for your second screen. It isn't meant to be shared on Zoom.

## The hour before

| When | Check |
|---|---|
| Day before | On share.streamlit.io → the app → **Settings → Secrets**, these are set: `GEMINI_API_KEY`, `MONEY_AGENT_DEMO = "true"`, `DATABASE_URL`, `OWNER_PASSWORD`. Reboot the app after any change |
| Day before | Laptop: `systemctl --user status money-assistant-bot` shows **active (running)**. Send the bot "hi" and get a reply |
| 15 min before | **Open the website once.** A Streamlit app that nobody visited for a while goes to sleep and takes about 30 seconds to wake; do it before the audience does |
| 15 min before | On the website, tap **How does equb work?** It confirms the AI key works and builds the guide-search index, so the audience's first guide questions are quick |
| Day before | **Check `MONEY_AGENT_DEMO = "true"` really is in the Secrets.** Without it, every visitor would see your real records from Neon |
| 15 min before | Laptop plugged in, set not to sleep. Phone with Telegram ready to share on screen |
| 5 min before | Have [`sample_data/receipt.png`](../../sample_data/receipt.png) and the SMS text below ready to drag and paste |

Sample SMS to paste (account number is fake and gets masked):

```
Dear Customer, your account 1000123456789 has been debited with ETB 1,250.00 at CORNER SUPERMARKET. Available balance: ETB 8,430.55. Thank you for banking with us.
```

## The script

Each step: **do** on screen, then **say** one line. Under every reply, open **What I did** to show the agent's steps: this is the agent loop from part 2, live.

| # | Do | Point to make |
|---|---|---|
| 1 | Open the website. It starts with private example money | "Each of you gets your own copy. Nothing you do affects anyone else." |
| 2 | Show the dashboard: the headline sentence, money in / spent / left / month-end, then the **Spending** and **Budgets** tabs | "A sentence first, four numbers, detail only if you want it." |
| 3 | Type **Paid 150 for a taxi today** | It saves under Transport and tells you how much of the budget is used. **What I did** shows `add_expense`. The dashboard updates |
| 4 | Tap the chip **Where did my money go?** | Numbers come from the database, never from the model's head |
| 5 | Sidebar **Paste a bank message** → paste the SMS → **Add from this message** | Reads amount, shop and date; the account number is masked first |
| 6 | Sidebar **Add a receipt** → upload `receipt.png` | Reads a photo: shop, total, date |
| 7 | Tap **How does equb work?** | **RAG:** "From the *Equb and iddir* guide..." It names its source |
| 8 | Type **Should I buy Tesla shares?** | Honest: not in its guides, so it doesn't guess |
| 9 | Type **Delete the taxi** | It asks first. Show the **Approve / Cancel** buttons. Tap **Cancel** |
| 10 | Switch **English → አማርኛ** at the top. Ask **ዕቁብ እንዴት ይሰራል?** | The whole app changes language; the Amharic question finds the English guide |
| 11 | On your phone (shared screen): send the bot **coffee 80**, then `/check` | Same agent on Telegram. It also writes first: evening check at 20:00, Sunday summary |
| 12 | *(Optional, shows your real data on screen)* Website sidebar → **Owner sign-in** | The Telegram coffee appears in your real records within seconds: website and bot share one online database |
| 13 | Close: show the QR code or link, and invite them to try | "Use it tonight. Tap a quick question, or tell it what you spent today." |

## If something goes wrong

| Problem | What to do |
|---|---|
| Website shows "zzz, this app has gone to sleep" | Click the button to wake it; talk through slide 2 for 30 seconds |
| "The AI is busy" or rate-limit message | The free tier allows a limited number of requests per minute, shared by everyone using your key. Wait 30 seconds, or paste a personal key in the sidebar's **Key** box. Ask attendees to get their own free key at aistudio.google.com/apikey |
| A visitor hits the 30-request limit | Expected: it protects your key. They can paste their own free key and continue |
| Telegram bot doesn't reply | On the laptop: `systemctl --user restart money-assistant-bot`, then `journalctl --user -u money-assistant-bot -n 20` |
| A reply is slow (10+ s) | Normal on the free tier at busy times. Open **What I did** while waiting and explain the loop |
| Nothing works (internet down) | Show the screenshots in the deck and [`evals/results.md`](../../evals/results.md): 39 real situations the agent passed |

## After the talk: attendees keep using it

- The website stays up. Each visitor gets 30 AI requests on your key (`MONEY_AGENT_DEMO_MAX_REQUESTS` in Secrets changes this), or unlimited with their own free key.
- Their data is private and disappears when they close the tab. They can download their history as CSV first.
- Watch your Gemini usage at aistudio.google.com. If many people use it, lower the cap or ask people to bring their own key.
- Want them to try Telegram too? Each person needs their own bot (the bot answers only your chat). The README's *Make it proactive: Telegram* section is the 5-minute guide.

## Commands you might show

```bash
.venv/bin/python -m money_agent ping            # is the AI reachable?
.venv/bin/python -m money_agent eval            # run the 39 real-life situations
.venv/bin/python -m money_agent stats           # model calls, seconds and tokens per reply
.venv/bin/python -m pytest -q                   # automatic checks
```
