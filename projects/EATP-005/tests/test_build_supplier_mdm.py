import polars as pl
from eatp005_pipeline import build_supplier_mdm


def test_builds_supplier_crosswalk_end_to_end(tmp_path, monkeypatch):
    raw_root = tmp_path / "raw"
    mdm_root = tmp_path / "mdm"
    monkeypatch.setattr(build_supplier_mdm, "RAW_ROOT", raw_root)
    monkeypatch.setattr(build_supplier_mdm, "MDM_ROOT", mdm_root)

    raw_root.joinpath("supplier").mkdir(parents=True)
    pl.DataFrame(
        [
            {
                "supplier_id": "S1",
                "supplier_name": "Acme Logistics S.A.",
                "country": "Spain",
                "address": "Calle Industria 12, Madrid",
                "otif_rate": 0.80,
            },
            {
                "supplier_id": "S2",
                "supplier_name": "Acme Logistics SA",
                "country": "Spain",
                "address": "C. Industria 12, Madrid",
                "otif_rate": 0.97,
            },
            {
                "supplier_id": "S3",
                "supplier_name": "Iberia Foods Group",
                "country": "Spain",
                "address": "Avenida del Mar 88, Valencia",
                "otif_rate": 0.90,
            },
        ]
    ).write_parquet(raw_root / "supplier" / "supplier_202512.parquet")

    summary = build_supplier_mdm.build_supplier_mdm()

    assert summary == {
        "suppliers_evaluated": 3,
        "pairs_found": 1,
        "duplicate_ids_resolved": 1,
    }

    crosswalk = pl.read_parquet(mdm_root / "supplier_crosswalk" / "supplier_crosswalk.parquet")
    assert set(crosswalk["source_supplier_id"]) == {"S1", "S2"}
    golden = crosswalk.filter(pl.col("is_canonical"))
    assert golden["source_supplier_id"].item() == "S2"  # higher OTIF wins


def test_no_pairs_writes_empty_crosswalk(tmp_path, monkeypatch):
    raw_root = tmp_path / "raw"
    mdm_root = tmp_path / "mdm"
    monkeypatch.setattr(build_supplier_mdm, "RAW_ROOT", raw_root)
    monkeypatch.setattr(build_supplier_mdm, "MDM_ROOT", mdm_root)

    raw_root.joinpath("supplier").mkdir(parents=True)
    pl.DataFrame(
        [
            {
                "supplier_id": "S1",
                "supplier_name": "Acme Logistics S.A.",
                "country": "Spain",
                "address": "Calle Industria 12, Madrid",
                "otif_rate": 0.80,
            }
        ]
    ).write_parquet(raw_root / "supplier" / "supplier_202512.parquet")

    summary = build_supplier_mdm.build_supplier_mdm()
    assert summary == {
        "suppliers_evaluated": 1,
        "pairs_found": 0,
        "duplicate_ids_resolved": 0,
    }
    crosswalk = pl.read_parquet(mdm_root / "supplier_crosswalk" / "supplier_crosswalk.parquet")
    assert crosswalk.height == 0
