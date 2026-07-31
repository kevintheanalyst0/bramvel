from datetime import date

import polars as pl
from eatp005_pipeline import build_customer_mdm


def _write_customers(path, rows):
    path.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows).write_parquet(path / "customer_202512.parquet")


def test_builds_crosswalk_and_golden_attribute_tables_end_to_end(tmp_path, monkeypatch):
    raw_root = tmp_path / "raw"
    mdm_root = tmp_path / "mdm"
    monkeypatch.setattr(build_customer_mdm, "RAW_ROOT", raw_root)
    monkeypatch.setattr(build_customer_mdm, "MDM_ROOT", mdm_root)

    _write_customers(
        raw_root / "customer",
        [
            {
                "customer_id": "C1",
                "customer_name": "Jane Doe",
                "email": "jane@x.com",
                "phone": "+34 91 000 0001",
                "address": "Calle Mayor 1",
                "country_code": "ES",
                "registration_date": date(2020, 1, 1),
                "marketing_consent": True,
                "_batch_id": 1,
            },
            {
                "customer_id": "C2",
                "customer_name": "Jane Doe",
                "email": "JANE@X.COM",
                "phone": "34 91 0000001",
                "address": "Calle Mayor 1",
                "country_code": "ES",
                "registration_date": date(2020, 3, 1),
                "marketing_consent": False,
                "_batch_id": 1,
            },
            {
                "customer_id": "C3",
                "customer_name": "Carlos Gomez",
                "email": "carlos@example.com",
                "phone": "+34 633 000 001",
                "address": "Paseo del Prado 1, Madrid",
                "country_code": "ES",
                "registration_date": date(2020, 1, 1),
                "marketing_consent": True,
                "_batch_id": 1,
            },
        ],
    )

    summary = build_customer_mdm.build_customer_mdm()

    assert summary == {
        "customers_evaluated": 3,
        # C1/C2 share both a normalized phone and a normalized email, so both
        # deterministic passes find the pair independently -- 2 MatchedPairs
        # collapsing to the same 1 cluster via union-find.
        "pairs_found": 2,
        "clusters_merged": 1,
        "duplicate_ids_resolved": 1,
    }

    crosswalk = pl.read_parquet(mdm_root / "customer_crosswalk" / "customer_crosswalk.parquet")
    assert set(crosswalk["source_customer_id"]) == {"C1", "C2"}
    golden = crosswalk.filter(pl.col("is_canonical"))
    assert golden["source_customer_id"].item() == "C1"

    golden_attribute = pl.read_parquet(
        mdm_root / "customer_golden_attribute" / "customer_golden_attribute.parquet"
    )
    row = golden_attribute.row(0, named=True)
    assert row["golden_customer_id"] == "C1"
    assert row["cluster_size"] == 2
    assert row["marketing_consent"] is False  # conservative AND: C2 said no


def test_only_the_latest_batch_is_matched(tmp_path, monkeypatch):
    raw_root = tmp_path / "raw"
    mdm_root = tmp_path / "mdm"
    monkeypatch.setattr(build_customer_mdm, "RAW_ROOT", raw_root)
    monkeypatch.setattr(build_customer_mdm, "MDM_ROOT", mdm_root)

    raw_root.joinpath("customer").mkdir(parents=True)
    pl.DataFrame(
        [
            {
                "customer_id": "OLD1",
                "customer_name": "Old Batch",
                "email": "old@example.com",
                "phone": "+34 600 000 000",
                "address": "Old Street 1",
                "country_code": "ES",
                "registration_date": date(2019, 1, 1),
                "marketing_consent": True,
                "_batch_id": 0,
            }
        ]
    ).write_parquet(raw_root / "customer" / "customer_202511.parquet")
    _write_customers(
        raw_root / "customer",
        [
            {
                "customer_id": "NEW1",
                "customer_name": "New Batch",
                "email": "new@example.com",
                "phone": "+34 600 000 001",
                "address": "New Street 1",
                "country_code": "ES",
                "registration_date": date(2020, 1, 1),
                "marketing_consent": True,
                "_batch_id": 1,
            }
        ],
    )

    summary = build_customer_mdm.build_customer_mdm()
    assert summary["customers_evaluated"] == 1
