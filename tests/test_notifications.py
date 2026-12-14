
import pytest

from flask import url_for

from app import db
from app.models import (
    User,
    WorkItem,
    PartsOrder,
    PartLine,
    Notification
)

from app.routes import notify_when_green


# --------------------------------------------------
# Test Helpers
# --------------------------------------------------


def make_user(username="employee2", active=True, role="employee"):
    user = User(
        username=username,
        role=role,
        is_active=active
    )

    user.set_password("test-password")

    db.session.add(user)
    db.session.flush()

    return user


def make_work_item(
    number="1001",
    ordered=5,
    received=5,
    archived=False,
    unverified=False
):
    work_item = WorkItem(
        number=number,
        type="Work Order",
        customer="TEST CUSTOMER",
        is_archived=archived,
        requires_order_verification=unverified
    )

    order = PartsOrder(
        work_item=work_item,
        supplier="GM",
        order_number="ORDER-1"
    )

    part = PartLine(
        parts_order=order,
        part_number="PART-1",
        quantity_ordered=ordered,
        quantity_received=received
    )

    db.session.add_all([work_item, order, part])
    db.session.flush()

    return work_item


def get_current_user():
    return User.query.filter_by(
        username="testuser"
    ).one()


def make_notification(
    user,
    work_item,
    is_read=False,
    message="TEST NOTIFICATION"
):
    notification = Notification(
        user_id=user.id,
        work_item_id=work_item.id,
        message=message,
        is_read=is_read
    )

    db.session.add(notification)
    db.session.commit()

    return notification


# --------------------------------------------------
# Notification Creation
# --------------------------------------------------


@pytest.mark.parametrize(
    "previous_status",
    ["Red", "Yellow"]
)
def test_notification_created_when_status_becomes_green(
    app,
    previous_status
):
    user = make_user()
    work_item = make_work_item()

    notify_when_green(work_item, previous_status)

    db.session.commit()

    notification = Notification.query.one()

    assert notification.user_id == user.id
    assert notification.work_item_id == work_item.id
    assert notification.is_read is False

    assert notification.message == (
        "All parts received for Work Order 1001. "
        "Ready for scheduling."
    )


@pytest.mark.parametrize(
    "received",
    [0, 1, 4]
)
def test_no_notification_when_parts_outstanding(
    app,
    received
):
    make_user()

    work_item = make_work_item(
        ordered=5,
        received=received
    )

    notify_when_green(work_item, "Red")

    db.session.commit()

    assert Notification.query.count() == 0


def test_no_notification_when_already_green(app):
    make_user()
    work_item = make_work_item()

    notify_when_green(work_item, "Green")

    db.session.commit()

    assert Notification.query.count() == 0


def test_green_to_green_does_not_duplicate_notification(app):
    make_user()
    work_item = make_work_item()

    notify_when_green(work_item, "Yellow")
    db.session.commit()

    assert Notification.query.count() == 1

    notify_when_green(work_item, "Green")
    db.session.commit()

    assert Notification.query.count() == 1


def test_all_active_users_receive_notification(app):
    employee = make_user("employee")
    admin = make_user("admin", role="admin")
    inactive = make_user("inactive", active=False)

    work_item = make_work_item()

    notify_when_green(work_item, "Yellow")

    db.session.commit()

    notifications = Notification.query.all()

    recipient_ids = {
        notification.user_id
        for notification in notifications
    }

    assert len(notifications) == 2
    assert recipient_ids == {employee.id, admin.id}
    assert inactive.id not in recipient_ids


def test_no_notification_when_no_active_users(app):
    make_user(active=False)

    work_item = make_work_item()

    notify_when_green(work_item, "Yellow")

    db.session.commit()

    assert Notification.query.count() == 0


# --------------------------------------------------
# Archived and Unverified Work Items
# --------------------------------------------------


def test_archived_work_item_does_not_notify(app):
    make_user()

    work_item = make_work_item(
        archived=True
    )

    notify_when_green(work_item, "Yellow")

    db.session.commit()

    assert Notification.query.count() == 0


def test_unverified_work_item_does_not_notify(app):
    make_user()

    work_item = make_work_item(
        unverified=True
    )

    notify_when_green(work_item, "Yellow")

    db.session.commit()

    assert Notification.query.count() == 0


def test_verified_green_work_item_can_notify(app):
    make_user()

    work_item = make_work_item(
        unverified=True
    )

    notify_when_green(work_item, "Yellow")
    db.session.commit()

    assert Notification.query.count() == 0

    work_item.requires_order_verification = False

    notify_when_green(work_item, "Red")
    db.session.commit()

    assert Notification.query.count() == 1


def test_restored_green_work_item_can_notify(app):
    make_user()

    work_item = make_work_item(
        archived=True
    )

    notify_when_green(work_item, "Yellow")
    db.session.commit()

    assert Notification.query.count() == 0

    work_item.is_archived = False

    notify_when_green(work_item, "Red")
    db.session.commit()

    assert Notification.query.count() == 1


# --------------------------------------------------
# Notification Read Status
# --------------------------------------------------


def test_user_can_mark_notification_read(
    app,
    authenticated_client
):
    user = get_current_user()
    work_item = make_work_item()

    notification = make_notification(
        user,
        work_item
    )

    response = authenticated_client.post(
        f"/notifications/{notification.id}/read"
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/notifications"

    db.session.refresh(notification)

    assert notification.is_read is True
    assert Notification.query.count() == 1


def test_marking_read_twice_is_safe(
    app,
    authenticated_client
):
    user = get_current_user()
    work_item = make_work_item()

    notification = make_notification(
        user,
        work_item,
        is_read=True
    )

    response = authenticated_client.post(
        f"/notifications/{notification.id}/read"
    )

    assert response.status_code == 302

    db.session.refresh(notification)

    assert notification.is_read is True
    assert Notification.query.count() == 1


# --------------------------------------------------
# Notification Dismissal
# --------------------------------------------------


@pytest.mark.parametrize("ajax", [False, True])
def test_clear_all_notifications_only_removes_current_users_notifications(authenticated_client, ajax):
    user = get_current_user()
    other_user = make_user()
    work_item = make_work_item()
    make_notification(user, work_item)
    make_notification(user, work_item, is_read=True)
    other_notification = make_notification(other_user, work_item)
    db.session.commit()
    other_notification_id = other_notification.id
    work_item_id = work_item.id

    page = authenticated_client.get("/notifications")
    assert b'action="/notifications/clear"' in page.data
    assert authenticated_client.get("/notifications/clear").status_code == 405

    dashboard = authenticated_client.get("/")
    assert b'class="clear-notifications-form' in dashboard.data

    if ajax:
        response = authenticated_client.post(
            "/notifications/clear", headers={"X-Requested-With": "XMLHttpRequest"}
        )
        assert response.json == {"success": True, "unread_count": 0}
        page = authenticated_client.get("/notifications")
    else:
        page = authenticated_client.post("/notifications/clear", follow_redirects=True)
    assert page.status_code == 200
    assert b"You don't have any notifications yet." in page.data
    assert b'action="/notifications/clear"' not in page.data
    assert authenticated_client.get("/notifications/check").json["unread_count"] == 0
    assert Notification.query.one().id == other_notification_id
    assert db.session.get(WorkItem, work_item_id) is not None


def test_user_can_dismiss_notification(
    app,
    authenticated_client
):
    user = get_current_user()
    work_item = make_work_item()

    notification = make_notification(
        user,
        work_item
    )

    notification_id = notification.id

    response = authenticated_client.post(
        f"/notifications/{notification_id}/dismiss"
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/notifications"

    assert db.session.get(
        Notification,
        notification_id
    ) is None

    assert WorkItem.query.count() == 1
    assert PartsOrder.query.count() == 1
    assert PartLine.query.count() == 1


def test_ajax_dismiss_returns_updated_unread_count(
    app,
    authenticated_client
):
    user = get_current_user()
    work_item = make_work_item()

    notification1 = make_notification(
        user,
        work_item
    )

    notification2 = make_notification(
        user,
        work_item
    )

    make_notification(
        user,
        work_item,
        is_read=True
    )

    response = authenticated_client.post(
        f"/notifications/{notification1.id}/dismiss",
        headers={
            "X-Requested-With": "XMLHttpRequest"
        }
    )

    assert response.status_code == 200

    assert response.get_json() == {
        "success": True,
        "unread_count": 1
    }

    assert Notification.query.count() == 2
    assert notification2.is_read is False


def test_dismissing_notification_preserves_other_users_notifications(
    app,
    authenticated_client
):
    user = get_current_user()
    other_user = make_user()
    work_item = make_work_item()

    own_notification = make_notification(
        user,
        work_item
    )

    other_notification = make_notification(
        other_user,
        work_item
    )

    other_id = other_notification.id

    response = authenticated_client.post(
        f"/notifications/{own_notification.id}/dismiss"
    )

    assert response.status_code == 302
    assert Notification.query.count() == 1

    assert db.session.get(
        Notification,
        other_id
    ) is not None


# --------------------------------------------------
# Opening Notifications
# --------------------------------------------------


@pytest.mark.parametrize(
    "already_read",
    [False, True]
)
def test_open_notification_redirects_to_work_item(
    app,
    authenticated_client,
    already_read
):
    user = get_current_user()
    work_item = make_work_item()

    notification = make_notification(
        user,
        work_item,
        is_read=already_read
    )

    with app.test_request_context():
        expected_url = url_for(
            "main.work_item_details",
            item_id=work_item.id
        )

    response = authenticated_client.post(
        f"/notifications/{notification.id}/open"
    )

    assert response.status_code == 302
    assert response.headers["Location"] == expected_url

    db.session.refresh(notification)

    assert notification.is_read is True


# --------------------------------------------------
# Notification Ownership and Authorization
# --------------------------------------------------


@pytest.mark.parametrize(
    "action",
    ["read", "dismiss", "open"]
)
def test_user_cannot_modify_another_users_notification(
    app,
    authenticated_client,
    action
):
    other_user = make_user()
    work_item = make_work_item()

    notification = make_notification(
        other_user,
        work_item
    )

    response = authenticated_client.post(
        f"/notifications/{notification.id}/{action}"
    )

    assert response.status_code == 403

    db.session.refresh(notification)

    assert notification.is_read is False
    assert Notification.query.count() == 1


@pytest.mark.parametrize(
    "action",
    ["read", "dismiss", "open"]
)
def test_admin_cannot_modify_another_users_notification(
    app,
    admin_client,
    action
):
    other_user = make_user()
    work_item = make_work_item()

    notification = make_notification(
        other_user,
        work_item
    )

    response = admin_client.post(
        f"/notifications/{notification.id}/{action}"
    )

    assert response.status_code == 403

    db.session.refresh(notification)

    assert notification.is_read is False
    assert Notification.query.count() == 1


@pytest.mark.parametrize(
    "action",
    ["read", "dismiss", "open"]
)
def test_nonexistent_notification_returns_404(
    authenticated_client,
    action
):
    response = authenticated_client.post(
        f"/notifications/999999/{action}"
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "action",
    ["read", "dismiss", "open"]
)
def test_anonymous_user_cannot_modify_notification(
    app,
    client,
    action
):
    user = make_user()
    work_item = make_work_item()

    notification = make_notification(
        user,
        work_item
    )

    response = client.post(
        f"/notifications/{notification.id}/{action}"
    )

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    db.session.refresh(notification)

    assert notification.is_read is False
    assert Notification.query.count() == 1


# --------------------------------------------------
# Notification Check API
# --------------------------------------------------


def test_notification_check_returns_zero_when_empty(
    authenticated_client
):
    response = authenticated_client.get(
        "/notifications/check"
    )

    assert response.status_code == 200

    assert response.get_json() == {
        "unread_count": 0,
        "notifications": []
    }


def test_notification_check_returns_only_own_unread_notifications(
    app,
    authenticated_client
):
    user = get_current_user()
    other_user = make_user()
    work_item = make_work_item()

    unread = make_notification(
        user,
        work_item,
        message="UNREAD NOTIFICATION"
    )

    make_notification(
        user,
        work_item,
        is_read=True
    )

    make_notification(
        other_user,
        work_item
    )

    response = authenticated_client.get(
        "/notifications/check"
    )

    assert response.status_code == 200

    assert response.get_json() == {
        "unread_count": 1,
        "notifications": [
            {
                "id": unread.id,
                "message": "UNREAD NOTIFICATION",
                "work_item_id": work_item.id
            }
        ]
    }


def test_notification_check_returns_newest_first(
    app,
    authenticated_client
):
    user = get_current_user()
    work_item = make_work_item()

    older = make_notification(
        user,
        work_item,
        message="OLDER"
    )

    newer = make_notification(
        user,
        work_item,
        message="NEWER"
    )

    response = authenticated_client.get(
        "/notifications/check"
    )

    assert response.status_code == 200

    data = response.get_json()

    assert data["unread_count"] == 2

    assert [
        notification["id"]
        for notification in data["notifications"]
    ] == [newer.id, older.id]


def test_anonymous_notification_check_blocked(client):
    response = client.get(
        "/notifications/check"
    )

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


# --------------------------------------------------
# Database Integrity
# --------------------------------------------------


def test_deleting_work_item_deletes_notifications(app):
    user = make_user()
    work_item = make_work_item()

    make_notification(user, work_item)

    assert Notification.query.count() == 1

    db.session.delete(work_item)
    db.session.commit()

    assert Notification.query.count() == 0
    assert WorkItem.query.count() == 0
    assert User.query.count() == 1
