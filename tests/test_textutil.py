from voiceaudit.textutil import digit_runs, luhn_ok, negated, redact


def test_digit_runs_written_and_grouped():
    assert digit_runs("card 4242 4242 4242 4242 ok") == ["4242424242424242"]
    assert digit_runs("4242-4242-4242-4242") == ["4242424242424242"]


def test_digit_runs_spoken_and_double_triple():
    assert digit_runs("four two four two double four triple zero") == ["424244000"]
    assert digit_runs("one moment please") == []            # short runs ignored
    assert digit_runs("nine eight seven six five") == ["98765"]


def test_english_only_non_english_digit_words_are_not_converted():
    # KNOWN LIMIT (documented): the system handles English transcripts only
    assert digit_runs("ek teen char saat nau") == []


def test_digit_runs_breaks_on_words_and_unicode_digits():
    assert digit_runs("1234 and 5678") == ["1234", "5678"]
    assert digit_runs("١٢٣٤٥٦٧٨") == []     # non-ASCII digits must not crash or match


def test_luhn():
    assert luhn_ok("4242424242424242")
    assert not luhn_ok("4242424242424243")


def test_negation_window_and_not_hesitate():
    s = "we will not inform your family"
    assert negated(s, s.index("inform"))
    s2 = "we will not hesitate to arrest you"
    assert not negated(s2, s2.index("arrest"))


def test_redact_masks_all_number_forms():
    for t in ["card 4242 4242 4242 4242", "card four two four two four two four two",
              "pan ABCDE1234F", "A B C D E 1 2 3 4 F"]:
        r = redact(t)
        assert "4242" not in r and "1234" not in r and "four two four two" not in r
