
from copy import deepcopy
from datetime import date

import pytest

from app.routes import generate_receipt_fingerprint


RECEIPT_DATE = date(2026, 12, 1)


def make_record(**overrides):
    record = {
        "line_number": 6,
        "order_number": "ORDER-1",
        "item_type": "Work Order",
        "item_number": "1001",
        "part_number": "PART-1",
        "quantity_ordered": 5,
        "quantity_receipted": 2,
        "quantity_cancelled": 0
    }

    record.update(overrides)

    return record


def test_identical_receipts_have_same_fingerprint():
    records = [make_record()]

    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        records
    )

    second = generate_receipt_fingerprint(
        RECEIPT_DATE,
        deepcopy(records)
    )

    assert first == second
    assert len(first) == 64


def test_row_order_does_not_change_fingerprint():
    records = [
        make_record(part_number="PART-1"),
        make_record(part_number="PART-2")
    ]

    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        records
    )

    second = generate_receipt_fingerprint(
        RECEIPT_DATE,
        list(reversed(records))
    )

    assert first == second


def test_line_number_does_not_change_fingerprint():
    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        [make_record(line_number=6)]
    )

    second = generate_receipt_fingerprint(
        RECEIPT_DATE,
        [make_record(line_number=20)]
    )

    assert first == second


def test_formatting_does_not_change_fingerprint():
    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        [make_record()]
    )

    second = generate_receipt_fingerprint(
        RECEIPT_DATE,
        [
            make_record(
                order_number=" ORDER-1 ",
                item_type=" work order ",
                item_number=" 1001 ",
                part_number=" part-1 "
            )
        ]
    )

    assert first == second


def test_different_receipt_date_changes_fingerprint():
    records = [make_record()]

    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        records
    )

    second = generate_receipt_fingerprint(
        date(2026, 12, 2),
        records
    )

    assert first != second


@pytest.mark.parametrize(
    "field, changed_value",
    [
        ("order_number", "ORDER-2"),
        ("item_type", "Estimate"),
        ("item_number", "1002"),
        ("part_number", "PART-2"),
        ("quantity_ordered", 6),
        ("quantity_receipted", 3),
        ("quantity_cancelled", 1)
    ]
)
def test_changed_receipt_data_changes_fingerprint(
    field,
    changed_value
):
    original = make_record()
    modified = make_record(**{field: changed_value})

    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        [original]
    )

    second = generate_receipt_fingerprint(
        RECEIPT_DATE,
        [modified]
    )

    assert first != second


def test_additional_part_changes_fingerprint():
    original = [make_record()]

    modified = [
        make_record(),
        make_record(part_number="PART-2")
    ]

    first = generate_receipt_fingerprint(
        RECEIPT_DATE,
        original
    )

    second = generate_receipt_fingerprint(
        RECEIPT_DATE,
        modified
    )

    assert first != second


def test_fingerprint_does_not_modify_input():
    records = [
        make_record(part_number=" part-2 "),
        make_record(part_number=" part-1 ")
    ]

    original = deepcopy(records)

    generate_receipt_fingerprint(
        RECEIPT_DATE,
        records
    )

    assert records == original
