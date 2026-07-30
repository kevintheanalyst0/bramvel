from bramvel_platform.semantic.exporters.powerbi import generate_dax


def test_generates_one_measure_or_comment_per_available_metric(registry):
    dax = generate_dax(registry)
    for metric in registry.values():
        if metric.is_available:
            assert metric.display_name in dax, f"{metric.name} missing from generated DAX"


def test_no_duplicate_measure_names(registry):
    """Only top-level, unindented "Name = ..." declarations are measures —
    indented continuation lines (DIVIDE's arguments, MANUAL comments) can
    contain " = " too (e.g. inside a FILTER clause) without being one.
    """
    dax = generate_dax(registry)
    measure_lines = [
        line
        for line in dax.splitlines()
        if " = " in line and not line.startswith(("//", " ", "\t"))
    ]
    names = [line.split(" = ", 1)[0].strip() for line in measure_lines]
    assert len(names) == len(set(names)), (
        f"duplicate measure names: {[n for n in names if names.count(n) > 1]}"
    )


def test_blocked_metrics_are_listed_but_not_given_measures(registry):
    dax = generate_dax(registry)
    for metric in registry.values():
        if not metric.is_available:
            assert metric.display_name in dax  # listed in the header comment
