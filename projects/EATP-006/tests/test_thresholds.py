from eatp006_scorecard.thresholds import THRESHOLDS, Threshold


def test_warn_below_and_fail_below():
    t = Threshold(warn_below=99.5, fail_below=98.0)
    assert t.status(100.0) == "pass"
    assert t.status(99.5) == "pass"
    assert t.status(99.0) == "warn"
    assert t.status(98.0) == "warn"
    assert t.status(97.9) == "fail"


def test_fail_below_only():
    t = Threshold(fail_below=100.0)
    assert t.status(100.0) == "pass"
    assert t.status(99.999) == "fail"


def test_warn_above_only_never_fails():
    t = Threshold(warn_below=100.0)
    assert t.status(100.0) == "pass"
    assert t.status(0.0) == "warn"


def test_every_documented_dimension_has_a_threshold():
    for dim in (
        "completeness",
        "uniqueness",
        "validity",
        "referential_integrity",
        "consistency",
        "timeliness",
        "accuracy",
    ):
        assert dim in THRESHOLDS
