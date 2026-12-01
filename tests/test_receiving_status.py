
import pytest

from app.models import WorkItem, PartsOrder, PartLine
from app.routes import get_receiving_status


def make_work_item(orders):
    work_item = WorkItem(
        number="TEST-1001",
        type="Work Order",
        customer="TEST CUSTOMER"
    )

    for order_index, parts in enumerate(orders, start=1):
        order = PartsOrder(
            supplier=f"TEST SUPPLIER {order_index}",
            order_number=f"TEST-ORDER-{order_index}"
        )

        work_item.parts_orders.append(order)

        for part_index, quantities in enumerate(parts, start=1):
            ordered, received = quantities

            part = PartLine(
                part_number=f"TEST-PART-{order_index}-{part_index}",
                quantity_ordered=ordered,
                quantity_received=received
            )

            order.parts.append(part)

    return work_item


@pytest.mark.parametrize(
    "orders, expected",
    [
        ([], "Red"),
        ([[]], "Red"),
        ([[(5, 0)]], "Red"),
        ([[(5, 2)]], "Yellow"),
        ([[(5, 5)]], "Green"),
        ([[(5, 6)]], "Green"),
        ([[(2, 0), (3, 0)]], "Red"),
        ([[(2, 2), (3, 0)]], "Yellow"),
        ([[(2, 2), (3, 3)]], "Green"),
        ([[(2, 0)], [(3, 0)]], "Red"),
        ([[(2, 2)], [(3, 0)]], "Yellow"),
        ([[(2, 2)], [(3, 3)]], "Green"),
        ([[(2, 1)], [(3, 2)]], "Yellow"),
    ],
    ids=[
        "no_supplier_orders",
        "supplier_order_without_parts",
        "single_part_not_received",
        "single_part_partially_received",
        "single_part_fully_received",
        "single_part_over_received",
        "multiple_parts_not_received",
        "multiple_parts_partially_received",
        "multiple_parts_fully_received",
        "multiple_orders_not_received",
        "multiple_orders_partially_received",
        "multiple_orders_fully_received",
        "multiple_orders_partial_quantities",
    ]
)
def test_receiving_status(orders, expected):
    work_item = make_work_item(orders)

    assert get_receiving_status(work_item) == expected


@pytest.mark.parametrize(
    "quantities, expected",
    [
        ([(2, 3), (1, 0)], "Yellow"),
        ([(2, 5), (3, 0)], "Yellow"),
        ([(5, 7), (5, 3)], "Yellow"),
        ([(2, 3), (1, 1)], "Green"),
        ([(5, 7), (5, 5)], "Green")
    ]
)
def test_over_received_parts_do_not_mask_missing_parts(
    quantities,
    expected
):
    work_item = WorkItem(
        number="TEST-1001",
        type="Work Order",
        customer="TEST CUSTOMER"
    )

    order = PartsOrder(
        work_item=work_item,
        supplier="GM"
    )

    for index, (ordered, received) in enumerate(quantities):
        PartLine(
            parts_order=order,
            part_number=f"PART-{index + 1}",
            quantity_ordered=ordered,
            quantity_received=received
        )

    assert get_receiving_status(work_item) == expected


def test_over_received_part_does_not_mask_missing_part_in_another_order():
    work_item = WorkItem(
        number="TEST-1002",
        type="Work Order",
        customer="TEST CUSTOMER"
    )

    order1 = PartsOrder(
        work_item=work_item,
        supplier="GM"
    )

    order2 = PartsOrder(
        work_item=work_item,
        supplier="OTHER SUPPLIER"
    )

    PartLine(
        parts_order=order1,
        part_number="PART-1",
        quantity_ordered=2,
        quantity_received=3
    )

    PartLine(
        parts_order=order2,
        part_number="PART-2",
        quantity_ordered=1,
        quantity_received=0
    )

    assert get_receiving_status(work_item) == "Yellow"
