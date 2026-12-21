import pytest

from notice_agent.masking import mask, unmask, verhoeff_valid


def with_check_digit(first_eleven: str) -> str:
    """Build a valid Verhoeff number by trying each final digit."""
    for d in "0123456789":
        if verhoeff_valid(first_eleven + d):
            return first_eleven + d
    raise AssertionError("no check digit found")


AADHAAR = with_check_digit("23456789012")
PAN = "ABCDE1234F"


def test_pan_is_masked():
    masked, mapping = mask(f"PAN: {PAN}")
    assert PAN not in masked
    assert masked == "PAN: [PAN_1]"
    assert mapping == {"[PAN_1]": PAN}


def test_same_pan_twice_gets_same_token_even_in_lowercase():
    masked, mapping = mask(f"{PAN} and again {PAN.lower()}")
    assert masked == "[PAN_1] and again [PAN_1]"
    assert len(mapping) == 1


def test_pan_inside_pdf_password_is_masked():
    masked, _ = mask("Password: abcde1234f01012000")
    assert "abcde1234f" not in masked.lower()
    assert "[PAN_1]01012000" in masked


@pytest.mark.parametrize("amount", ["1,23,45,678", "12,34,56,78,901", "8,400", "28000"])
def test_rupee_amounts_are_never_masked(amount):
    text = f"Demand payable: Rs. {amount}"
    assert mask(text)[0] == text


def test_valid_aadhaar_is_masked_grouped_and_plain():
    grouped = f"{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}"
    masked, _ = mask(f"Aadhaar {grouped}; again {AADHAAR}")
    assert masked == "Aadhaar [AADHAAR_1]; again [AADHAAR_1]"


def test_twelve_digits_failing_checksum_are_left_alone():
    invalid = AADHAAR[:-1] + str((int(AADHAAR[-1]) + 1) % 10)
    assert not verhoeff_valid(invalid)
    text = f"Acknowledgement {invalid}"
    assert mask(text)[0] == text


def test_account_number_masked_only_after_keyword():
    masked, _ = mask("Refund to A/c No: 50100234567891 via ECS. Ref 50100234567891")
    assert masked == "Refund to A/c No: [ACCOUNT_1] via ECS. Ref 50100234567891"


def test_mobile_and_email_are_masked():
    masked, _ = mask("Contact +91 9876543210 or priya.s@example.com")
    assert masked == "Contact [MOBILE_1] or [EMAIL_1]"


def test_known_names_are_masked_case_insensitively():
    masked, _ = mask("Dear PRIYA SHARMA, Priya Sharma's return...", known_values=["Priya Sharma"])
    assert masked == "Dear [NAME_1], [NAME_1]'s return..."


def test_text_without_pii_is_unchanged():
    text = "Income from other sources: taxpayer 12,000; department 40,000. Difference 28,000."
    assert mask(text) == (text, {})


def test_mask_then_unmask_round_trips():
    text = (
        f"Priya Sharma (PAN {PAN}, Aadhaar {AADHAAR}) A/c 501002345678 "
        "phone 9876543210, demand Rs. 1,23,456"
    )
    masked, mapping = mask(text, known_values=["Priya Sharma"])
    for original in mapping.values():
        assert original not in masked
    assert unmask(masked, mapping) == text


def test_digits_inside_a_reference_number_are_not_a_mobile():
    # Found by the synthetic notices: the DIN was being masked as a phone number.
    text = "DIN: CPC/2526/G22/7814055142"
    assert mask(text)[0] == text
