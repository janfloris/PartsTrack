
import pytest

from app import db
from app.models import WorkItem, PartsOrder, PartLine


def make_work_item(number="TEST-1001"):
    work_item = WorkItem(
        number=number,
        type="Work Order",
        customer="TEST CUSTOMER"
    )

    db.session.add(work_item)

    return work_item


def make_order(
    work_item,
    order_number,
    supplier="GM",
    created_from_receipt=False
):
    order = PartsOrder(
        work_item=work_item,
        supplier=supplier,
        order_number=order_number,
        created_from_receipt=created_from_receipt
    )

    db.session.add(order)

    return order


def make_part(order, part_number, ordered=5, received=0):
    part = PartLine(
        parts_order=order,
        part_number=part_number,
        quantity_ordered=ordered,
        quantity_received=received
    )

    db.session.add(part)

    return part


def test_add_multiple_parts_to_supplier_order(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    db.session.commit()

    details_response = authenticated_client.get(
        f"/work-item/{work_item.id}"
    )

    assert details_response.status_code == 200
    assert b"Parts to Add" in details_response.data
    assert b"Remove part" in details_response.data

    response = authenticated_client.post(
        f"/parts-order/{order.id}/add-part",
        data={
            "part_number": ["PART-1", "PART-2"],
            "description": ["First part", "Second part"],
            "quantity_ordered": ["5", "3"],
            "quantity_received": ["0", "1"],
            "notes": ["", "Second note"]
        }
    )

    assert response.status_code == 302
    assert [(part.part_number, part.quantity_ordered, part.quantity_received)
            for part in order.parts] == [
                ("PART-1", 5, 0),
                ("PART-2", 3, 1)
            ]


def test_add_multiple_parts_rejects_invalid_row_atomically(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    db.session.commit()

    response = authenticated_client.post(
        f"/parts-order/{order.id}/add-part",
        data={
            "part_number": ["PART-1", "PART-2"],
            "description": ["First part", "Second part"],
            "quantity_ordered": ["5", "3"],
            "quantity_received": ["0", "4"],
            "notes": ["", ""]
        }
    )

    assert response.status_code == 302
    assert order.parts == []


def test_edit_part_from_work_item_modal_flow(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")
    part = make_part(order, "PART-1")
    db.session.commit()

    details_response = authenticated_client.get(
        f"/work-item/{work_item.id}"
    )

    assert details_response.status_code == 200
    assert b'id="editPartModal"' in details_response.data
    assert (
        f'data-edit-url="/part/{part.id}/edit"'.encode()
        in details_response.data
    )

    response = authenticated_client.post(
        f"/part/{part.id}/edit",
        data={
            "part_number": "PART-1-UPDATED",
            "description": "Updated description",
            "quantity_ordered": "6",
            "quantity_received": "2",
            "notes": "Updated note"
        }
    )

    assert response.status_code == 302
    assert response.location.endswith(f"/work-item/{work_item.id}")
    assert part.part_number == "PART-1-UPDATED"
    assert part.quantity_ordered == 6
    assert part.quantity_received == 2

    invalid_response = authenticated_client.post(
        f"/part/{part.id}/edit",
        data={
            "part_number": "PART-1-UPDATED",
            "description": "Updated description",
            "quantity_ordered": "2",
            "quantity_received": "3",
            "notes": "Updated note"
        }
    )

    assert invalid_response.status_code == 302
    assert invalid_response.location.endswith(f"/work-item/{work_item.id}")
    assert part.quantity_ordered == 6
    assert part.quantity_received == 2


def test_blank_supplier_order_number_allowed(app):
    work_item = make_work_item()
    order = make_order(work_item, "")

    db.session.commit()

    assert order.id is not None
    assert order.order_number == ""
    assert PartsOrder.query.count() == 1


def test_delete_supplier_order_and_parts(
    app,
    authenticated_client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")

    make_part(order, "PART-1")
    make_part(order, "PART-2")

    db.session.commit()

    order_id = order.id
    work_item_id = work_item.id

    response = authenticated_client.post(
        f"/parts-order/{order_id}/delete"
    )

    assert response.status_code == 302
    assert db.session.get(PartsOrder, order_id) is None
    assert PartLine.query.count() == 0
    assert db.session.get(WorkItem, work_item_id) is not None


def test_delete_order_preserves_other_orders(
    app,
    authenticated_client
):
    work_item = make_work_item()

    order1 = make_order(work_item, "ORDER-1")
    order2 = make_order(work_item, "ORDER-2")

    make_part(order1, "PART-1")
    remaining_part = make_part(
        order2,
        "PART-2",
        ordered=5,
        received=2
    )

    db.session.commit()

    order1_id = order1.id
    order2_id = order2.id
    part_id = remaining_part.id

    response = authenticated_client.post(
        f"/parts-order/{order1_id}/delete"
    )

    assert response.status_code == 302
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1

    assert db.session.get(PartsOrder, order2_id) is not None

    saved_part = db.session.get(PartLine, part_id)

    assert saved_part is not None
    assert saved_part.quantity_ordered == 5
    assert saved_part.quantity_received == 2


def test_delete_order_preserves_other_work_items(
    app,
    authenticated_client
):
    work_item1 = make_work_item("TEST-1001")
    work_item2 = make_work_item("TEST-1002")

    order1 = make_order(work_item1, "ORDER-1")
    order2 = make_order(work_item2, "ORDER-2")

    make_part(order1, "PART-1")
    make_part(order2, "PART-2")

    db.session.commit()

    order1_id = order1.id
    order2_id = order2.id

    response = authenticated_client.post(
        f"/parts-order/{order1_id}/delete"
    )

    assert response.status_code == 302
    assert WorkItem.query.count() == 2
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1
    assert db.session.get(PartsOrder, order2_id) is not None


@pytest.mark.parametrize(
    "remaining_unverified",
    [False, True]
)
def test_delete_order_recalculates_verification(
    app,
    authenticated_client,
    remaining_unverified
):
    work_item = make_work_item()
    work_item.requires_order_verification = True

    order1 = make_order(
        work_item,
        "ORDER-1",
        created_from_receipt=True
    )

    order2 = make_order(
        work_item,
        "ORDER-2",
        created_from_receipt=remaining_unverified
    )

    make_part(order1, "PART-1")
    make_part(order2, "PART-2")

    db.session.commit()

    order_id = order1.id
    work_item_id = work_item.id

    response = authenticated_client.post(
        f"/parts-order/{order_id}/delete"
    )

    assert response.status_code == 302
    assert db.session.get(PartsOrder, order_id) is None

    saved_item = db.session.get(WorkItem, work_item_id)

    assert (
        saved_item.requires_order_verification
        == remaining_unverified
    )


def test_delete_nonexistent_order(
    app,
    authenticated_client
):
    response = authenticated_client.post(
        "/parts-order/999999/delete"
    )

    assert response.status_code == 404


def test_unauthenticated_order_deletion_blocked(
    app,
    client
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")

    make_part(order, "PART-1")

    db.session.commit()

    order_id = order.id

    response = client.post(
        f"/parts-order/{order_id}/delete"
    )

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1


def test_delete_order_rolls_back_on_error(
    app,
    authenticated_client,
    monkeypatch
):
    work_item = make_work_item()
    order = make_order(work_item, "ORDER-1")

    make_part(order, "PART-1")

    db.session.commit()

    order_id = order.id

    def simulated_error(*args, **kwargs):
        raise RuntimeError("Simulated notification failure")

    monkeypatch.setattr(
        "app.routes.notify_when_green",
        simulated_error
    )

    response = authenticated_client.post(
        f"/parts-order/{order_id}/delete"
    )

    assert response.status_code == 302
    assert db.session.get(PartsOrder, order_id) is not None
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1
