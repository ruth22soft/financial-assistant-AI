from money_agent.privacy import mask_account_numbers


def test_masks_account_number_but_keeps_amount_and_date():
    sms = "Dear customer, your account 1000123456789 was debited with ETB 1,250.00 on 2026-11-23 at Bole Cafe."
    masked = mask_account_numbers(sms)
    assert "1000123456789" not in masked
    assert "****6789" in masked
    assert "ETB 1,250.00" in masked
    assert "2026-11-23" in masked


def test_masks_grouped_card_numbers_and_phone_numbers():
    assert mask_account_numbers("Card 4111 1111 1111 1234 used") == "Card ****1234 used"
    assert mask_account_numbers("Call 0911234567.") == "Call ****4567."


def test_leaves_short_numbers_alone():
    text = "Paid 80.00 birr, ref 12345, on 23/11/2026"
    assert mask_account_numbers(text) == text


from money_agent.privacy import looks_like_bank_sms  # noqa: E402


def test_spots_bank_and_mobile_money_sms():
    assert looks_like_bank_sms("Dear Customer, your account 1000123456789 has been debited with ETB 1,250.00 "
                               "at CORNER SUPERMARKET. Available balance: ETB 8,430.55.")
    assert looks_like_bank_sms("You have received ETB 2,000.00 from ABEBE K. Your balance is ETB 4,310.40.")
    assert looks_like_bank_sms("You have paid 120.00 ETB to Bole Cafe. Your transaction number is DFR12KL.")


def test_ordinary_chat_is_not_mistaken_for_an_sms():
    for text in ["Paid 200 for a taxi", "I received 2,000 birr from Abebe", "Got my salary today, 35,000 birr",
                 "How much did I spend on food this month?",
                 "Can I afford a 60,000 birr loan over 24 months? I earn 35,000."]:
        assert not looks_like_bank_sms(text), text
