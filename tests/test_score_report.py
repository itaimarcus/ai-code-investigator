from pathlib import Path

from investigator.report import FileReference, InvestigationReport
from investigator.score_report import AnswerKey, load_answer_keys, score_report

ANSWER_KEY_PATH = (
    Path(__file__).resolve().parents[1] / "sample_answer_keys" / "inventory-app.json"
)


def _report(*citations: FileReference) -> InvestigationReport:
    return InvestigationReport(
        summary="Product lives in products.py.", citations=list(citations)
    )


def _product_key() -> AnswerKey:
    return load_answer_keys(ANSWER_KEY_PATH)[0]


def _bulk_key() -> AnswerKey:
    return load_answer_keys(ANSWER_KEY_PATH)[1]


def test_load_answer_keys() -> None:
    keys = load_answer_keys(ANSWER_KEY_PATH)
    assert len(keys) == 6

    product = keys[0]
    assert product.question == (
        "Where is the Product class defined, and which files reference it?"
    )
    assert [check.path for check in product.must_cite] == [
        "inventory/products.py",
        "inventory/pricing.py",
        "inventory/orders.py",
        "tests/test_pricing.py",
    ]
    assert product.must_cite[0].line == 5
    assert product.must_cite[1].line is None
    assert product.must_cite[2].line is None
    assert product.must_cite[3].line is None
    assert product.expected_facts == [
        "The Product class is defined in inventory/products.py.",
        "inventory/pricing.py references Product.",
        "inventory/orders.py references Product.",
        "tests/test_pricing.py references Product.",
    ]

    bulk = keys[1]
    assert bulk.question == (
        "What discount do bulk orders get, and where is it applied?"
    )
    assert [check.path for check in bulk.must_cite] == [
        "inventory/pricing.py",
        "inventory/orders.py",
    ]
    assert bulk.must_cite[0].line == 4
    assert bulk.must_cite[1].line is None
    assert bulk.expected_facts == [
        "Bulk orders receive a 10% discount.",
        "The implementation applies that discount when quantity is greater than 20.",
        "The discount is applied in calculate_total.",
        "place_order uses calculate_total for the order total.",
    ]

    placement = keys[2]
    assert placement.question == (
        "How does placing an order work, from reducing stock to the value that is returned?"
    )
    assert [check.path for check in placement.must_cite] == [
        "inventory/orders.py",
        "inventory/stock.py",
    ]
    assert placement.must_cite[0].line == 15
    assert placement.must_cite[1].line is None
    assert placement.expected_facts == [
        "place_order in inventory/orders.py places an order.",
        "It removes the ordered quantity from stock before calculating the price.",
        "It then calls calculate_total and returns an Order with the product, quantity, and total.",
    ]

    overstock = keys[3]
    assert overstock.question == (
        "What happens when an order requests more units than are in stock?"
    )
    assert [check.path for check in overstock.must_cite] == [
        "inventory/orders.py",
        "inventory/stock.py",
    ]
    assert overstock.must_cite[0].line == 16
    assert overstock.must_cite[1].line == 21
    assert overstock.expected_facts == [
        "place_order reduces stock by calling stock.remove.",
        "If the requested quantity is greater than the available quantity, remove raises OutOfStockError.",
    ]

    quantity = keys[4]
    assert quantity.question == (
        "What happens if the quantity is zero or negative when adding or removing stock?"
    )
    assert [check.path for check in quantity.must_cite] == [
        "inventory/stock.py",
        "inventory/stock.py",
    ]
    assert quantity.must_cite[0].line == 13
    assert quantity.must_cite[1].line == 18
    assert quantity.expected_facts == [
        "Stock.add rejects a quantity that is zero or negative.",
        "Stock.remove rejects a quantity that is zero or negative.",
        "Both raise ValueError.",
    ]

    persistence = keys[5]
    assert persistence.question == "Is inventory data persisted in a database?"
    assert [check.path for check in persistence.must_cite] == [
        "inventory/stock.py",
    ]
    assert persistence.must_cite[0].line == 7
    assert persistence.expected_facts == [
        "Stock keeps quantities in an in-memory dictionary.",
        "The sample does not persist inventory in a database.",
    ]


def test_score_report() -> None:
    report = _report(
        FileReference(path="inventory/products.py", start_line=5, end_line=8),
        FileReference(path="inventory/pricing.py", start_line=1, end_line=7),
        FileReference(path="inventory/orders.py", start_line=4, end_line=15),
        FileReference(path="tests/test_pricing.py", start_line=3, end_line=6),
    )
    result = score_report(report, _product_key())
    assert result.passed
    assert result.failed == []


def test_score_report_missing_orders_py() -> None:
    report = _report(
        FileReference(path="inventory/products.py", start_line=5, end_line=8),
        FileReference(path="inventory/pricing.py", start_line=1, end_line=1),
    )
    result = score_report(report, _product_key())
    assert not result.passed
    assert result.failed == [
        "missing citation for inventory/orders.py",
        "missing citation for tests/test_pricing.py",
    ]


def test_score_report_products_line_not_covered() -> None:
    report = _report(
        FileReference(path="inventory/products.py", start_line=1, end_line=2),
        FileReference(path="inventory/pricing.py", start_line=1, end_line=1),
        FileReference(path="inventory/orders.py", start_line=4, end_line=4),
    )
    result = score_report(report, _product_key())
    assert not result.passed
    assert result.failed == [
        "missing citation for inventory/products.py line 5",
        "missing citation for tests/test_pricing.py",
    ]


def test_score_report_bulk_missing_pricing_line() -> None:
    report = _report(
        FileReference(path="inventory/orders.py", start_line=17, end_line=17),
    )
    result = score_report(report, _bulk_key())
    assert not result.passed
    assert result.failed == ["missing citation for inventory/pricing.py line 4"]


def _key(index: int) -> AnswerKey:
    return load_answer_keys(ANSWER_KEY_PATH)[index]


def test_score_report_overstock_needs_orders_and_stock() -> None:
    report = _report(
        FileReference(path="inventory/orders.py", start_line=16, end_line=16),
    )
    result = score_report(report, _key(3))
    assert not result.passed
    assert result.failed == ["missing citation for inventory/stock.py line 21"]


def test_score_report_stock_quantity_requires_add_and_remove() -> None:
    report = _report(
        FileReference(path="inventory/stock.py", start_line=13, end_line=14),
    )
    result = score_report(report, _key(4))
    assert not result.passed
    assert result.failed == ["missing citation for inventory/stock.py line 18"]


def test_score_report_persistence_passes_on_in_memory_store() -> None:
    report = _report(
        FileReference(path="inventory/stock.py", start_line=6, end_line=7),
    )
    result = score_report(report, _key(5))
    assert result.passed
    assert result.failed == []
