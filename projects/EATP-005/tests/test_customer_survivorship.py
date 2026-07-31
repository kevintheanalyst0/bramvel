from eatp005_survivorship.customer_survivorship import resolve_marketing_consent


def test_consent_survives_only_when_every_record_gave_it():
    assert resolve_marketing_consent([True, True]) is True


def test_one_no_anywhere_overrides_every_yes():
    assert resolve_marketing_consent([True, False]) is False
    assert resolve_marketing_consent([False, True, True]) is False


def test_single_record_cluster():
    assert resolve_marketing_consent([True]) is True
    assert resolve_marketing_consent([False]) is False
