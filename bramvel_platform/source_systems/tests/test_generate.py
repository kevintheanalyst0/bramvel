import pytest

from bramvel_platform.lib import io
from bramvel_platform.source_systems import generate


@pytest.fixture(autouse=True)
def _raw_data_root_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(io, "RAW_DATA_ROOT", tmp_path / "raw")


def test_run_stage_1_writes_expected_files():
    generate.run_stage_1(master_seed=20250101)

    assert (io.RAW_DATA_ROOT / "geography" / "geography_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "currency" / "currency_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "date" / "date_202512.parquet").exists()

    exchange_rate_files = list((io.RAW_DATA_ROOT / "exchange_rate").glob("*.parquet"))
    assert len(exchange_rate_files) == 60
    assert any(f.name == "exchange_rate_202101.parquet" for f in exchange_rate_files)
    assert any(f.name == "exchange_rate_202512.parquet" for f in exchange_rate_files)


def test_run_stage_2_writes_expected_files():
    generate.run_stage_2(master_seed=20250101)

    assert (io.RAW_DATA_ROOT / "supplier" / "supplier_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "store" / "store_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "warehouse" / "warehouse_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "department" / "department_202512.parquet").exists()

    product_files = list((io.RAW_DATA_ROOT / "product").glob("*.parquet"))
    assert len(product_files) == 60

    conflicts_path = io.RAW_DATA_ROOT / "_ground_truth" / "product_attribute_conflicts.parquet"
    assert conflicts_path.exists()


def test_run_stage_3_writes_expected_files():
    context = generate.run_stage_2(master_seed=20250101)
    generate.run_stage_3(20250101, context)

    employee_files = list((io.RAW_DATA_ROOT / "employee").glob("*.parquet"))
    assert len(employee_files) == 60
    assert any(f.name == "employee_202101.parquet" for f in employee_files)
    assert any(f.name == "employee_202512.parquet" for f in employee_files)


def test_run_stage_4_writes_expected_files():
    context = generate.run_stage_2(master_seed=20250101)
    context = generate.run_stage_3(20250101, context)
    generate.run_stage_4(20250101, profile_customers=1_000, context=context)

    customer_files = list((io.RAW_DATA_ROOT / "customer").glob("*.parquet"))
    assert len(customer_files) == 60
    assert any(f.name == "customer_202101.parquet" for f in customer_files)
    assert any(f.name == "customer_202512.parquet" for f in customer_files)

    conflicts_path = io.RAW_DATA_ROOT / "_ground_truth" / "customer_duplicate_pairs.parquet"
    assert conflicts_path.exists()


def test_run_stage_5_writes_expected_files():
    context = generate.run_stage_2(master_seed=20250101)
    context = generate.run_stage_3(20250101, context)
    context = generate.run_stage_4(20250101, profile_customers=1_000, context=context)
    generate.run_stage_5(20250101, profile_factor=0.0001, context=context)

    po_files = list((io.RAW_DATA_ROOT / "purchase_order").glob("*.parquet"))
    line_files = list((io.RAW_DATA_ROOT / "purchase_order_line").glob("*.parquet"))
    receipt_files = list((io.RAW_DATA_ROOT / "goods_receipt").glob("*.parquet"))
    assert len(po_files) == 60
    assert len(line_files) == 60
    assert len(receipt_files) == 60


def test_run_stage_6_writes_expected_file():
    context = generate.run_stage_2(master_seed=20250101)
    generate.run_stage_6(20250101, context)

    assert (io.RAW_DATA_ROOT / "inventory_position" / "inventory_position_202101.parquet").exists()


def test_run_stage_7_writes_expected_files():
    context = generate.run_stage_2(master_seed=20250101)
    context = generate.run_stage_3(20250101, context)
    context = generate.run_stage_4(20250101, profile_customers=1_000, context=context)
    generate.run_stage_7(20250101, profile_factor=0.0001, context=context)

    txn_files = list((io.RAW_DATA_ROOT / "sales_transaction").glob("*.parquet"))
    line_files = list((io.RAW_DATA_ROOT / "sales_line").glob("*.parquet"))
    assert len(txn_files) == 60
    assert len(line_files) == 60


def test_main_with_test_profile(capsys):
    generate.main(["--profile", "test", "--seed", "20250101"])

    assert (io.RAW_DATA_ROOT / "geography" / "geography_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "purchase_order" / "purchase_order_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "inventory_position" / "inventory_position_202101.parquet").exists()
    assert (io.RAW_DATA_ROOT / "sales_transaction" / "sales_transaction_202512.parquet").exists()


def test_main_rejects_unknown_profile():
    with pytest.raises(SystemExit):
        generate.main(["--profile", "staging"])
