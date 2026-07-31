import pytest

from bramvel_platform.lib import io
from bramvel_platform.source_systems import generate

pytestmark = pytest.mark.slow


@pytest.fixture(scope="session")
def raw_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("raw")
    patcher = pytest.MonkeyPatch()
    patcher.setattr(io, "RAW_DATA_ROOT", root)
    yield root
    patcher.undo()


@pytest.fixture(scope="session")
def pipeline_context(raw_root):
    """Runs stage 1-7 exactly once per test session, since every stage after
    the first depends on the previous ones' output. Individual tests below
    only check that the expected files exist — they don't each regenerate
    the pipeline from scratch."""
    context = generate.run_stage_1(master_seed=20250101)
    context = generate.run_stage_2(master_seed=20250101, context=context)
    context = generate.run_stage_3(20250101, context)
    context = generate.run_stage_4(20250101, profile_customers=1_000, context=context)
    context = generate.run_stage_5(20250101, profile_factor=0.0001, context=context)
    context = generate.run_stage_6(20250101, context)
    context = generate.run_stage_7(20250101, profile_factor=0.0001, context=context)
    generate.run_stage_8(20250101, context)
    generate.run_stage_9(20250101, context)
    generate.run_stage_10(20250101, context)
    generate.run_stage_11(20250101, context)
    generate.run_stage_12(20250101, context)
    return context


def test_stage_1_writes_expected_files(pipeline_context, raw_root):
    assert (raw_root / "geography" / "geography_202512.parquet").exists()
    assert (raw_root / "currency" / "currency_202512.parquet").exists()
    assert (raw_root / "date" / "date_202512.parquet").exists()

    exchange_rate_files = list((raw_root / "exchange_rate").glob("*.parquet"))
    assert len(exchange_rate_files) == 60
    assert any(f.name == "exchange_rate_202101.parquet" for f in exchange_rate_files)
    assert any(f.name == "exchange_rate_202512.parquet" for f in exchange_rate_files)


def test_stage_2_writes_expected_files(pipeline_context, raw_root):
    assert (raw_root / "supplier" / "supplier_202512.parquet").exists()
    assert (raw_root / "store" / "store_202512.parquet").exists()
    assert (raw_root / "warehouse" / "warehouse_202512.parquet").exists()
    assert (raw_root / "department" / "department_202512.parquet").exists()

    product_files = list((raw_root / "product").glob("*.parquet"))
    assert len(product_files) == 60

    conflicts_path = raw_root / "_ground_truth" / "product_attribute_conflicts.parquet"
    assert conflicts_path.exists()


def test_stage_3_writes_expected_files(pipeline_context, raw_root):
    employee_files = list((raw_root / "employee").glob("*.parquet"))
    assert len(employee_files) == 60
    assert any(f.name == "employee_202101.parquet" for f in employee_files)
    assert any(f.name == "employee_202512.parquet" for f in employee_files)


def test_stage_4_writes_expected_files(pipeline_context, raw_root):
    customer_files = list((raw_root / "customer").glob("*.parquet"))
    assert len(customer_files) == 60
    assert any(f.name == "customer_202101.parquet" for f in customer_files)
    assert any(f.name == "customer_202512.parquet" for f in customer_files)

    conflicts_path = raw_root / "_ground_truth" / "customer_duplicate_pairs.parquet"
    assert conflicts_path.exists()


def test_stage_5_writes_expected_files(pipeline_context, raw_root):
    po_files = list((raw_root / "purchase_order").glob("*.parquet"))
    line_files = list((raw_root / "purchase_order_line").glob("*.parquet"))
    receipt_files = list((raw_root / "goods_receipt").glob("*.parquet"))
    assert len(po_files) == 60
    assert len(line_files) == 60
    assert len(receipt_files) == 60


def test_stage_6_writes_expected_file(pipeline_context, raw_root):
    assert (raw_root / "inventory_position" / "inventory_position_202101.parquet").exists()


def test_stage_7_writes_expected_files(pipeline_context, raw_root):
    txn_files = list((raw_root / "sales_transaction").glob("*.parquet"))
    line_files = list((raw_root / "sales_line").glob("*.parquet"))
    assert len(txn_files) == 60
    assert len(line_files) == 60


def test_stage_8_writes_expected_files(pipeline_context, raw_root):
    movement_files = list((raw_root / "inventory_movement").glob("*.parquet"))
    snapshot_files = list((raw_root / "inventory_snapshot").glob("*.parquet"))
    assert len(movement_files) == 60
    assert len(snapshot_files) == 60


def test_stage_9_writes_expected_files(pipeline_context, raw_root):
    return_files = list((raw_root / "return").glob("*.parquet"))
    assert len(return_files) == 60


def test_stage_10_writes_expected_files(pipeline_context, raw_root):
    shipment_files = list((raw_root / "shipment").glob("*.parquet"))
    assert len(shipment_files) == 60


def test_stage_11_writes_expected_files(pipeline_context, raw_root):
    gl_files = list((raw_root / "gl_entry").glob("*.parquet"))
    invoice_files = list((raw_root / "ap_invoice").glob("*.parquet"))
    assert len(gl_files) == 60
    assert len(invoice_files) == 60


def test_stage_12_writes_expected_files(pipeline_context, raw_root):
    case_files = list((raw_root / "service_case").glob("*.parquet"))
    assert len(case_files) == 60


def test_main_with_test_profile(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(io, "RAW_DATA_ROOT", tmp_path / "raw")
    generate.main(["--profile", "test", "--seed", "20250101"])

    assert (io.RAW_DATA_ROOT / "geography" / "geography_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "purchase_order" / "purchase_order_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "inventory_position" / "inventory_position_202101.parquet").exists()
    assert (io.RAW_DATA_ROOT / "sales_transaction" / "sales_transaction_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "inventory_movement" / "inventory_movement_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "inventory_snapshot" / "inventory_snapshot_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "return" / "return_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "shipment" / "shipment_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "gl_entry" / "gl_entry_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "ap_invoice" / "ap_invoice_202512.parquet").exists()
    assert (io.RAW_DATA_ROOT / "service_case" / "service_case_202512.parquet").exists()


def test_main_rejects_unknown_profile():
    with pytest.raises(SystemExit):
        generate.main(["--profile", "staging"])
