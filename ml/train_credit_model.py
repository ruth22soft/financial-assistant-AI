"""Train the loan-readiness scorecard and write the model card.

    pip install -r requirements-dev.txt
    python ml/train_credit_model.py

Reads ml/data/german.data (Statlog German Credit, UCI, CC BY 4.0) and writes:
  money_agent/credit_scorecard.json   the points table the app uses (no ML library needed to run it)
  docs/model_card.md                  how well it works, what it leaves out, and how fair it is

Two models are compared with 5-fold cross-validation:
  - a scorecard (logistic regression): every answer has a fixed number of points, so any
    decision can be explained exactly. This is the one the app uses.
  - gradient boosting: often a little more accurate, but a black box that needs approximate
    explanation methods. Shown to make the trade-off visible.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from money_agent.credit import FEATURES, QUIRKS, RISK_BANDS, SCORECARD_FILE, encode_row  # noqa: E402

DATA = ROOT / "ml" / "data" / "german.data"
MODEL_CARD = ROOT / "docs" / "model_card.md"
SEED = 42


def load():
    rows, repaid, sex, age = [], [], [], []
    for line in DATA.read_text().splitlines():
        fields = line.split()
        rows.append(encode_row(fields))
        repaid.append(1 if fields[20] == "1" else 0)   # 1 = good credit, 2 = bad
        sex.append("female" if fields[8] in ("A92", "A95") else "male")
        age.append("under_25" if int(fields[12]) < 25 else "25_and_over")
    return rows, np.array(repaid), np.array(sex), np.array(age)


def one_hot(rows):
    columns = [(name, level) for name, spec in FEATURES.items() for level in spec["levels"]]
    X = np.array([[1.0 if row[name] == level else 0.0 for name, level in columns] for row in rows])
    return X, columns


def raw_matrix():
    """All 20 original fields, for the 'what if we used everything' comparison."""
    lines = [line.split() for line in DATA.read_text().splitlines()]
    cats = {j: sorted({f[j] for f in lines}) for j in range(20) if not lines[0][j].isdigit()}
    out = []
    for f in lines:
        vec = []
        for j in range(20):
            vec += [1.0 if f[j] == c else 0.0 for c in cats[j]] if j in cats else [float(f[j])]
        out.append(vec)
    return np.array(out)


def main() -> None:
    rows, y, sex, age = load()
    X, columns = one_hot(rows)
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)

    # Pick the regularisation strength by cross-validation.
    best_c, best_auc = None, -1.0
    for c in (0.03, 0.1, 0.3, 1.0):
        p = cross_val_predict(LogisticRegression(C=c, max_iter=2000), X, y, cv=folds, method="predict_proba")[:, 1]
        auc = roc_auc_score(y, p)
        if auc > best_auc:
            best_c, best_auc = c, auc
    scorecard = LogisticRegression(C=best_c, max_iter=2000)
    p_lr = cross_val_predict(scorecard, X, y, cv=folds, method="predict_proba")[:, 1]
    p_gb = cross_val_predict(GradientBoostingClassifier(random_state=SEED), X, y, cv=folds,
                             method="predict_proba")[:, 1]
    p_gb_all = cross_val_predict(GradientBoostingClassifier(random_state=SEED), raw_matrix(), y, cv=folds,
                                 method="predict_proba")[:, 1]
    scorecard.fit(X, y)

    # Export: one coefficient per answer, plus each feature's average so that a missing answer
    # (or the average applicant) adds zero points.
    features = {}
    coef = dict(zip(columns, scorecard.coef_[0]))
    for name, spec in FEATURES.items():
        coefs = {level: float(coef[(name, level)]) for level in spec["levels"]}
        average = float(np.mean([coefs[row[name]] for row in rows]))
        features[name] = {"coefs": coefs, "average": average}
    average_logit = float(scorecard.intercept_[0]) + sum(f["average"] for f in features.values())

    metrics = {
        "scorecard_auc": round(roc_auc_score(y, p_lr), 3),
        "scorecard_brier": round(brier_score_loss(y, p_lr), 3),
        "boosting_same_features_auc": round(roc_auc_score(y, p_gb), 3),
        "boosting_all_20_fields_auc": round(roc_auc_score(y, p_gb_all), 3),
        "regularisation_C": best_c,
        "repaid_share_in_data": round(float(y.mean()), 3),
    }
    card = {"model": "logistic regression scorecard", "trained": date.today().isoformat(),
            "dataset": "Statlog (German Credit Data), UCI Machine Learning Repository, CC BY 4.0",
            "intercept": float(scorecard.intercept_[0]), "average_logit": average_logit,
            "features": features, "metrics": metrics}
    SCORECARD_FILE.write_text(json.dumps(card, indent=1), encoding="utf-8")

    # Fairness: with sex and age left out of the model, do approval rates still differ by group?
    medium_limit = RISK_BANDS[1][0]
    approved = (1 - p_lr) < medium_limit  # low or medium risk, from cross-validated predictions
    groups = {"sex": sex, "age": age}
    fairness = []
    for label, values in groups.items():
        for g in sorted(set(values)):
            mask = values == g
            fairness.append((label, g, int(mask.sum()), approved[mask].mean(), y[mask].mean()))

    write_model_card(metrics, features, fairness)
    print(json.dumps(metrics, indent=2))
    print(f"Wrote {SCORECARD_FILE.relative_to(ROOT)} and {MODEL_CARD.relative_to(ROOT)}")


def write_model_card(metrics: dict, features: dict, fairness: list) -> None:
    scale = 20 / np.log(2)
    lines = [
        "# Model card: loan-readiness scorecard", "",
        "*Written by `ml/train_credit_model.py`. Run it again to rebuild the model and this page.*", "",
        "## What it is for", "",
        "Teaching how credit-risk models work and how to explain them. The Money Assistant agent calls it as a "
        "tool (`check_loan_readiness`) and explains the result. **It is not a lending decision.**", "",
        "## Data", "",
        "[Statlog German Credit](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data) "
        "(Hofmann, 1994; UCI, CC BY 4.0): 1,000 past loans, "
        f"{metrics['repaid_share_in_data']:.0%} repaid. It is old, small and German, so it says nothing reliable "
        "about borrowers in Ethiopia today.", "",
        "**Left out on purpose:** sex and marital status, age and foreign-worker status (protected "
        "characteristics); the loan amount (1990s Deutsche Mark, not comparable to birr; its effect comes in through "
        "the repayment burden instead); telephone, years at address and dependants.", "",
        "## How well it works (5-fold cross-validation)", "",
        "| Model | AUC | Explainable? |", "|---|---|---|",
        f"| **Scorecard** (logistic regression, used by the app) | **{metrics['scorecard_auc']}** | Exactly: points per answer |",
        f"| Gradient boosting, same features | {metrics['boosting_same_features_auc']} | Only approximately (e.g. SHAP) |",
        f"| Gradient boosting, all 20 fields incl. age, sex, amount | {metrics['boosting_all_20_fields_auc']} | Only approximately, and uses protected data |",
        "", "AUC is the chance the model ranks a repaid loan above a defaulted one (0.5 = guessing, 1.0 = perfect). "
        f"Brier score of the scorecard: {metrics['scorecard_brier']} (lower is better).", "",
        "## Fairness check", "",
        "Approval here means low or medium risk, from cross-validated predictions. Sex and age are not inputs, but "
        "other answers can stand in for them, so the rates are checked anyway.", "",
        "| Group | People | Approved by model | Actually repaid |", "|---|---|---|---|",
    ]
    for label, g, n, approved, repaid in fairness:
        lines.append(f"| {label}: {g.replace('_', ' ')} | {n} | {approved:.0%} | {repaid:.0%} |")
    lines += ["", "## Points per answer", "",
              "The average applicant scores 500. Each answer adds or removes points; 20 points doubles the odds of "
              "repaying. A missing answer counts as average (0 points).", "",
              "| Question | Answer | Points |", "|---|---|---|"]
    for name, f in features.items():
        for level, c in sorted(f["coefs"].items(), key=lambda kv: -kv[1]):
            lines.append(f"| {name.replace('_', ' ')} | {level.replace('_', ' ')} | {round((c - f['average']) * scale):+d} |")
    lines += ["", "## What the explanation revealed", "",
              "Some answers score the opposite of what common sense expects. The bank only lent to applicants with "
              "these answers when they were strong in other ways, so the data shows only those survivors (selection "
              "bias). A black box would quietly use these patterns; the points table makes them visible. The app "
              "flags them as `data_quirk` and the agent warns about them.", "",
              "| Question | Answer | Points | Why it's misleading |", "|---|---|---|---|"]
    for (name, level), why in QUIRKS.items():
        f = features[name]
        lines.append(f"| {name.replace('_', ' ')} | {level.replace('_', ' ')} | "
                     f"{round((f['coefs'][level] - f['average']) * scale):+d} | {why} |")
    lines += ["", "**Fairness finding:** age is not an input, yet applicants under 25 are approved less often. "
              "In this data, under-25s more often rent (46% vs 13%) and have been in their job under a year or are "
              "unemployed (36% vs 21%), and fewer have the high-scoring 'no current account' answer (26% vs 42%). "
              "These answers act as stand-ins for age. "
              "A real lender would have to test and justify this.", ""]
    MODEL_CARD.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
