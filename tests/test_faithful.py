from hisaab.faithful import amounts_in, for_model, inr, script_matches, unsupported_amounts


def test_indian_grouping():
    assert inr(3394957.26) == "Rs 33,94,957"
    assert inr(125000) == "Rs 1,25,000"
    assert inr(999) == "Rs 999"
    assert inr(-58289) == "-Rs 58,289"
    assert inr(12345678901) == "Rs 12,34,56,78,901"


def test_only_rupee_fields_are_formatted():
    out = for_model({"portfolio_value": 3394957.0, "yearly_return_xirr_pct": 15.9, "number_of_funds": 4,
                     "days_left_in_tax_year": 105, "units": 2630.5, "fee_saved_per_year": 11854.0,
                     "items": [{"value": 1000.0}]})
    assert out["portfolio_value"] == "Rs 33,94,957"
    assert out["fee_saved_per_year"] == "Rs 11,854"
    assert out["yearly_return_xirr_pct"] == 15.9 and out["number_of_funds"] == 4
    assert out["days_left_in_tax_year"] == 105 and out["units"] == 2630.5
    assert out["items"][0]["value"] == "Rs 1,000"


def test_amounts_are_read_in_any_style():
    assert amounts_in("Rs 1,25,000 and ₹58,289 and INR 300") == {125000, 58289, 300}


def test_wrong_digit_is_caught():
    tools = ['{"portfolio_value": "Rs 33,94,957"}']
    assert unsupported_amounts("Your portfolio is Rs 33,94,057.", tools) == {3394057}
    assert unsupported_amounts("Your portfolio is Rs 33,94,957.", tools) == set()


def test_tax_on_field_is_rupees_but_date_field_is_not():
    out = for_model({"tax_on_gains_booked_so_far_this_year": 4527.0, "first_units_turn_long_term_on": "2027-02-06"})
    assert out["tax_on_gains_booked_so_far_this_year"] == "Rs 4,527"


def test_reply_script_must_match_question():
    hindi = "Hindi written in Devanagari script"
    assert script_matches("इस वित्त वर्ष में आपका टैक्स-फ्री लॉन्ग-टर्म गेन Rs 1,25,000 बचा है।", hindi)
    assert script_matches("आपका yearly return (XIRR) 14.2% है। कुल वैल्यू Rs 36,78,217 है।", hindi)
    # Seen live after a Hinglish turn: Latin letters plus a stray Urdu word.
    assert not script_matches("آپکا tax-free long-term gain left this tax year Rs 1,25,000 hai.", hindi)
    assert not script_matches("Aapka tax-free gain Rs 1,25,000 bacha hai.", hindi)
    for lang in ("English", "Hinglish (Hindi in Latin letters)"):
        assert script_matches("Your HDFC Mid Cap Fund costs Rs 8,285 per year.", lang)
        assert not script_matches("आपका gain Rs 1,25,000 है।", lang)
        assert not script_matches("آپکا gain Rs 1,25,000 hai.", lang)


def test_word_that_switches_script_halfway_is_rejected():
    assert not script_matches("आपके पोर्टfolio का मूल्य Rs 36,78,217 है।", "Hindi written in Devanagari script")
    assert script_matches("आपका XIRR 14.2% है और Rs 1,25,000 बाकी है।", "Hindi written in Devanagari script")
