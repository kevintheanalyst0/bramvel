from eatp004_harvest.standard_columns import standard_description


def test_own_primary_key_is_surrogate_key():
    assert standard_description("dim_product", "product_key") == "Surrogate key."
    assert standard_description("fact_sales_line", "sales_line_key") == "Surrogate key."


def test_foreign_key_names_the_dimension():
    desc = standard_description("fact_sales_line", "customer_key")
    assert "dim_customer" in desc


def test_natural_key_pattern():
    assert (
        standard_description("dim_product", "product_id") == "Natural key from the source system."
    )


def test_type2_boilerplate_columns():
    assert "current" in standard_description("dim_product", "is_current").lower()
    assert standard_description("dim_product", "valid_from") is not None
    assert standard_description("dim_product", "valid_to") is not None


def test_pipeline_boilerplate_columns():
    assert standard_description("fact_sales_line", "loaded_at") is not None
    assert standard_description("fact_sales_line", "source_system") is not None
    assert standard_description("fact_sales_line", "batch_id") is not None


def test_sales_line_measure_currency_pair():
    local = standard_description("fact_sales_line", "gross_sales_amount_local")
    eur = standard_description("fact_sales_line", "gross_sales_amount_eur")
    assert "local" in local.lower()
    assert "eur" in eur.lower()


def test_degenerate_dimension_numbers():
    assert "degenerate" in standard_description("fact_sales_line", "transaction_number").lower()
    assert "degenerate" in standard_description("fact_sales_line", "line_number").lower()


def test_unrecognised_business_column_returns_none():
    assert standard_description("dim_customer", "email") is None
    assert standard_description("dim_product", "product_name") is None
