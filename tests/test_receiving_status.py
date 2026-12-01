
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
