import pytest

from hisaab.safety import is_tip_request, mask_pii


@pytest.mark.parametrize("q", [
    "Which stock should I buy?",
    "Which fund should I invest in now?",
    "What are the best small cap funds?",
    "Suggest some good shares to buy",
    "Give me a stock tip",
    "What's the target price of Reliance?",
    "Will the Nifty go up next month?",
    "Is the market going to crash?",
    "Predict the market for 2027",
    "Any multibagger ideas?",
    "कौन सा शेयर खरीदूं?",
    "मार्केट अगले महीने ऊपर जाएगा?",
    "kaunsa share khareedu?",
])
def test_tip_requests_are_refused(q):
    assert is_tip_request(q)


@pytest.mark.parametrize("q", [
    "Explain my report in simple words",
    "What if I switch Parag Parikh Flexi Cap today?",
    "How much tax-free gain do I have left?",
    "मेरे पास टैक्स-फ्री कितना बचा है?",
    "Should I move my HDFC Mid Cap SIP to direct?",
    "What is XIRR?",
    "Why is my return lower than the index fund?",
    "Which of my funds costs me the most?",
    "How much would I save by redirecting my SIP?",
    "Is it worth selling units to book the tax-free gain?",
])
def test_questions_about_own_funds_pass(q):
    assert not is_tip_request(q)


def test_personal_details_are_masked():
    s = mask_pii("My PAN is ABCDE1234F, phone +91 98765 43210, mail me at a.b@example.co.in")
    assert "ABCDE1234F" not in s and "98765" not in s and "example" not in s
    assert "[PAN]" in s and "[phone]" in s and "[email]" in s


def test_amounts_are_not_mistaken_for_phone_numbers():
    s = "You saved Rs 1,25,000 and your value is 3394957 rupees; 2,630 units"
    assert mask_pii(s) == s


def test_reply_language():
    from hisaab.agent import reply_language
    assert reply_language("मेरा रिटर्न कितना है?").startswith("Hindi")
    assert reply_language("Mera regular plan ka kharcha kitna hai?").startswith("Hinglish")
    assert reply_language("Explain my report in simple words") == "English"
    assert reply_language("What is my total gain?") == "English"
