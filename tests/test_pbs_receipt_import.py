
import io

import pytest

from app import db
from app.models import (
    WorkItem,
    PartsOrder,
    PartLine,
    ReceiptImport
)

from test_pbs_receipt_parser import make_receipt


@pytest.fixture(autouse=True)
def disable_notifications(monkeypatch):
    monkeypatch.setattr(
        "app.routes.notify_when_green",
        lambda *args, **kwargs: None
    )


def make_work_item(number="1001"):
    work_item = WorkItem(
        number=number,
        type="Work Order",
        customer="TEST CUSTOMER"
    )

    db.session.add(work_item)

    return work_item


def make_order(work_item, order_number="", supplier="GM"):
    order = PartsOrder(
        work_item=work_item,
        supplier=supplier,
        order_number=order_number,
        created_from_receipt=False
    )

    db.session.add(order)

    return order


def make_part(order, part_number="PART-1", ordered=5, received=0):
    part = PartLine(
        parts_order=order,
        part_number=part_number,
        description="TEST PART",
        quantity_ordered=ordered,
        quantity_received=received
    )

    db.session.add(part)

    return part


def receipt_row(
    order_number="ORDER-1",
    part_number="PART-1",
    reference="SO: 1001",
    ordered=5,
    received=2,
    cancelled=0
):
    return [
        order_number,
        part_number,
        "SOP",
        reference,
        ordered,
        received,
        cancelled
    ]


def import_receipt(client, rows, filename="receipt.xlsx"):
    file_bytes = make_receipt(rows)

    response = client.post(
        "/import-pbs-receipts",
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


def get_receipt_history():
    return ReceiptImport.query.one()


# --------------------------------------------------
# Existing GM Part Matching
# --------------------------------------------------


@pytest.mark.parametrize(
    "existing_order_number",
    ["", None, "ORDER-1", "DIFFERENT-ORDER"]
)
def test_existing_gm_part_matched(
    app,
    authenticated_client,
    existing_order_number
):
    work_item = make_work_item()

    order = make_order(
        work_item,
        existing_order_number
    )

    part = make_part(order)

    db.session.commit()

    part_id = part.id
    order_id = order.id

    import_receipt(
        authenticated_client,
        [receipt_row()]
    )

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1

    saved_part = db.session.get(PartLine, part_id)
    saved_order = db.session.get(PartsOrder, order_id)

    assert saved_part.quantity_received == 2
    assert saved_part.quantity_ordered == 5
    assert saved_part.description == "TEST PART"

    expected_order_number = (
        existing_order_number or "ORDER-1"
    )

    assert saved_order.order_number == expected_order_number
    assert saved_order.created_from_receipt is False

    assert get_receipt_history().parts_updated == 1


def test_gm_matching_normalizes_case_and_whitespace(
    app,
    authenticated_client
):
    work_item = make_work_item()

    order = make_order(
        work_item,
        supplier=" gm "
    )

    part = make_part(
        order,
        part_number=" part-1 "
    )

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row()]
    )

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1
    assert part.quantity_received == 2
    assert order.order_number == "ORDER-1"


# --------------------------------------------------
# Blank GM Supplier Order Numbers
# --------------------------------------------------


def test_blank_order_number_populated_when_all_parts_match(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item)

    part1 = make_part(order, "PART-1")
    part2 = make_part(order, "PART-2")

    db.session.commit()

    import_receipt(
        authenticated_client,
        [
            receipt_row(part_number="PART-1"),
            receipt_row(part_number="PART-2")
        ]
    )

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 2

    assert order.order_number == "ORDER-1"
    assert part1.quantity_received == 2
    assert part2.quantity_received == 2


def test_blank_order_number_preserved_when_part_missing(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item)

    part1 = make_part(order, "PART-1")
    part2 = make_part(order, "PART-2")

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(part_number="PART-1")]
    )

    assert not order.order_number

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 2

    assert part1.quantity_received == 2
    assert part2.quantity_received == 0


def test_blank_order_number_preserved_when_parts_have_different_orders(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item)

    part1 = make_part(order, "PART-1")
    part2 = make_part(order, "PART-2")

    db.session.commit()

    import_receipt(
        authenticated_client,
        [
            receipt_row(
                order_number="ORDER-1",
                part_number="PART-1"
            ),
            receipt_row(
                order_number="ORDER-2",
                part_number="PART-2"
            )
        ]
    )

    assert not order.order_number

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 2

    assert part1.quantity_received == 2
    assert part2.quantity_received == 2


def test_blank_order_number_not_assigned_if_already_used(
    app,
    authenticated_client
):
    work_item = make_work_item()

    blank_order = make_order(work_item, "")
    existing_order = make_order(work_item, "ORDER-1")

    part1 = make_part(blank_order, "PART-1")
    part2 = make_part(existing_order, "PART-2")

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(part_number="PART-1")]
    )

    assert not blank_order.order_number
    assert existing_order.order_number == "ORDER-1"

    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2

    assert part1.quantity_received == 2
    assert part2.quantity_received == 0


# --------------------------------------------------
# Duplicate and Ambiguous Part Matching
# --------------------------------------------------


def test_multiple_matching_parts_resolved_by_order_number(
    app,
    authenticated_client
):
    work_item = make_work_item()

    order1 = make_order(work_item, "ORDER-1")
    order2 = make_order(work_item, "ORDER-2")

    part1 = make_part(order1)
    part2 = make_part(order2)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(order_number="ORDER-2")]
    )

    assert part1.quantity_received == 0
    assert part2.quantity_received == 2

    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2


def test_ambiguous_matching_parts_not_updated(
    app,
    authenticated_client
):
    work_item = make_work_item()

    order1 = make_order(work_item, "ORDER-1")
    order2 = make_order(work_item, "ORDER-2")

    part1 = make_part(order1)
    part2 = make_part(order2)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(order_number="ORDER-3")]
    )

    assert part1.quantity_received == 0
    assert part2.quantity_received == 0

    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2

    history = get_receipt_history()

    assert history.parts_updated == 0
    assert "Multiple matching GM parts" in history.warnings


def test_non_gm_part_not_used_for_gm_receipt(
    app,
    authenticated_client
):
    work_item = make_work_item()

    order = make_order(
        work_item,
        supplier="OTHER SUPPLIER"
    )

    original_part = make_part(order)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row()]
    )

    assert original_part.quantity_received == 0

    gm_order = PartsOrder.query.filter_by(
        supplier="GM"
    ).one()

    assert gm_order.parts[0].quantity_received == 2
    assert gm_order.created_from_receipt is True

    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2
    assert work_item.requires_order_verification is True


# --------------------------------------------------
# Missing Records
# --------------------------------------------------


def test_missing_work_item_created(
    app,
    authenticated_client
):
    import_receipt(
        authenticated_client,
        [receipt_row()]
    )

    work_item = WorkItem.query.one()
    order = PartsOrder.query.one()
    part = PartLine.query.one()

    assert work_item.number == "1001"
    assert work_item.type == "Work Order"
    assert work_item.customer == "<Import Created>"
    assert work_item.requires_order_verification is True

    assert order.supplier == "GM"
    assert order.order_number == "ORDER-1"
    assert order.created_from_receipt is True

    assert part.part_number == "PART-1"
    assert part.quantity_ordered == 5
    assert part.quantity_received == 2

    assert get_receipt_history().parts_updated == 1


def test_missing_part_added_to_existing_order(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")

    original_part = make_part(order, "PART-1")

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(part_number="PART-2")]
    )

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 2

    assert original_part.quantity_received == 0

    new_part = PartLine.query.filter_by(
        part_number="PART-2"
    ).one()

    assert new_part.quantity_received == 2
    assert order.created_from_receipt is True
    assert work_item.requires_order_verification is True


# --------------------------------------------------
# Duplicate Receipt Prevention
# --------------------------------------------------


def test_duplicate_receipt_does_not_receive_twice(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order)

    db.session.commit()

    rows = [receipt_row()]

    import_receipt(authenticated_client, rows)

    assert part.quantity_received == 2

    import_receipt(authenticated_client, rows)

    assert part.quantity_received == 2
    assert ReceiptImport.query.count() == 1
    assert PartLine.query.count() == 1


def test_renamed_receipt_still_detected_as_duplicate(
    app,
    authenticated_client
):
    rows = [receipt_row()]

    import_receipt(
        authenticated_client,
        rows,
        filename="original.xlsx"
    )

    import_receipt(
        authenticated_client,
        rows,
        filename="renamed.xlsx"
    )

    assert ReceiptImport.query.count() == 1
    assert PartLine.query.one().quantity_received == 2


def test_distinct_receipts_accumulate_quantities(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(received=2)]
    )

    import_receipt(
        authenticated_client,
        [receipt_row(received=3)]
    )

    assert part.quantity_received == 5
    assert ReceiptImport.query.count() == 2
    assert PartLine.query.count() == 1


# --------------------------------------------------
# Quantity Validation
# --------------------------------------------------


def test_receipt_cannot_exceed_ordered_quantity(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")

    part = make_part(
        order,
        ordered=5,
        received=4
    )

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(received=2)]
    )

    assert part.quantity_received == 4
    assert part.quantity_ordered == 5

    history = get_receipt_history()

    assert history.parts_updated == 0
    assert "would exceed the ordered quantity" in history.warnings


def test_ordered_quantity_mismatch_requires_verification(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order, ordered=5)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(ordered=6, received=2)]
    )

    assert part.quantity_ordered == 5
    assert part.quantity_received == 2

    assert order.created_from_receipt is True
    assert work_item.requires_order_verification is True

    assert "differs from PartsTrack" in (
        get_receipt_history().warnings
    )


def test_cancelled_quantity_does_not_reduce_ordered_quantity(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [
            receipt_row(
                ordered=5,
                received=2,
                cancelled=3
            )
        ]
    )

    assert part.quantity_ordered == 5
    assert part.quantity_received == 2

    assert "3 cancelled" in get_receipt_history().warnings


def test_zero_receipt_quantity_does_not_update_part(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")

    part = make_part(order, received=1)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(received=0)]
    )

    assert part.quantity_received == 1
    assert get_receipt_history().parts_updated == 0


@pytest.mark.parametrize(
    "ordered, received",
    [
        (0, 0),
        (5, 6)
    ]
)
def test_invalid_receipt_quantities_do_not_create_records(
    app,
    authenticated_client,
    ordered,
    received
):
    import_receipt(
        authenticated_client,
        [
            receipt_row(
                ordered=ordered,
                received=received
            )
        ]
    )

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0

    assert get_receipt_history().parts_updated == 0


# --------------------------------------------------
# Database Integrity
# --------------------------------------------------


def test_unrelated_work_items_preserved(
    app,
    authenticated_client
):
    work_item1 = make_work_item("1001")
    work_item2 = make_work_item("1002")

    order1 = make_order(work_item1, "ORDER-1")
    order2 = make_order(work_item2, "ORDER-1")

    part1 = make_part(order1)
    part2 = make_part(order2, received=1)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [receipt_row(reference="SO: 1001")]
    )

    assert part1.quantity_received == 2
    assert part2.quantity_received == 1

    assert WorkItem.query.count() == 2
    assert PartsOrder.query.count() == 2
    assert PartLine.query.count() == 2


def test_invalid_report_does_not_partially_import(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order)

    db.session.commit()

    import_receipt(
        authenticated_client,
        [
            receipt_row(),
            receipt_row(
                part_number="PART-2",
                reference="INVALID: 1001"
            )
        ]
    )

    assert part.quantity_received == 0
    assert PartLine.query.count() == 1
    assert ReceiptImport.query.count() == 0


def test_receipt_import_rolls_back_on_error(
    app,
    authenticated_client,
    monkeypatch
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order)

    db.session.commit()

    calls = []

    def simulated_error(*args, **kwargs):
        calls.append(True)
        raise RuntimeError("Simulated notification failure")

    monkeypatch.setattr(
        "app.routes.notify_when_green",
        simulated_error
    )

    import_receipt(
        authenticated_client,
        [receipt_row()]
    )

    assert calls == [True]
    assert part.quantity_received == 0

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1
    assert ReceiptImport.query.count() == 0


def test_unauthenticated_receipt_import_blocked(
    app,
    client
):
    response = import_receipt(
        client,
        [receipt_row()]
    )

    assert "/login" in response.headers["Location"]

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0
    assert ReceiptImport.query.count() == 0
