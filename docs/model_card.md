# Model card: loan-readiness scorecard

*Written by `ml/train_credit_model.py`. Run it again to rebuild the model and this page.*

## What it is for

Teaching how credit-risk models work and how to explain them. The Money Assistant agent calls it as a tool (`check_loan_readiness`) and explains the result. **It is not a lending decision.**

## Data

[Statlog German Credit](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data) (Hofmann, 1994; UCI, CC BY 4.0): 1,000 past loans, 70% repaid. It is old, small and German, so it says nothing reliable about borrowers in Ethiopia today.

**Left out on purpose:** sex and marital status, age and foreign-worker status (protected characteristics); the loan amount (1990s Deutsche Mark, not comparable to birr; its effect comes in through the repayment burden instead); telephone, years at address and dependants.

## How well it works (5-fold cross-validation)

| Model | AUC | Explainable? |
|---|---|---|
| **Scorecard** (logistic regression, used by the app) | **0.765** | Exactly: points per answer |
| Gradient boosting, same features | 0.749 | Only approximately (e.g. SHAP) |
| Gradient boosting, all 20 fields incl. age, sex, amount | 0.777 | Only approximately, and uses protected data |

AUC is the chance the model ranks a repaid loan above a defaulted one (0.5 = guessing, 1.0 = perfect). Brier score of the scorecard: 0.171 (lower is better).

## Fairness check

Approval here means low or medium risk, from cross-validated predictions. Sex and age are not inputs, but other answers can stand in for them, so the rates are checked anyway.

| Group | People | Approved by model | Actually repaid |
|---|---|---|---|
| sex: female | 310 | 62% | 65% |
| sex: male | 690 | 64% | 72% |
| age: 25 and over | 851 | 66% | 72% |
| age: under 25 | 149 | 52% | 59% |

## Points per answer

The average applicant scores 500. Each answer adds or removes points; 20 points doubles the odds of repaying. A missing answer counts as average (0 points).

| Question | Answer | Points |
|---|---|---|
| checking account | no account | +21 |
| checking account | healthy balance | +2 |
| checking account | low balance | -11 |
| checking account | overdrawn | -20 |
| credit history | loans elsewhere or past problems | +14 |
| credit history | was late before | -2 |
| credit history | paying current loans on time | -5 |
| credit history | no previous loans | -13 |
| credit history | repaid all at this bank | -14 |
| purpose | home items | +4 |
| purpose | other | +1 |
| purpose | business | -1 |
| purpose | car | -4 |
| purpose | education | -7 |
| savings | unknown or no savings account | +14 |
| savings | large | +11 |
| savings | medium | +0 |
| savings | small | -6 |
| employment | 4 to 7 years | +9 |
| employment | 7 plus years | +4 |
| employment | unemployed | -2 |
| employment | 1 to 4 years | -3 |
| employment | under 1 year | -8 |
| guarantor | guarantor | +14 |
| guarantor | none | -1 |
| guarantor | co applicant | -4 |
| property | land or house | +6 |
| property | insurance or savings plan | -1 |
| property | car or other | -1 |
| property | none | -8 |
| other loans | none | +2 |
| other loans | store credit | -7 |
| other loans | bank | -10 |
| housing | own | +2 |
| housing | free | +1 |
| housing | rent | -9 |
| loans at this bank | one or none | +2 |
| loans at this bank | two or more | -3 |
| job | highly skilled or self employed | +1 |
| job | unskilled | +1 |
| job | skilled | -1 |
| loan length | up to 12 months | +9 |
| loan length | 13 to 24 months | +0 |
| loan length | 25 to 36 months | -11 |
| loan length | over 36 months | -17 |
| repayment burden | under 20 pct | +7 |
| repayment burden | 20 to 25 pct | +5 |
| repayment burden | 25 to 35 pct | +2 |
| repayment burden | over 35 pct | -5 |

## What the explanation revealed

Some answers score the opposite of what common sense expects. The bank only lent to applicants with these answers when they were strong in other ways, so the data shows only those survivors (selection bias). A black box would quietly use these patterns; the points table makes them visible. The app flags them as `data_quirk` and the agent warns about them.

| Question | Answer | Points | Why it's misleading |
|---|---|---|---|
| checking account | no account | +21 | In this old dataset, people with no current account repaid more often; that reflects who the bank chose to lend to, not a real advantage. |
| credit history | loans elsewhere or past problems | +14 | Scores well only because the bank lent to such applicants when they were strong otherwise (selection bias). |
| savings | unknown or no savings account | +14 | Means 'unknown' in the data, and scores well for reasons the data can't explain. Don't read it as 'having no savings helps'. |

**Fairness finding:** age is not an input, yet applicants under 25 are approved less often. In this data, under-25s more often rent (46% vs 13%) and have been in their job under a year or are unemployed (36% vs 21%), and fewer have the high-scoring 'no current account' answer (26% vs 42%). These answers act as stand-ins for age. A real lender would have to test and justify this.
