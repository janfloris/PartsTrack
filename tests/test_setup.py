
from app import db
from app.models import WorkItem


def test_testing_mode(app):
    assert app.config["TESTING"] is True


def test_database_is_isolated(app):
    assert db.engine.url.get_backend_name() == "sqlite"
    assert db.engine.url.database == ":memory:"


def test_database_starts_empty(app):
    assert WorkItem.query.count() == 0


def test_database_can_create_work_item(app):
    work_item = WorkItem(
        number="TEST-1001",
        type="Work Order",
        customer="TEST CUSTOMER"
    )

    db.session.add(work_item)
    db.session.commit()

    saved_item = WorkItem.query.filter_by(
        number="TEST-1001"
    ).first()

    assert saved_item is not None
    assert saved_item.customer == "TEST CUSTOMER"
    assert saved_item.is_archived is False
    assert saved_item.requires_order_verification is False


def test_database_resets_between_tests(app):
    assert WorkItem.query.count() == 0


def test_unauthenticated_dashboard_redirects(client):
    response = client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
