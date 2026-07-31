from datetime import date

from eatp005_matching.customer_matching import (
    build_crosswalk,
    find_deterministic_email_pairs,
    find_deterministic_phone_pairs,
    find_probabilistic_pairs,
    match_customers,
)

_BASE = {
    "country_code": "ES",
}


def _customer(customer_id, name, email, phone, address, registration_date, country="ES"):
    return {
        "customer_id": customer_id,
        "customer_name": name,
        "email": email,
        "phone": phone,
        "address": address,
        "country_code": country,
        "registration_date": registration_date,
    }


def test_deterministic_phone_pair_found_for_same_phone_and_name():
    customers = [
        _customer(
            "A1", "Jane Doe", "jane@x.com", "+34 91 000 0001", "Calle Mayor 1", date(2020, 1, 1)
        ),
        _customer(
            "A2", "Jane Doe", "JANE@X.COM", "34 91 0000001", "Calle Mayor 1", date(2020, 3, 1)
        ),
    ]
    pairs = find_deterministic_phone_pairs(customers)
    assert len(pairs) == 1
    assert pairs[0].method == "deterministic_phone"


def test_deterministic_phone_pair_not_found_when_names_differ():
    customers = [
        _customer(
            "A1", "Jane Doe", "jane@x.com", "+34 91 000 0001", "Calle Mayor 1", date(2020, 1, 1)
        ),
        _customer(
            "A2", "John Smith", "john@x.com", "+34 91 000 0001", "Calle Mayor 9", date(2020, 3, 1)
        ),
    ]
    assert find_deterministic_phone_pairs(customers) == []


def test_deterministic_email_pair_found_for_matching_normalized_email():
    customers = [
        _customer(
            "B1",
            "Ana Ruiz",
            "ana.ruiz@example.com",
            "+34 600 000 001",
            "Gran Via 1",
            date(2020, 1, 1),
        ),
        _customer(
            "B2",
            "Ana Ruiz",
            "  ANA.RUIZ@EXAMPLE.COM  ",
            "+34 600 999 999",
            "Gran Via 1",
            date(2020, 5, 1),
        ),
    ]
    pairs = find_deterministic_email_pairs(customers)
    assert len(pairs) == 1
    assert pairs[0].method == "deterministic_email"


def test_probabilistic_pair_found_for_similar_name_and_address_same_country():
    customers = [
        _customer(
            "C1",
            "Maria Fernandez Lopez",
            "m.fernandez@example.com",
            "+34 611 111 111",
            "Calle Alcala 45, Madrid",
            date(2020, 1, 1),
        ),
        _customer(
            "C2",
            "Maria Fernandez-Lopez",
            "mfl@example.com",
            "+34 622 222 222",
            "C. Alcala 45, Madrid",
            date(2020, 2, 1),
        ),
    ]
    pairs = find_probabilistic_pairs(customers)
    assert len(pairs) == 1
    assert pairs[0].method == "probabilistic"


def test_probabilistic_pass_does_not_match_distinct_people():
    customers = [
        _customer(
            "D1",
            "Carlos Gomez",
            "carlos@example.com",
            "+34 633 000 001",
            "Paseo del Prado 1, Madrid",
            date(2020, 1, 1),
        ),
        _customer(
            "D2",
            "Laura Martinez",
            "laura@example.com",
            "+34 633 000 002",
            "Calle Serrano 200, Madrid",
            date(2020, 1, 1),
        ),
    ]
    assert find_probabilistic_pairs(customers) == []


def test_build_crosswalk_elects_earliest_registered_as_golden():
    customers = [
        _customer(
            "E1", "Jane Doe", "jane@x.com", "+34 91 000 0001", "Calle Mayor 1", date(2020, 1, 1)
        ),
        _customer(
            "E2", "Jane Doe", "JANE@X.COM", "34 91 0000001", "Calle Mayor 1", date(2020, 3, 1)
        ),
    ]
    pairs = match_customers(customers)
    rows = build_crosswalk(customers, pairs)

    by_id = {row["source_customer_id"]: row for row in rows}
    assert by_id["E1"]["is_canonical"] is True
    assert by_id["E1"]["golden_customer_id"] == "E1"
    assert by_id["E2"]["is_canonical"] is False
    assert by_id["E2"]["golden_customer_id"] == "E1"


def test_build_crosswalk_breaks_registration_date_ties_on_customer_id():
    # Both share the exact same registration_date -- the lower customer_id
    # (assigned first at creation) must win the golden slot.
    customers = [
        _customer(
            "F2", "Jane Doe", "jane@x.com", "+34 91 000 0001", "Calle Mayor 1", date(2020, 1, 1)
        ),
        _customer(
            "F1", "Jane Doe", "JANE@X.COM", "34 91 0000001", "Calle Mayor 1", date(2020, 1, 1)
        ),
    ]
    pairs = match_customers(customers)
    rows = build_crosswalk(customers, pairs)
    golden_ids = {row["golden_customer_id"] for row in rows}
    assert golden_ids == {"F1"}


def test_build_crosswalk_returns_nothing_for_unmatched_customers():
    customers = [
        _customer(
            "G1",
            "Carlos Gomez",
            "carlos@example.com",
            "+34 633 000 001",
            "Paseo del Prado 1, Madrid",
            date(2020, 1, 1),
        ),
    ]
    assert build_crosswalk(customers, match_customers(customers)) == []
