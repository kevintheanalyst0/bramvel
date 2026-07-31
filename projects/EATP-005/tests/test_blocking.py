from eatp005_matching.blocking import UnionFind, normalize_email, normalize_phone, normalize_text


def test_normalize_phone_strips_formatting():
    assert normalize_phone("+34 (91) 123-4567") == "34911234567"


def test_normalize_phone_none_and_empty():
    assert normalize_phone(None) is None
    assert normalize_phone("") is None


def test_normalize_email_recovers_uppercase_and_padding_variants():
    canonical = "jane.doe@example.com"
    assert normalize_email(canonical.upper()) == canonical
    assert normalize_email(f"  {canonical}  ") == canonical


def test_normalize_email_does_not_recover_the_at_mangled_variant():
    # The generator's third "messy" variant replaces `@` with `.`, which
    # destroys the address structure — normalization can't recover it.
    canonical = "jane.doe@example.com"
    mangled = "jane.doe.example.com"
    assert normalize_email(mangled) != normalize_email(canonical)


def test_normalize_text_collapses_case_and_punctuation():
    assert normalize_text("Jane   Doe, Jr.") == normalize_text("jane doe jr")


def test_normalize_text_none_and_empty():
    assert normalize_text(None) == ""
    assert normalize_text("") == ""


def test_union_find_merges_transitively():
    uf = UnionFind()
    uf.union("a", "b")
    uf.union("b", "c")
    assert uf.find("a") == uf.find("c")


def test_union_find_keeps_unrelated_ids_separate():
    uf = UnionFind()
    uf.union("a", "b")
    assert uf.find("a") != uf.find("z")
