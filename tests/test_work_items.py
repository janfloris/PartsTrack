
import pytest

from sqlalchemy.exc import IntegrityError

from app import db
from app.models import WorkItem, PartsOrder, PartLine


def make_work_item(number="TEST-1001", item_type="Work Order"):
    return WorkItem(
        number=number,
        type=item_type,
        customer="TEST CUSTOMER"
    )


def test_duplicate_work_item_prevented(app):
    db.session.add(make_work_item())
    db.session.commit()

    db.session.add(make_work_item())

    with pytest.raises(IntegrityError):
        db.session.commit()

    db.session.rollback()

    assert WorkItem.query.count() == 1


def test_same_number_different_types_allowed(app):
    db.session.add_all([
        make_work_item("TEST-1001", "Work Order"),
        make_work_item("TEST-1001", "Estimate")
    ])

    db.session.commit()

    assert WorkItem.query.count() == 2


def test_different_numbers_same_type_allowed(app):
    db.session.add_all([
        make_work_item("TEST-1001"),
        make_work_item("TEST-1002")
    ])

    db.session.commit()

    assert WorkItem.query.count() == 2


def test_archive_work_item_preserves_parts(app):
    work_item = make_work_item()

    order = PartsOrder(
        work_item=work_item,
        supplier="GM",
        order_number="TEST-ORDER"
    )

    part = PartLine(
        parts_order=order,
        part_number="TEST-PART",
        quantity_ordered=5,
        quantity_received=2
    )

    db.session.add_all([work_item, order, part])
    db.session.commit()

    work_item.is_archived = True
    db.session.commit()

    assert work_item.is_archived is True
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1
    assert part.quantity_ordered == 5
    assert part.quantity_received == 2


def test_restore_archived_work_item(app):
    work_item = make_work_item()
    work_item.is_archived = True

    db.session.add(work_item)
    db.session.commit()

    work_item.is_archived = False
    db.session.commit()

    assert work_item.is_archived is False
    assert WorkItem.query.count() == 1


def test_delete_work_item_cascades(app):
    work_item = make_work_item()

    order = PartsOrder(
        work_item=work_item,
        supplier="GM"
    )

    part = PartLine(
        parts_order=order,
        part_number="TEST-PART",
        quantity_ordered=1,
        quantity_received=0
    )

    db.session.add_all([work_item, order, part])
    db.session.commit()

    db.session.delete(work_item)
    db.session.commit()

    assert WorkItem.query.count() == 0
    assert PartsOrder.query.count() == 0
    assert PartLine.query.count() == 0
