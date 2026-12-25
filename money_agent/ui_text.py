"""The web app's words in Amharic.

The app is written in English. In Amharic mode each English text is looked up here; anything missing
falls back to English, and a test checks that nothing is missing. To improve a translation, change the
Amharic on the right. Keep the {names} in curly brackets: the app fills in numbers and names there.
Saved data (categories, income kinds) always stays in English; only what is shown changes.
"""
from __future__ import annotations

import re


def translate(text: str, lang: str, **values) -> str:
    template = AMHARIC.get(text, text) if lang == "Amharic" else text
    return template.format(**values) if values else template


AMHARIC: dict[str, str] = {
    # --- banner and page
    "Money Assistant": "የገንዘብ ረዳት",
    "Your friendly helper for everyday money. Tell it what you spend and receive, and it keeps track, "
    "watches your budgets and warns you early.":
        "የዕለት ተዕለት ገንዘብዎ ወዳጃዊ ረዳት። የሚያወጡትንና የሚያገኙትን ይንገሩት፤ ይመዘግባል፣ በጀቶችዎን ይከታተላል፣ "
        "አስቀድሞም ያስጠነቅቃል።",
    "Good morning": "እንደምን አደሩ",
    "Good afternoon": "እንደምን ዋሉ",
    "Good evening": "እንደምን አመሹ",
    "Account numbers hidden": "የሂሳብ ቁጥሮች ተደብቀዋል",
    "Asks before deleting": "ከመሰረዝ በፊት ይጠይቃል",
    "Advice from trusted guides": "ምክር ከታመኑ መመሪያዎች",
    "Can never move your money": "ገንዘብዎን ፈጽሞ ማንቀሳቀስ አይችልም",
    "Offered by {partner} · powered by Money Assistant": "በ{partner} የቀረበ · በMoney Assistant የሚሠራ",
    "You're trying the demo with **example money**. It resets when you close this page, so please don't "
    "type real bank details.":
        "ማሳያውን በ**ምሳሌ ገንዘብ** እየሞከሩ ነው። ይህን ገጽ ሲዘጉ እንደ አዲስ ይጀምራል፤ ስለዚህ እባክዎ እውነተኛ "
        "የባንክ መረጃ አያስገቡ።",
    "Changes this page, the check-ins and the Sunday summary (also on Telegram).":
        "ይህን ገጽ፣ የዕለት ፍተሻዎቹንና የእሁድ ማጠቃለያውን ይቀይራል (በቴሌግራምም ጭምር)።",

    # --- side menu
    "Add a receipt": "ደረሰኝ ያክሉ",
    "Take or choose a photo of a receipt": "የደረሰኝ ፎቶ ያንሱ ወይም ይምረጡ",
    "Anything to add? (optional)": "የሚጨምሩት ነገር አለ? (አማራጭ)",
    "e.g. work lunch": "ለምሳሌ የሥራ ምሳ",
    "Read this receipt": "ይህን ደረሰኝ አንብብ",
    "Here's a receipt": "ደረሰኝ ይኸው",
    "Paste a bank message": "የባንክ መልዕክት ይለጥፉ",
    "Copy a text message from your bank or telebirr and paste it here":
        "ከባንክዎ ወይም ከቴሌብር የመጣ የጽሑፍ መልዕክት ቀድተው እዚህ ይለጥፉ",
    "Add from this message": "ከዚህ መልዕክት ጨምር",
    "Language": "ቋንቋ",
    "Evening and Sunday messages": "የምሽትና የእሁድ መልዕክቶች",
    "Amharic": "አማርኛ",
    "English": "እንግሊዝኛ",
    "On": "በርቷል",
    "Off": "ጠፍቷል",
    "Paste the message in the box first.": "መጀመሪያ መልዕክቱን ሳጥኑ ውስጥ ይለጥፉ።",
    "Here's a message from my bank": "ከባንኬ የመጣ መልዕክት ይኸው",
    "Quick check-ins": "ፈጣን ፍተሻዎች",
    "How am I doing today?": "ዛሬ እንዴት ነኝ?",
    "Sum up my week": "ሳምንቴን አጠቃልልኝ",
    "Things I remember": "የማስታውሳቸው ነገሮች",
    "Nothing yet. If you correct me (\"That was a work lunch\"), I'll remember it for next time.":
        "እስካሁን ምንም የለም። ካረሙኝ (\"ያ የሥራ ምሳ ነበር\")፣ ለሚቀጥለው ጊዜ አስታውሰዋለሁ።",
    "Forget": "እርሳ",
    "Your own categories": "የራስዎ ምድቦች",
    "Add a category the list doesn't have. The assistant will use it straight away.":
        "ዝርዝሩ ውስጥ የሌለ ምድብ ያክሉ። ረዳቱ ወዲያውኑ ይጠቀምበታል።",
    "New category": "አዲስ ምድብ",
    "e.g. Church & Charity": "ለምሳሌ ቤተ ክርስቲያንና ምጽዋት",
    "Add": "አክል",
    "Added {category}": "{category} ታክሏል",
    "You haven't added any yet.": "እስካሁን ምንም አላከሉም።",
    "Remove": "አስወግድ",
    "Removed {category}": "{category} ተወግዷል",
    "Try with example money": "በምሳሌ ገንዘብ ይሞክሩ",
    "Fills the app with about six weeks of made-up spending, a monthly salary and budgets. "
    "It replaces what's there now.":
        "መተግበሪያውን በስድስት ሳምንት ገደማ ምናባዊ ወጪዎች፣ በወርሃዊ ደመወዝና በበጀቶች ይሞላል። አሁን ያለውን ይተካል።",
    "Your account numbers are hidden before anything is sent to the AI, and the assistant can never move money.":
        "ማንኛውም ነገር ወደ AI ከመላኩ በፊት የሂሳብ ቁጥሮችዎ ይደበቃሉ፤ ረዳቱም ገንዘብ ፈጽሞ ማንቀሳቀስ አይችልም።",

    # --- the Google key
    "Your free Google key": "ነፃ የGoogle ቁልፍዎ",
    "(optional)": "(አማራጭ)",
    "The assistant needs a free key from Google to chat. It takes about a minute: sign in with Google, "
    "click **Create API key**, and paste it here.":
        "ረዳቱ ለመወያየት ከGoogle ነፃ ቁልፍ ያስፈልገዋል። አንድ ደቂቃ ያህል ይወስዳል፦ በGoogle ይግቡ፣ "
        "**Create API key** የሚለውን ይጫኑ፣ እዚህም ይለጥፉት።",
    "You can chat right away.": "አሁኑኑ መወያየት ይችላሉ።",
    "You have {n} free questions left.": "{n} ነፃ ጥያቄዎች ቀርተውዎታል።",
    "Add your own free key to keep going without a limit.": "ያለ ገደብ ለመቀጠል የራስዎን ነፃ ቁልፍ ያክሉ።",
    "Key": "ቁልፍ",
    "Paste your key here (AIza...)": "ቁልፍዎን እዚህ ይለጥፉ (AIza...)",
    "Used only in this browser tab. It's never saved and no one else can see it.":
        "በዚህ የአሳሽ ትር ውስጥ ብቻ ያገለግላል። አይቀመጥም፤ ሌላ ማንም ሊያየው አይችልም።",
    "Using your key. It stays in this tab only.": "የእርስዎን ቁልፍ እየተጠቀምኩ ነው። በዚህ ትር ውስጥ ብቻ ይቆያል።",
    "Check my key": "ቁልፌን ፈትሽ",
    "Your key works.": "ቁልፍዎ ይሠራል።",
    "Get a free key": "ነፃ ቁልፍ ያግኙ",
    "To start chatting, I need a free key from Google. Open **Your free Google key** in the side menu: "
    "you can get one in a minute at {page} (sign in with Google, then click Create API key).":
        "ለመወያየት ከGoogle ነፃ ቁልፍ ያስፈልገኛል። በጎን ምናሌው ውስጥ **ነፃ የGoogle ቁልፍዎ** የሚለውን ይክፈቱ፤ "
        "በአንድ ደቂቃ ውስጥ ከ{page} ማግኘት ይችላሉ (በGoogle ይግቡ፣ ከዚያ Create API key የሚለውን ይጫኑ)።",
    "You've used all the free questions in this demo. To keep going, add your own free key under "
    "**Your free Google key** in the side menu (get one at {page}).":
        "በዚህ ማሳያ ያሉትን ነፃ ጥያቄዎች በሙሉ ተጠቅመዋል። ለመቀጠል በጎን ምናሌው ውስጥ **ነፃ የGoogle ቁልፍዎ** ስር "
        "የራስዎን ነፃ ቁልፍ ያክሉ (ከ{page} ያግኙት)።",
    "Google rejected that key. Copy it again from AI Studio (it usually starts with AIza) and paste the whole "
    "key under **Your free Google key**, with no spaces.":
        "Google ያንን ቁልፍ አልተቀበለውም። ከAI Studio እንደገና ይቅዱት (ብዙውን ጊዜ በAIza ይጀምራል)፤ ሙሉውን ቁልፍ "
        "ያለ ክፍተት **ነፃ የGoogle ቁልፍዎ** ስር ይለጥፉት።",
    "Sorry, I can't reach my AI helper right now. Please try again in a few minutes, or add your own free key "
    "under **Your free Google key** in the side menu.":
        "ይቅርታ፣ አሁን የAI ረዳቴን ማግኘት አልቻልኩም። እባክዎ ከጥቂት ደቂቃዎች በኋላ እንደገና ይሞክሩ፣ ወይም በጎን "
        "ምናሌው ውስጥ **ነፃ የGoogle ቁልፍዎ** ስር የራስዎን ነፃ ቁልፍ ያክሉ።",

    # --- chat
    "Chat with your assistant": "ከረዳትዎ ጋር ይወያዩ",
    "Write the way you talk. It saves, checks and explains for you.":
        "በሚናገሩበት መንገድ ይጻፉ። ይመዘግባል፣ ይፈትሻል፣ ያብራራልዎታል።",
    "your money assistant": "የገንዘብ ረዳትዎ",
    "Hi! 👋 I'm {name}. Just tell me about your money in your own words:\n\n"
    "- *Paid 200 for a taxi*\n- *Got my salary, 35,000*\n"
    "- *How much did I spend on food this month?*\n\n"
    "You can also add a receipt photo or paste a message from your bank, from the menu "
    "on the left (on a phone, tap **»** at the top left to open it).":
        "ሰላም! 👋 እኔ {name} ነኝ። ስለ ገንዘብዎ በራስዎ ቃላት ብቻ ይንገሩኝ፦\n\n"
        "- *ለታክሲ 200 ከፈልኩ*\n- *ደመወዜ ገባ፣ 35,000*\n"
        "- *በዚህ ወር ለምግብ ምን ያህል አወጣሁ?*\n\n"
        "ከግራ በኩል ካለው ምናሌ የደረሰኝ ፎቶ ማከል ወይም ከባንክዎ የመጣ መልዕክት መለጠፍም ይችላሉ "
        "(በስልክ ላይ ለመክፈት ከላይ በግራ ያለውን **»** ይንኩ)።",
    "Thinking...": "እያሰብኩ ነው...",
    "Answered in {s} seconds": "በ{s} ሰከንድ ተመልሷል",
    "What I did ({n} step)": "ያደረግሁት ({n} ደረጃ)",
    "What I did ({n} steps)": "ያደረግሁት ({n} ደረጃዎች)",
    "Please confirm before I do this": "ይህን ከማድረጌ በፊት እባክዎ ያረጋግጡ",
    "Approve": "አጽድቅ",
    "Cancel": "ይቅር",
    "Approved.": "ጸድቋል።",
    "Cancelled, nothing changed.": "ቀርቷል፤ ምንም አልተቀየረም።",
    "Try asking": "ይጠይቁ",
    "Type here, e.g. Paid 200 for a taxi": "እዚህ ይጻፉ፣ ለምሳሌ፦ ለታክሲ 200 ከፈልኩ",
    "{what}: I tried, but something was missing": "{what}፦ ሞከርኩ፣ ነገር ግን የጎደለ ነገር ነበር",
    # what the assistant did, under each reply
    "Saved {amount} birr under {category}": "{amount} ብር በ{category} ስር ተመዝግቧል",
    "spending": "ወጪ",
    "Corrected a saved payment": "የተመዘገበ ክፍያ ተስተካክሏል",
    "Asked you before deleting a payment": "ክፍያ ከመሰረዜ በፊት ጠየቅሁዎት",
    "Looked at your recent payments": "የቅርብ ጊዜ ክፍያዎችዎን ተመለከትኩ",
    "Added up your spending": "ወጪዎችዎን ደመርኩ",
    "Saved {amount} birr as money in": "{amount} ብር እንደ ገቢ ተመዝግቧል",
    "Asked you before deleting money in": "ገቢ ከመሰረዜ በፊት ጠየቅሁዎት",
    "Checked your money in and what's left": "ገቢዎንና የቀረውን ገንዘብ አየሁ",
    "Set the {category} budget to {amount} birr": "የ{category} በጀት {amount} ብር ተደርጓል",
    "Checked your budgets": "በጀቶችዎን አየሁ",
    "Worked out where this month is heading": "ወሩ ወዴት እያመራ እንደሆነ አሰላሁ",
    "Ran the loan check": "የብድር ፍተሻውን አደረግሁ",
    "Looked it up in the money guides": "በገንዘብ መመሪያዎቹ ውስጥ ፈለግሁ",
    "Remembered this for next time": "ለሚቀጥለው ጊዜ አስታወስኩት",

    # --- dashboard: month, tabs, getting started
    "Day {day} of {days} · {left} days to go": "ከ{days} ቀናት {day}ኛው ቀን · {left} ቀናት ቀርተዋል",
    "Overview": "አጠቃላይ",
    "Spending": "ወጪ",
    "Budgets": "በጀቶች",
    "History": "ታሪክ",
    "Loan check": "የብድር ፍተሻ",
    "Let's get started 👋": "እንጀምር 👋",
    "Nothing here yet. Here's how it works:": "እስካሁን እዚህ ምንም የለም። እንዲህ ይሠራል፦",
    "Tell me what you spend": "የሚያወጡትን ይንገሩኝ",
    "Type it in the chat, the way you'd text a friend: “Paid 200 for a taxi”.":
        "ለጓደኛ መልዕክት እንደሚጽፉ በቻቱ ውስጥ ይጻፉት፦ “ለታክሲ 200 ከፈልኩ”።",
    "Snap a receipt or paste a bank message": "የደረሰኝ ፎቶ ያንሱ ወይም የባንክ መልዕክት ይለጥፉ",
    "From the menu on the left. On a phone, tap » at the top left to open it.":
        "ከግራ በኩል ካለው ምናሌ። በስልክ ላይ ለመክፈት ከላይ በግራ ያለውን » ይንኩ።",
    "Set a budget": "በጀት ያስቀምጡ",
    "Say “Set my food budget to 3,000” and I'll warn you before you overspend.":
        "“የምግብ በጀቴን 3,000 አድርግ” ይበሉ፤ ከመጠን በላይ ከማውጣትዎ በፊት አስጠነቅቅዎታለሁ።",
    "Just looking? See it with example money": "እየተመለከቱ ብቻ ነው? በምሳሌ ገንዘብ ይዩት",

    # --- overview
    "You have **{amount}** left this month.": "በዚህ ወር **{amount}** ቀርቶልዎታል።",
    " and ": " እና ",
    "**{cats}** has gone over budget.": "**{cats}** ከበጀት አልፏል።",
    "**{cats}** have gone over budget.": "**{cats}** ከበጀት አልፈዋል።",
    "Careful with **{category}**: at this rate it will reach {total}, more than your {limit} budget.":
        "**{category}** ላይ ይጠንቀቁ፦ በዚህ ፍጥነት {total} ይደርሳል፤ ይህም ከ{limit} በጀትዎ ይበልጣል።",
    "Every budget is on track. Nice work!": "ሁሉም በጀቶች በትክክለኛው መንገድ ላይ ናቸው። በጣም ጥሩ!",
    "Set a budget and I'll warn you before you overspend.":
        "በጀት ያስቀምጡ፤ ከመጠን በላይ ከማውጣትዎ በፊት አስጠነቅቅዎታለሁ።",
    "Money in": "ገቢ",
    "received this month": "በዚህ ወር የገባ",
    "Money you received this month": "በዚህ ወር ያገኙት ገንዘብ",
    "Spent": "ወጪ",
    "{arrow} more than last month by now": "ካለፈው ወር በዚህ ጊዜ ከነበረው {arrow} ይበልጣል",
    "{arrow} less than last month by now": "ካለፈው ወር በዚህ ጊዜ ከነበረው {arrow} ያንሳል",
    "Last month by the same day: {amount}": "ባለፈው ወር በዚሁ ቀን፦ {amount}",
    "this month so far": "በዚህ ወር እስካሁን",
    "Spent this month so far": "በዚህ ወር እስካሁን የወጣ",
    "Left": "ቀሪ",
    "money in, minus spending": "ገቢ ሲቀነስ ወጪ",
    "more spent than came in": "ከገባው በላይ ወጥቷል",
    "Money in, minus what you spent": "ገቢ ሲቀነስ ያወጡት",
    "By month end": "በወሩ መጨረሻ",
    "spent if you keep this pace · {days} days to go": "በዚህ ፍጥነት ከቀጠሉ የሚወጣ · {days} ቀናት ቀርተዋል",
    "What you'll have spent by the end of the month if you keep going like this":
        "በዚህ ከቀጠሉ በወሩ መጨረሻ የሚያወጡት",
    "birr": "ብር",
    "Birr": "ብር",
    "{amount} birr": "{amount} ብር",
    "You've used {pct}% of this month's money": "ከዚህ ወር ገንዘብ {pct}% ተጠቅመዋል",
    "{pct}% of the month has gone": "ከወሩ {pct}% አልፏል",
    "You've spent more than came in this month.": "በዚህ ወር ከገባው በላይ አውጥተዋል።",
    "A little fast: your money is going quicker than the month.":
        "ትንሽ ፈጣን ነው፦ ገንዘብዎ ከወሩ ቀድሞ እያለቀ ነው።",
    "Good pace: your money is lasting as long as the month.": "ጥሩ ፍጥነት፦ ገንዘብዎ እስከ ወሩ መጨረሻ ይበቃል።",
    "Today": "ዛሬ",
    "The line marks today.": "መስመሩ ዛሬን ያሳያል።",
    "Where most of it goes": "አብዛኛው የሚሄድበት",
    "{amount} · {pct}% of everyday spending": "{amount} · ከዕለት ወጪ {pct}%",
    "Favourite place": "ተወዳጅ ቦታ",
    "{amount} this month": "በዚህ ወር {amount}",
    "Biggest single buy": "ትልቁ ነጠላ ግዢ",
    "What you spent each day": "በየቀኑ ያወጡት",
    "Rent and other fixed bills are left out, so your day-to-day habits are easy to see. "
    "Today is green; the dashed line is your average on days you spent.":
        "ኪራይና ሌሎች ቋሚ ክፍያዎች አልተካተቱም፤ ስለዚህ የዕለት ተዕለት ልማድዎ በቀላሉ ይታያል። የዛሬው አረንጓዴ ነው፤ "
        "ነጠብጣብ መስመሩ ወጪ ባደረጉባቸው ቀናት ያለዎት አማካይ ነው።",
    "Day": "ቀን",
    "Average on days you spent": "ወጪ ባደረጉባቸው ቀናት አማካይ",

    # --- spending
    "This week": "ይህ ሳምንት",
    "This month": "ይህ ወር",
    "Last month": "ያለፈው ወር",
    "Last 30 days": "ያለፉት 30 ቀናት",
    "No spending recorded for {period}.": "{period}፦ ምንም ወጪ አልተመዘገበም።",
    "**{amount}** spent, over {n} payments": "በ{n} ክፍያዎች **{amount}** ወጥቷል",
    "Category": "ዘርፍ",
    "% of total": "ከጠቅላላው %",
    "Purchases": "ግዢዎች",
    "The places you spent the most": "ብዙ ያወጡባቸው ቦታዎች",

    # --- budgets
    "On track": "በትክክለኛው መንገድ",
    "Getting close": "ገደቡ እየቀረበ ነው",
    "Over budget": "ከበጀት በላይ",
    "Nothing spent yet": "እስካሁን ምንም አልወጣም",
    "{pct}% used · heading for {total} birr": "{pct}% ተጠቅመዋል · ወደ {total} ብር እያመራ ነው",
    "{category}: {spent} of {limit} birr used. At this rate: about {total} birr by the end of the month.":
        "{category}፦ ከ{limit} ብር {spent} ብር ወጥቷል። በዚህ ፍጥነት በወሩ መጨረሻ {total} ብር ገደማ ይደርሳል።",
    "No budgets yet. Set one below, or just tell the assistant: “Set my food budget to 3,600”.":
        "እስካሁን በጀት የለም። ከታች ያስቀምጡ፣ ወይም ረዳቱን ብቻ ይንገሩት፦ “የምግብ በጀቴን 3,600 አድርግ”።",
    "Set or change a budget": "በጀት ያስቀምጡ ወይም ይቀይሩ",
    "Monthly limit (birr)": "ወርሃዊ ገደብ (ብር)",
    "e.g. 3,000": "ለምሳሌ 3,000",
    "Save budget": "በጀቱን አስቀምጥ",
    "{category} budget set to {amount}": "የ{category} በጀት {amount} ተደርጓል",
    "Enter a monthly limit above 0.": "ከ0 በላይ ወርሃዊ ገደብ ያስገቡ።",

    # --- history
    "Period": "ጊዜ",
    "Categories": "ዘርፎች",
    "All categories": "ሁሉም ዘርፎች",
    "Search": "ፈልግ",
    "Search a shop or note, e.g. Tomoca": "ሱቅ ወይም ማስታወሻ ይፈልጉ፣ ለምሳሌ Tomoca",
    "{n} payments · {amount}": "{n} ክፍያዎች · {amount}",
    "Date": "ቀን",
    "Where": "የት",
    "Added from": "ምንጭ",
    "Note": "ማስታወሻ",
    "From": "ከማን",
    "Type": "ዓይነት",
    "💬 Chat": "💬 ቻት",
    "📱 Telegram": "📱 ቴሌግራም",
    "This replaces all {n} of your own records with made-up ones. A copy is saved first in data/backups.":
        "ይህ ያስገቧቸውን {n} መዝገቦች በሙሉ በምናባዊ ይተካል። መጀመሪያ ቅጂ በ data/backups ውስጥ ይቀመጣል።",
    "Replace": "ተካ",
    "Couldn't reach the online database. Check DATABASE_URL and the internet connection, then reload the page.":
        "የኦንላይን ዳታቤዙን ማግኘት አልተቻለም። DATABASE_URL እና የኢንተርኔት ግንኙነቱን ያረጋግጡ፣ ከዚያ ገጹን እንደገና ይጫኑ።",
    "Signed in: these are your own records.": "ገብተዋል፦ እነዚህ የራስዎ መዝገቦች ናቸው።",
    "Sign out": "ውጣ",
    "Owner sign-in": "የባለቤት መግቢያ",
    "Password": "የይለፍ ቃል",
    "Open my records": "መዝገቦቼን ክፈት",
    "Too many tries. Close the page and try again later.": "በጣም ብዙ ሙከራ። ገጹን ዘግተው ቆይተው እንደገና ይሞክሩ።",
    "That password isn't right.": "የይለፍ ቃሉ ትክክል አይደለም።",
    "✉️ Bank SMS": "✉️ የባንክ መልዕክት",
    "🧾 Receipt": "🧾 ደረሰኝ",
    "🧪 Example": "🧪 ምሳሌ",
    "Download (opens in Excel)": "አውርድ (በExcel ይከፈታል)",

    # --- loan check
    "**Can I afford it?** {amount} birr, paid back over {months} months":
        "**አቅሜ ይችላል?** {amount} ብር፣ በ{months} ወራት የሚመለስ",
    "Low risk": "ዝቅተኛ ስጋት",
    "Medium risk": "መካከለኛ ስጋት",
    "High risk": "ከፍተኛ ስጋት",
    "Not affordable": "አቅም አይፈቅድም",
    "Chance of paying it back": "የመመለስ ዕድል",
    "Monthly payment (birr)": "ወርሃዊ ክፍያ (ብር)",
    "Of your spare money": "ከትርፍ ገንዘብዎ",
    "Score (average: 500)": "ነጥብ (አማካይ፦ 500)",
    "**Why?** What helped and what held it back": "**ለምን?** የረዳውና ወደ ኋላ የያዘው",
    "helps": "ይረዳል",
    "hurts": "ይጎዳል",
    "Each bar shows exactly how many points that answer added or took away.":
        "እያንዳንዱ አሞሌ ያ መልስ ስንት ነጥብ እንደጨመረ ወይም እንደቀነሰ በትክክል ያሳያል።",
    "{n} points": "{n} ነጥብ",
    "Show as a list": "እንደ ዝርዝር አሳይ",
    "About": "ስለ",
    "Your answer": "መልስዎ",
    "Points": "ነጥቦች",
    "What would help: {amount} birr over {months} months would be {verdict}, a {pct}% chance of paying it back.":
        "የሚረዳው፦ {amount} ብር በ{months} ወራት ቢሆን {verdict} ይሆን ነበር፤ የመመለስ ዕድሉ {pct}% ነው።",
    "This is a learning tool built from old example loans, not a bank's decision.":
        "ይህ ከድሮ የምሳሌ ብድሮች የተሠራ የመማሪያ መሣሪያ ነው፤ የባንክ ውሳኔ አይደለም።",
    "How this check works": "ይህ ፍተሻ እንዴት እንደሚሠራ",
    # the scorecard's questions
    "Bank balance": "የባንክ ቀሪ ሂሳብ",
    "Past loans": "ያለፉ ብድሮች",
    "What the loan is for": "ብድሩ ለምን እንደሆነ",
    "Savings": "ቁጠባ",
    "Time in your job": "በሥራዎ የቆዩበት ጊዜ",
    "Someone backing you": "ዋስ የሚሆንዎ ሰው",
    "Things you own": "ያለዎት ንብረት",
    "Other repayments": "ሌሎች የሚከፍሏቸው ብድሮች",
    "Your home": "መኖሪያዎ",
    "Loans with this lender": "ከዚህ አበዳሪ ያሉ ብድሮች",
    "Kind of work": "የሥራ ዓይነት",
    "How long the loan is": "የብድሩ ርዝመት",
    "Monthly payment vs. spare money": "ወርሃዊ ክፍያ ከትርፍ ገንዘብ አንጻር",
}

# The scorecard's answers (credit.FEATURES levels).
ANSWERS_AM = {
    "overdrawn": "ከሂሳቡ በላይ የወጣ", "low_balance": "ትንሽ ቀሪ ሂሳብ", "healthy_balance": "ጥሩ ቀሪ ሂሳብ",
    "no_account": "ሂሳብ የለም",
    "no_previous_loans": "ከዚህ በፊት ብድር የለም", "repaid_all_at_this_bank": "እዚህ የወሰዱትን ሁሉ መልሰዋል",
    "paying_current_loans_on_time": "ያሉ ብድሮችን በጊዜ እየከፈሉ ነው", "was_late_before": "ከዚህ በፊት አዘግይተዋል",
    "loans_elsewhere_or_past_problems": "ሌላ ቦታ ብድር ወይም ያለፉ ችግሮች",
    "car": "መኪና", "home_items": "የቤት ዕቃዎች", "education": "ትምህርት", "business": "ንግድ", "other": "ሌላ",
    "unknown_or_no_savings_account": "አይታወቅም ወይም የቁጠባ ሂሳብ የለም", "small": "ትንሽ", "medium": "መካከለኛ",
    "large": "ብዙ",
    "unemployed": "ሥራ የለም", "under_1_year": "ከ1 ዓመት በታች", "1_to_4_years": "ከ1 እስከ 4 ዓመት",
    "4_to_7_years": "ከ4 እስከ 7 ዓመት", "7_plus_years": "ከ7 ዓመት በላይ",
    "none": "የለም", "co_applicant": "አብሮ አመልካች", "guarantor": "ዋስ",
    "land_or_house": "መሬት ወይም ቤት", "insurance_or_savings_plan": "ኢንሹራንስ ወይም የቁጠባ ዕቅድ",
    "car_or_other": "መኪና ወይም ሌላ",
    "bank": "ባንክ", "store_credit": "የሱቅ ዱቤ",
    "rent": "ኪራይ", "own": "የራስ", "free": "በነፃ",
    "one_or_none": "አንድ ወይም የለም", "two_or_more": "ሁለት ወይም ከዚያ በላይ",
    "unskilled": "ልዩ ሙያ የማይጠይቅ", "skilled": "ሙያ ያለው", "highly_skilled_or_self_employed": "ከፍተኛ ሙያ ወይም የግል ሥራ",
    "up_to_12_months": "እስከ 12 ወር", "13_to_24_months": "ከ13 እስከ 24 ወር", "25_to_36_months": "ከ25 እስከ 36 ወር",
    "over_36_months": "ከ36 ወር በላይ",
    "under_20_pct": "ከ20% በታች", "20_to_25_pct": "ከ20 እስከ 25%", "25_to_35_pct": "ከ25 እስከ 35%",
    "over_35_pct": "ከ35% በላይ",
}

CATEGORIES_AM = {
    "Food & Drinks": "ምግብና መጠጥ", "Groceries": "የቤት ሸቀጦች", "Transport": "ትራንስፖርት",
    "Rent & Utilities": "ኪራይና የአገልግሎት ክፍያዎች", "Airtime & Internet": "የአየር ሰዓትና ኢንተርኔት", "Health": "ጤና",
    "Shopping": "ግብይት", "Entertainment": "መዝናኛ", "Education": "ትምህርት", "Business": "ንግድ",
    "Family & Gifts": "ቤተሰብና ስጦታ", "Other": "ሌሎች",
}
INCOME_KINDS_AM = {"Salary": "ደመወዝ", "Business": "ንግድ", "Money received": "የተቀበሉት ገንዘብ", "Other": "ሌላ"}

# Gregorian months and weekdays (Monday first), as they are said in Amharic.
MONTHS_AM = ["ጃንዋሪ", "ፌብሩዋሪ", "ማርች", "ኤፕሪል", "ሜይ", "ጁን", "ጁላይ", "ኦገስት", "ሴፕቴምበር", "ኦክቶበር",
             "ኖቬምበር", "ዲሴምበር"]
WEEKDAYS_AM = ["ሰኞ", "ማክሰኞ", "ረቡዕ", "ሐሙስ", "ዓርብ", "ቅዳሜ", "እሁድ"]
_MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# The question chips. Label -> the question sent to the assistant (in Amharic, so it answers in Amharic).
QUICK_QUESTIONS_AM = [
    {"ገንዘቤ የት ሄደ?": "በዚህ ወር ገንዘቤ የት ሄደ?",
     "በበጀቴ ውስጥ ነኝ?": "በዚህ ወር በጀቶቼን እየጠበቅሁ ነው?"},
    {"የአደጋ ጊዜ ቁጠባ": "በማገኘውና በማወጣው መሠረት የአደጋ ጊዜ ቁጠባ እንዴት ልገነባ እችላለሁ?",
     "ዕቁብ እንዴት ይሠራል?": "ዕቁብ እንዴት ይሠራል?",
     "መረጃዬ ሚስጥራዊ ነው?": "መረጃዬ ሚስጥራዊ ነው?"},
]


def approval_text(summary: str, lang: str) -> str:
    """The approval box line, e.g. "Delete this payment: 350 birr, Tomoca, Food & Drinks, 18 Nov 2026"."""
    if lang != "Amharic":
        return summary
    for en, am in (("Delete this payment: ", "ይህን ክፍያ ልሰርዝ፦ "), ("Delete this money in: ", "ይህን ገቢ ልሰርዝ፦ "),
                   ("Remember ", "ላስታውስ፦ "), ("Deleted: ", "ተሰርዟል፦ "), ("Kept: ", "አልተሰረዘም፦ "),
                   ("Deleted money in: ", "የተሰረዘ ገቢ፦ "), ("Kept money in: ", "ያልተሰረዘ ገቢ፦ "),
                   ("Remembered: ", "ተመዝግቧል፦ "), ("Not saved: ", "አልተቀመጠም፦ ")):
        if summary.startswith(en):
            summary = am + summary[len(en):]
    summary = re.sub(r"(\d) birr\b", r"\1 ብር", summary)
    for en, am in {**CATEGORIES_AM, **INCOME_KINDS_AM}.items():
        summary = summary.replace(f", {en}", f", {am}").replace(f" {en} ", f" {am} ")
    return re.sub(r"\b(\d{1,2}) (" + "|".join(_MONTH_ABBR) + r") (\d{4})\b",
                  lambda m: f"{m[1]} {MONTHS_AM[_MONTH_ABBR.index(m[2])]} {m[3]}", summary)


def rule_text(rule: str, lang: str) -> str:
    """The loan check's affordability rules (credit.py), in Amharic when chosen."""
    if lang != "Amharic":
        return rule
    if rule.startswith("Spending is equal to or above income"):
        return "ወጪው ከገቢው እኩል ወይም በላይ ነው፤ ስለዚህ ብድር የሚመለስበት የሚቀር ገንዘብ የለም።"
    m = re.match(r"The repayment would take (\d+)% of the money left each month; the limit is (\d+)%", rule)
    if m:
        return f"ክፍያው በየወሩ ከሚቀረው ገንዘብ {m[1]}% ይወስዳል፤ ገደቡ {m[2]}% ነው።"
    return rule


# Why a new category couldn't be added or removed (tools.Ledger.add_category / remove_category).
_CATEGORY_PROBLEMS_AM = [
    (r"Give the category a name of at least 2 letters\.", "ምድቡን ቢያንስ 2 ፊደል ያለው ስም ይስጡት።"),
    (r"Keep the name short: up to (\d+) characters\.", "ስሙን ያሳጥሩት፦ እስከ {0} ፊደል።"),
    (r"Use letters, numbers, spaces and & only\.", "ፊደሎችን፣ ቁጥሮችን፣ ክፍተትና & ብቻ ይጠቀሙ።"),
    (r"'(.+)' is already a category\.", "«{0}» ቀድሞውኑ ምድብ ነው።"),
    (r"You can add up to (\d+) categories of your own\.", "የራስዎን ምድቦች እስከ {0} ድረስ ማከል ይችላሉ።"),
    (r"'(.+)' is used by (\d+) saved payment\(s\)\. Move them to another category first\.",
     "«{0}» በ{1} የተመዘገቡ ክፍያዎች ላይ ተጠቅሟል። መጀመሪያ ወደ ሌላ ምድብ ያዛውሯቸው።"),
]


def category_problem(message: str, lang: str) -> str:
    """The reason a category change was refused, in Amharic when chosen."""
    if lang != "Amharic":
        return message
    for pattern, am in _CATEGORY_PROBLEMS_AM:
        m = re.fullmatch(pattern, message)
        if m:
            return am.format(*m.groups())
    return message
