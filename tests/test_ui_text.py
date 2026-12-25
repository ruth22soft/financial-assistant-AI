"""The Amharic page: every English text the app shows has an Amharic version, with the same {names}."""
import ast
import re
from pathlib import Path

from money_agent import branding, config, credit, ui_text

APP = Path(__file__).resolve().parent.parent / "app.py"


def _app_texts() -> set[str]:
    """Every literal passed to tr(...) in app.py, plus the labels it passes through tr from its tables."""
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    texts = {n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "tr" and n.args and isinstance(n.args[0], ast.Constant)}
    tables = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                tables[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    texts |= {label for _, _, label in tables["STATUS"].values()}
    texts |= {label for _, _, label in tables["VERDICT"].values()}
    texts |= set(tables["FACTOR_NAMES"].values()) | set(tables["PERIODS"]) | set(tables["SOURCES"].values())
    texts |= {name.split(": ", 1)[1] for name in tables["TABS"]}
    texts |= set(tables["PREFERENCES"].values()) | set(tables["PREFERENCE_VALUES"].values())
    texts |= {"Where", "Note", "Added from"}  # history table columns, translated in a loop
    brand = branding.Brand()
    return texts | {brand.app_title, brand.tagline}


def test_every_text_has_amharic():
    missing = sorted(t for t in _app_texts() if t not in ui_text.AMHARIC)
    assert not missing, f"add these to money_agent/ui_text.py: {missing}"


def test_amharic_keeps_the_same_blanks():
    for en, am in ui_text.AMHARIC.items():
        assert set(re.findall(r"{(\w+)}", en)) == set(re.findall(r"{(\w+)}", am)), en


def test_tables_cover_the_data():
    assert set(ui_text.CATEGORIES_AM) == set(config.CATEGORIES)
    assert set(ui_text.INCOME_KINDS_AM) == set(config.INCOME_KINDS)
    levels = {level for feature in credit.FEATURES.values() for level in feature["levels"]}
    assert levels <= set(ui_text.ANSWERS_AM)
    assert len(ui_text.MONTHS_AM) == 12 and len(ui_text.WEEKDAYS_AM) == 7


def test_translate_falls_back_to_english():
    assert ui_text.translate("Spent", "Amharic") == "ወጪ"
    assert ui_text.translate("Spent", "English") == "Spent"
    assert ui_text.translate("{amount} birr", "Amharic", amount="1,200") == "1,200 ብር"
    assert ui_text.translate("Not in the table", "Amharic") == "Not in the table"


def test_approval_and_rule_lines_in_amharic():
    line = ui_text.approval_text("Delete this payment: 350 birr, Tomoca, Food & Drinks, 18 Nov 2026", "Amharic")
    assert line == "ይህን ክፍያ ልሰርዝ፦ 350 ብር, Tomoca, ምግብና መጠጥ, 18 ኖቬምበር 2026"
    assert ui_text.approval_text("Delete this payment: 350 birr", "English") == "Delete this payment: 350 birr"
    # after the tap: "Deleted: ..." / "Kept: ..." (agent._outcome)
    assert ui_text.approval_text("Deleted: 350 birr, Tomoca, Food & Drinks, 18 Nov 2026", "Amharic") == \
        "ተሰርዟል፦ 350 ብር, Tomoca, ምግብና መጠጥ, 18 ኖቬምበር 2026"
    assert ui_text.approval_text("Kept: 350 birr", "Amharic").startswith("አልተሰረዘም፦ ")
    rule = "The repayment would take 64% of the money left each month; the limit is 50%."
    assert ui_text.rule_text(rule, "Amharic") == "ክፍያው በየወሩ ከሚቀረው ገንዘብ 64% ይወስዳል፤ ገደቡ 50% ነው።"


def test_category_problems_in_amharic():
    assert ui_text.category_problem("'Car' is already a category.", "Amharic") == "«Car» ቀድሞውኑ ምድብ ነው።"
    assert ui_text.category_problem("Keep the name short: up to 30 characters.", "Amharic") == "ስሙን ያሳጥሩት፦ እስከ 30 ፊደል።"
    assert ui_text.category_problem("'Car' is used by 3 saved payment(s). Move them to another category first.",
                                    "Amharic").startswith("«Car» በ3 ")
    assert ui_text.category_problem("'Car' is already a category.", "English") == "'Car' is already a category."
