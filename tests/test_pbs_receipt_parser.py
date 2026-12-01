
import io
from datetime import date

import pytest
from openpyxl import Workbook

from app.routes import read_pbs_receipt


DEFAULT_HEADINGS = [
    "Order #",
    "Part Number",
    "Type",
    "Reference",
    "Ordered",
    "Receipted",
    "Cancelled"
]


def make_receipt(
    rows,
    headings=None,
    header="Receipt: TEST-RECEIPT Received: 12/01/2026"
):
    workbook = Workbook()
    worksheet = workbook.active

    worksheet.append(["PBS Receipt Report"])
    worksheet.append(["Test Report"])
    worksheet.append([""])
    worksheet.append([header])

    worksheet.append(
        DEFAULT_HEADINGS if headings is None else headings
    )

    for row in rows:
        worksheet.append(row)

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    return output.getvalue()


def test_valid_receipt():
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "SOP", "WO: 1001", 5, 2, 0]
    ])

    receipt_name, receipt_date, records = read_pbs_receipt(
        file_bytes
    )

    assert receipt_name == "TEST-RECEIPT"
    assert receipt_date == date(2026, 12, 1)
    assert len(records) == 1

    assert records[0] == {
        "line_number": 6,
        "order_number": "ORDER-1",
        "item_type": "Work Order",
        "item_number": "1001",
        "part_number": "PART-1",
        "quantity_ordered": 5,
        "quantity_receipted": 2,
        "quantity_cancelled": 0
    }


@pytest.mark.parametrize(
    "reference, expected_type",
    [
        ("WO: 1001", "Work Order"),
        ("RO: 1001", "Work Order"),
        ("SO: 1001", "Work Order"),
        ("Work Order: 1001", "Work Order"),
        ("Service Order: 1001", "Work Order"),
        ("EST: 1001", "Estimate"),
        ("Estimate: 1001", "Estimate"),
        ("INV: 1001", "Invoice"),
        ("Invoice: 1001", "Invoice"),
        ("QT: 1001", "Quote"),
        ("QUO: 1001", "Quote"),
        ("Quote: 1001", "Quote"),
        (": 1001", "Quote"),
    ]
)
def test_reference_types(reference, expected_type):
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "SOP", reference, 5, 2, 0]
    ])

    _, _, records = read_pbs_receipt(file_bytes)

    assert records[0]["item_type"] == expected_type
    assert records[0]["item_number"] == "1001"


def test_service_order_reference_regression():
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "SOP", "SO: 214633", 1, 1, 0]
    ])

    _, _, records = read_pbs_receipt(file_bytes)

    assert records[0]["item_type"] == "Work Order"
    assert records[0]["item_number"] == "214633"


def test_normalizes_whitespace_and_case():
    file_bytes = make_receipt([
        [
            " ORDER-1 ",
            " part-abc ",
            " sop ",
            " so: 1001 ",
            5,
            2,
            0
        ]
    ])

    _, _, records = read_pbs_receipt(file_bytes)

    assert records[0]["order_number"] == "ORDER-1"
    assert records[0]["part_number"] == "PART-ABC"
    assert records[0]["item_type"] == "Work Order"
    assert records[0]["item_number"] == "1001"


def test_numeric_order_number():
    file_bytes = make_receipt([
        [123456, "PART-1", "SOP", "WO: 1001", 5, 2, 0]
    ])

    _, _, records = read_pbs_receipt(file_bytes)

    assert records[0]["order_number"] == "123456"


def test_non_sop_parts_ignored():
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "STOCK", "", 5, 5, 0],
        ["ORDER-2", "PART-2", "SOP", "WO: 1001", 2, 2, 0]
    ])

    _, _, records = read_pbs_receipt(file_bytes)

    assert len(records) == 1
    assert records[0]["part_number"] == "PART-2"
    assert records[0]["line_number"] == 7


def test_receipt_without_sop_parts_rejected():
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "STOCK", "", 5, 5, 0]
    ])

    with pytest.raises(ValueError, match="No SOP parts"):
        read_pbs_receipt(file_bytes)


def test_invalid_receipt_header():
    file_bytes = make_receipt(
        [
            ["ORDER-1", "PART-1", "SOP", "WO: 1001", 5, 2, 0]
        ],
        header="INVALID HEADER"
    )

    with pytest.raises(
        ValueError,
        match="PBS Receipt information was not found"
    ):
        read_pbs_receipt(file_bytes)


@pytest.mark.parametrize("missing_column", DEFAULT_HEADINGS)
def test_missing_required_column(missing_column):
    headings = [
        heading
        for heading in DEFAULT_HEADINGS
        if heading != missing_column
    ]

    file_bytes = make_receipt(
        [
            ["ORDER-1", "PART-1", "SOP", "WO: 1001", 5, 2, 0]
        ],
        headings=headings
    )

    with pytest.raises(
        ValueError,
        match="Required Excel column is missing"
    ):
        read_pbs_receipt(file_bytes)


def test_missing_order_number():
    file_bytes = make_receipt([
        ["", "PART-1", "SOP", "WO: 1001", 5, 2, 0]
    ])

    with pytest.raises(
        ValueError,
        match="Missing Order Number"
    ):
        read_pbs_receipt(file_bytes)


def test_missing_part_number():
    file_bytes = make_receipt([
        ["ORDER-1", "", "SOP", "WO: 1001", 5, 2, 0]
    ])

    with pytest.raises(
        ValueError,
        match="Invalid part or reference"
    ):
        read_pbs_receipt(file_bytes)


@pytest.mark.parametrize(
    "reference",
    [
        "INVALID: 1001",
        "WO:",
        "SO:",
        "1001"
    ]
)
def test_invalid_work_item_reference(reference):
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "SOP", reference, 5, 2, 0]
    ])

    with pytest.raises(ValueError, match="[Ii]nvalid"):
        read_pbs_receipt(file_bytes)


@pytest.mark.parametrize(
    "column_index, column_name",
    [
        (4, "ordered"),
        (5, "receipted"),
        (6, "cancelled")
    ]
)
@pytest.mark.parametrize(
    "invalid_quantity",
    [
        -1,
        1.5,
        "ABC",
        "",
        "NaN",
        "Infinity"
    ]
)
def test_invalid_quantities(
    column_index,
    column_name,
    invalid_quantity
):
    row = [
        "ORDER-1",
        "PART-1",
        "SOP",
        "WO: 1001",
        5,
        2,
        0
    ]

    row[column_index] = invalid_quantity

    file_bytes = make_receipt([row])

    with pytest.raises(
        ValueError,
        match=f"Invalid {column_name} quantity"
    ):
        read_pbs_receipt(file_bytes)


def test_cancelled_quantity_preserved():
    file_bytes = make_receipt([
        ["ORDER-1", "PART-1", "SOP", "WO: 1001", 5, 2, 3]
    ])

    _, _, records = read_pbs_receipt(file_bytes)

    assert records[0]["quantity_ordered"] == 5
    assert records[0]["quantity_receipted"] == 2
    assert records[0]["quantity_cancelled"] == 3
