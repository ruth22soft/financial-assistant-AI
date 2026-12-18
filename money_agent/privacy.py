"""Mask account and card numbers before any text is sent to the AI model, and spot bank SMS."""
import re

# 8+ digits in a row that are not part of an amount like 1,250.00 (account numbers, phone numbers).
_LONG_NUMBER = re.compile(r"(?<![\d.,])\d{8,}(?![\d.,]*\d)")
# Card-style numbers written in groups: 1234 5678 9012 3456
_GROUPED_NUMBER = re.compile(r"\b\d{4}(?:[ -]\d{4}){2,}\b")


def _keep_last_four(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return "****" + digits[-4:]


# What a bank or mobile-money SMS has and a person's chat message usually doesn't: a bank verb,
# an amount with a currency, and something only a bank adds (a balance, an account number, a reference).
_BANK_VERB = re.compile(r"\b(debited|credited|deposited|withdrawn|withdrew|transferred|received|paid|payment of)\b", re.I)
_CURRENCY_AMOUNT = re.compile(r"\b(ETB|Br\.?|birr)\s*[\d,]+(?:\.\d+)?|\b[\d,]+(?:\.\d+)?\s*(ETB|birr|Br)\b", re.I)
_BANK_MARKER = re.compile(r"balance|dear customer|a/c|acct|account|ref(erence)?\b|txn|transaction|\*{2,}\d{2,}|\d{8,}", re.I)


def looks_like_bank_sms(text: str) -> bool:
    """True for a pasted or forwarded bank SMS ("...debited with ETB 1,250.00... Available balance ..."),
    false for a chat message like "Paid 200 for a taxi" or "I received 2,000 birr from Abebe"."""
    return bool(_BANK_VERB.search(text) and _CURRENCY_AMOUNT.search(text) and _BANK_MARKER.search(text))


def mask_account_numbers(text: str) -> str:
    """Replace long numbers with ****1234 so only the last four digits leave the device.

    Amounts (80.00, 1,250.00) and dates (2026-11-23, 23/11/2026) are left alone.
    """
    text = _GROUPED_NUMBER.sub(_keep_last_four, text)
    return _LONG_NUMBER.sub(_keep_last_four, text)
