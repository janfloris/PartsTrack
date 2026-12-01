
import io

import pytest
from openpyxl import Workbook

from app import db
from app.models import WorkItem, PartsOrder, PartLine


DEFAULT_HEADINGS = [
    "Reference",
    "Part Number",
    "Description",
    "Customer Name",
    "Source",
    "Qty"
]


@pytest.fixture(autouse=True)
def disable_notifications(monkeypatch):
    monkeypatch.setattr(
        "app.routes.notify_when_green",
        lambda *args, **kwargs: None
    )


# --------------------------------------------------
# Test Helpers
# --------------------------------------------------


def order_row(
    reference="Service Order # 1001",
    part_number="PART-1",
    description="TEST DESCRIPTION",
    customer="Test Customer",
    source="GM",
    quantity=5
):
    return [
        reference,
        part_number,
        description,
        customer,
        source,
        quantity
    ]


def make_order_report(
    rows,
    order_number="ORDER-1",
    headings=None,
    header=None
):
    workbook = Workbook()
    worksheet = workbook.active

    worksheet.append(["PBS Order Report"])

    worksheet.append([
        f"Order # {order_number}"
        if header is None
        else header
    ])

    worksheet.append(["Test Report"])

    worksheet.append(
        DEFAULT_HEADINGS if headings is None else headings
    )

    for row in rows:
        worksheet.append(row)

    output = io.BytesIO()

    workbook.save(output)
    workbook.close()

    return output.getvalue()


def import_order(
    client,
    rows,
    order_number="ORDER-1",
    headings=None,
    header=None,
    filename="order.xlsx"
):
    file_bytes = make_order_report(
        rows,
        order_number=order_number,
        headings=headings,
        header=header
    )

    response = client.post(
        "/import-pbs-orders",
        data={
            "excel_file": (
                io.BytesIO(file_bytes),
                filename
            )
        },
        content_type="multipart/form-data"
    )

    assert response.status_code == 302

    db.session.expire_all()

    return response


def get_flashes(client):
    with client.session_transaction() as session:
        return list(session.get("_flashes", []))


def assert_import_success(client):
    assert any(
        category == "success"
        and "processed successfully" in message
        for category, message in get_flashes(client)
    )


def assert_import_warning(client, expected):
    assert any(
        category == "warning"
        and expected in message
        for category, message in get_flashes(client)
    )


def assert_import_failed(client, expected):
    assert any(
        category == "danger"
        and expected in message
        for category, message in get_flashes(client)
    )


def make_work_item(
    number="1001",
    customer="EXISTING CUSTOMER",
    unverified=False
):
    work_item = WorkItem(
        number=number,
        type="Work Order",
        customer=customer,
        requires_order_verification=unverified
    )

    db.session.add(work_item)

    return work_item


def make_order(
    work_item,
    order_number="ORDER-1",
    supplier="GM",
    unverified=False
):
    order = PartsOrder(
        work_item=work_item,
        supplier=supplier,
        order_number=order_number,
        created_from_receipt=unverified
    )

    db.session.add(order)

    return order


def make_part(
    order,
    part_number="PART-1",
    description="",
    ordered=5,
    received=2
):
    part = PartLine(
        parts_order=order,
        part_number=part_number,
        description=description,
        quantity_ordered=ordered,
        quantity_received=received
    )

    db.session.add(part)

    return part


# --------------------------------------------------
# New Work Items and Supplier Orders
# --------------------------------------------------


def test_new_work_item_created(app, authenticated_client):
    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_success(authenticated_client)

    work_item = WorkItem.query.one()
    order = PartsOrder.query.one()
    part = PartLine.query.one()

    assert work_item.number == "1001"
    assert work_item.type == "Work Order"
    assert work_item.customer == "TEST CUSTOMER"
    assert work_item.requires_order_verification is False

    assert order.supplier == "GM"
    assert order.order_number == "ORDER-1"
    assert order.created_from_receipt is False

    assert part.part_number == "PART-1"
    assert part.description == "TEST DESCRIPTION"
    assert part.quantity_ordered == 5
    assert part.quantity_received == 0


@pytest.mark.parametrize(
    "reference, expected_type",
    [
        ("Service Order # 1001", "Work Order"),
        ("Work Order # 1001", "Work Order"),
        ("Estimate # 1001", "Estimate"),
        ("Invoice # 1001", "Invoice"),
        ("Quote # 1001", "Quote")
    ]
)
def test_order_reference_types(
    app,
    authenticated_client,
    reference,
    expected_type
):
    import_order(
        authenticated_client,
        [order_row(reference=reference)]
    )

    assert_import_success(authenticated_client)

    work_item = WorkItem.query.one()

    assert work_item.number == "1001"
    assert work_item.type == expected_type


def test_multiple_parts_grouped_into_one_order(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(part_number="PART-1"),
            order_row(part_number="PART-2", quantity=3)
        ]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 2


def test_multiple_work_items_created(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(reference="Service Order # 1001"),
            order_row(reference="Service Order # 1002")
        ]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 2
    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2


def test_existing_customer_name_preserved(
    app,
    authenticated_client
):
    work_item = make_work_item(
        customer="EXISTING CUSTOMER"
    )

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row(customer="Different Customer")]
    )

    assert_import_success(authenticated_client)

    assert work_item.customer == "EXISTING CUSTOMER"
    assert WorkItem.query.count() == 1


def test_stock_parts_ignored(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(
                reference="",
                part_number="STOCK-PART"
            ),
            order_row(part_number="CUSTOMER-PART")
        ]
    )

    assert_import_success(authenticated_client)

    assert PartLine.query.count() == 1
    assert PartLine.query.one().part_number == "CUSTOMER-PART"


# --------------------------------------------------
# PBS Report Continuation Rows
# --------------------------------------------------


def test_customer_name_continuation(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(customer="Test"),
            ["", "", "", "Customer", "", ""]
        ]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.one().customer == "TEST CUSTOMER"


@pytest.mark.parametrize(
    "reference",
    ["Service Order #", "Work Order #"]
)
def test_split_work_order_reference(
    app,
    authenticated_client,
    reference
):
    import_order(
        authenticated_client,
        [
            order_row(
                reference=reference,
                customer="Test"
            ),
            ["1001", "", "", "Customer", "", ""]
        ]
    )

    assert_import_success(authenticated_client)

    work_item = WorkItem.query.one()

    assert work_item.number == "1001"
    assert work_item.type == "Work Order"
    assert work_item.customer == "TEST CUSTOMER"


# --------------------------------------------------
# Duplicate Order Prevention
# --------------------------------------------------


def test_repeated_order_import_does_not_duplicate_records(
    app,
    authenticated_client
):
    rows = [order_row()]

    import_order(authenticated_client, rows)
    assert_import_success(authenticated_client)

    part = PartLine.query.one()
    part.quantity_received = 2

    db.session.commit()

    import_order(authenticated_client, rows)
    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1

    assert part.quantity_received == 2


def test_different_order_number_creates_new_order(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [order_row()],
        order_number="ORDER-1"
    )

    import_order(
        authenticated_client,
        [order_row(part_number="PART-2")],
        order_number="ORDER-2"
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2


# --------------------------------------------------
# Receipt-Created Order Reconciliation
# --------------------------------------------------


def test_receipt_created_order_reconciled(
    app,
    authenticated_client
):
    work_item = make_work_item(
        customer="<Import Created>",
        unverified=True
    )

    order = make_order(
        work_item,
        unverified=True
    )

    part = make_part(order)

    db.session.commit()

    part_id = part.id
    order_id = order.id

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1

    assert db.session.get(PartLine, part_id) is not None
    assert db.session.get(PartsOrder, order_id) is not None

    assert work_item.customer == "TEST CUSTOMER"
    assert work_item.requires_order_verification is False

    assert order.created_from_receipt is False

    assert part.description == "TEST DESCRIPTION"
    assert part.quantity_ordered == 5
    assert part.quantity_received == 2


def test_reconciliation_adds_missing_parts(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order = make_order(
        work_item,
        unverified=True
    )

    original_part = make_part(order)

    db.session.commit()

    import_order(
        authenticated_client,
        [
            order_row(),
            order_row(
                part_number="PART-2",
                quantity=3
            )
        ]
    )

    assert_import_success(authenticated_client)

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 2

    assert original_part.quantity_received == 2

    new_part = PartLine.query.filter_by(
        part_number="PART-2"
    ).one()

    assert new_part.quantity_ordered == 3
    assert new_part.quantity_received == 0

    assert order.created_from_receipt is False
    assert work_item.requires_order_verification is False


def test_existing_part_description_preserved(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order = make_order(
        work_item,
        unverified=True
    )

    part = make_part(
        order,
        description="EXISTING DESCRIPTION"
    )

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row(description="NEW DESCRIPTION")]
    )

    assert_import_success(authenticated_client)

    assert part.description == "EXISTING DESCRIPTION"
    assert part.quantity_received == 2


def test_other_unverified_order_keeps_verification_required(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order1 = make_order(
        work_item,
        "ORDER-1",
        unverified=True
    )

    order2 = make_order(
        work_item,
        "ORDER-2",
        unverified=True
    )

    make_part(order1)
    make_part(order2, part_number="PART-2")

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row()],
        order_number="ORDER-1"
    )

    assert_import_success(authenticated_client)

    assert order1.created_from_receipt is False
    assert order2.created_from_receipt is True
    assert work_item.requires_order_verification is True


# --------------------------------------------------
# Manually Created Blank GM Orders
# --------------------------------------------------


@pytest.mark.parametrize(
    "blank_order_number",
    ["", None, "   "]
)
def test_blank_gm_order_reconciled(
    app,
    authenticated_client,
    blank_order_number
):
    work_item = make_work_item()

    order = make_order(
        work_item,
        order_number=blank_order_number
    )

    part = make_part(order)

    db.session.commit()

    order_id = order.id
    part_id = part.id

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_success(authenticated_client)

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1

    assert order.id == order_id
    assert part.id == part_id

    assert order.order_number == "ORDER-1"
    assert part.quantity_received == 2
    assert part.description == "TEST DESCRIPTION"

    assert order.created_from_receipt is False
    assert work_item.requires_order_verification is False


def test_blank_order_not_populated_on_quantity_conflict(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, order_number="")
    part = make_part(order)

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row(quantity=6)]
    )

    assert_import_warning(
        authenticated_client,
        "differs from PartsTrack"
    )

    assert not order.order_number
    assert part.quantity_ordered == 5
    assert part.quantity_received == 2

    assert order.created_from_receipt is True
    assert work_item.requires_order_verification is True


def test_multiple_blank_matching_orders_not_reconciled(
    app,
    authenticated_client
):
    work_item = make_work_item()

    order1 = make_order(work_item, "")
    order2 = make_order(work_item, "")

    make_part(order1)
    make_part(order2)

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_warning(
        authenticated_client,
        "Conflicting GM Supplier Orders"
    )

    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2

    assert not order1.order_number
    assert not order2.order_number


def test_numbered_and_blank_order_conflict(
    app,
    authenticated_client
):
    work_item = make_work_item()

    blank_order = make_order(work_item, "")
    numbered_order = make_order(work_item, "ORDER-1")

    make_part(blank_order)
    make_part(numbered_order)

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_warning(
        authenticated_client,
        "Conflicting GM Supplier Orders"
    )

    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2

    assert not blank_order.order_number
    assert numbered_order.order_number == "ORDER-1"


# --------------------------------------------------
# Reconciliation Conflicts
# --------------------------------------------------


def test_quantity_conflict_prevents_partial_reconciliation(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order = make_order(
        work_item,
        unverified=True
    )

    part = make_part(order)

    db.session.commit()

    import_order(
        authenticated_client,
        [
            order_row(quantity=6),
            order_row(part_number="PART-2")
        ]
    )

    assert_import_warning(
        authenticated_client,
        "differs from PartsTrack"
    )

    assert PartLine.query.count() == 1
    assert part.quantity_ordered == 5
    assert part.quantity_received == 2
    assert not part.description

    assert order.created_from_receipt is True
    assert work_item.requires_order_verification is True


def test_missing_existing_part_prevents_reconciliation(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order = make_order(
        work_item,
        unverified=True
    )

    make_part(order, part_number="PART-1")
    make_part(order, part_number="PART-2")

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row(part_number="PART-1")]
    )

    assert_import_warning(
        authenticated_client,
        "Existing part was not found"
    )

    assert PartLine.query.count() == 2
    assert order.created_from_receipt is True
    assert work_item.requires_order_verification is True


def test_duplicate_incoming_parts_prevent_reconciliation(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order = make_order(
        work_item,
        unverified=True
    )

    part = make_part(order)

    db.session.commit()

    import_order(
        authenticated_client,
        [
            order_row(part_number="PART-1"),
            order_row(part_number="part-1")
        ]
    )

    assert_import_warning(
        authenticated_client,
        "Multiple matching parts in the PBS Order Report"
    )

    assert PartLine.query.count() == 1
    assert part.quantity_received == 2
    assert order.created_from_receipt is True


def test_duplicate_existing_parts_prevent_reconciliation(
    app,
    authenticated_client
):
    work_item = make_work_item(unverified=True)

    order = make_order(
        work_item,
        unverified=True
    )

    make_part(order, part_number="PART-1")
    make_part(order, part_number="part-1")

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_warning(
        authenticated_client,
        "Multiple matching parts in PartsTrack"
    )

    assert PartLine.query.count() == 2
    assert order.created_from_receipt is True


# --------------------------------------------------
# Report Validation
# --------------------------------------------------


@pytest.mark.parametrize(
    "invalid_quantity",
    [0, -1, 1.5, "ABC"]
)
def test_invalid_order_quantity_rejected(
    app,
    authenticated_client,
    invalid_quantity
):
    import_order(
        authenticated_client,
        [order_row(quantity=invalid_quantity)]
    )

    assert_import_failed(
        authenticated_client,
        "Invalid quantity"
    )

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0


@pytest.mark.parametrize(
    "missing_column",
    DEFAULT_HEADINGS
)
def test_missing_required_column(
    app,
    authenticated_client,
    missing_column
):
    headings = [
        heading
        for heading in DEFAULT_HEADINGS
        if heading != missing_column
    ]

    import_order(
        authenticated_client,
        [order_row()],
        headings=headings
    )

    assert_import_failed(
        authenticated_client,
        "Required Excel column is missing"
    )

    assert WorkItem.query.count() == 0


@pytest.mark.parametrize(
    "header, expected_error",
    [
        ("INVALID HEADER", "PBS Order Number not found"),
        ("Order #", "PBS Order Number is empty")
    ]
)
def test_invalid_order_header(
    app,
    authenticated_client,
    header,
    expected_error
):
    import_order(
        authenticated_client,
        [order_row()],
        header=header
    )

    assert_import_failed(
        authenticated_client,
        expected_error
    )

    assert WorkItem.query.count() == 0


def test_conflicting_customer_names_rejected(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(customer="CUSTOMER ONE"),
            order_row(
                part_number="PART-2",
                customer="CUSTOMER TWO"
            )
        ]
    )

    assert_import_failed(
        authenticated_client,
        "Conflicting customer names"
    )

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0


def test_invalid_report_does_not_partially_import(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(),
            order_row(
                reference="INVALID # 1002",
                part_number="PART-2"
            )
        ]
    )

    assert_import_failed(
        authenticated_client,
        "Invalid Work Item Reference"
    )

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0


# --------------------------------------------------
# Database Integrity and Authentication
# --------------------------------------------------


def test_unrelated_work_item_preserved(
    app,
    authenticated_client
):
    work_item = make_work_item(number="9999")
    order = make_order(work_item)
    part = make_part(order)

    db.session.commit()

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 2
    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2

    assert work_item.number == "9999"
    assert work_item.customer == "EXISTING CUSTOMER"
    assert part.quantity_ordered == 5
    assert part.quantity_received == 2


def test_order_import_rolls_back_on_error(
    app,
    authenticated_client,
    monkeypatch
):
    calls = []

    def simulated_error(*args, **kwargs):
        calls.append(True)
        raise RuntimeError("Simulated notification failure")

    monkeypatch.setattr(
        "app.routes.notify_when_green",
        simulated_error
    )

    import_order(
        authenticated_client,
        [order_row()]
    )

    assert calls == [True]

    assert_import_failed(
        authenticated_client,
        "An unexpected error occurred"
    )

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0


def test_unauthenticated_order_import_blocked(
    app,
    client
):
    response = import_order(
        client,
        [order_row()]
    )

    assert "/login" in response.headers["Location"]

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0


# --------------------------------------------------
# UT-002 - Duplicate Incoming Part Numbers
# --------------------------------------------------


@pytest.mark.parametrize(
    "duplicate_part_number",
    ["PART-1", "part-1", "  PART-1  "]
)
def test_duplicate_parts_in_new_order_rejected(
    app,
    authenticated_client,
    duplicate_part_number
):
    import_order(
        authenticated_client,
        [
            order_row(part_number="PART-1", quantity=2),
            order_row(
                part_number=duplicate_part_number,
                quantity=1
            )
        ]
    )

    assert_import_warning(
        authenticated_client,
        "Multiple matching parts in the PBS Order Report"
    )

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0


def test_same_part_number_allowed_on_different_work_items(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(
                reference="Service Order # 1001",
                part_number="PART-1",
                quantity=2
            ),
            order_row(
                reference="Service Order # 1002",
                part_number="PART-1",
                quantity=3
            )
        ]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 2
    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2

    for number, quantity in [("1001", 2), ("1002", 3)]:

        work_item = WorkItem.query.filter_by(
            number=number,
            type="Work Order"
        ).one()

        assert len(work_item.parts_orders) == 1

        order = work_item.parts_orders[0]

        assert order.order_number == "ORDER-1"
        assert len(order.parts) == 1

        part = order.parts[0]

        assert part.part_number == "PART-1"
        assert part.quantity_ordered == quantity


def test_same_part_number_allowed_on_different_work_item_types(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(
                reference="Service Order # 1001",
                part_number="PART-1"
            ),
            order_row(
                reference="Estimate # 1001",
                part_number="PART-1"
            )
        ]
    )

    assert_import_success(authenticated_client)

    assert WorkItem.query.count() == 2
    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2


def test_multiple_quantity_creates_single_part_line(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(
                part_number="PART-1",
                quantity=5
            )
        ]
    )

    assert_import_success(authenticated_client)

    assert PartLine.query.count() == 1

    part = PartLine.query.one()

    assert part.quantity_ordered == 5
    assert part.quantity_received == 0


def test_duplicate_order_does_not_prevent_valid_order_import(
    app,
    authenticated_client
):
    import_order(
        authenticated_client,
        [
            order_row(
                reference="Service Order # 1001",
                part_number="PART-1",
                quantity=2
            ),
            order_row(
                reference="Service Order # 1001",
                part_number="PART-1",
                quantity=1
            ),
            order_row(
                reference="Service Order # 1002",
                part_number="PART-1",
                quantity=4
            )
        ]
    )

    assert_import_warning(
        authenticated_client,
        "Multiple matching parts in the PBS Order Report"
    )

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1

    work_item = WorkItem.query.one()
    part = PartLine.query.one()

    assert work_item.number == "1002"
    assert part.quantity_ordered == 4


def test_duplicate_order_preserves_existing_work_item(
    app,
    authenticated_client
):
    work_item = make_work_item()

    db.session.commit()

    work_item_id = work_item.id

    import_order(
        authenticated_client,
        [
            order_row(part_number="PART-1"),
            order_row(part_number="PART-1")
        ]
    )

    assert_import_warning(
        authenticated_client,
        "Multiple matching parts in the PBS Order Report"
    )

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0

    assert db.session.get(
        WorkItem,
        work_item_id
    ) is not None

    assert work_item.customer == "EXISTING CUSTOMER"
    assert work_item.requires_order_verification is False

