
import pytest

from app import create_app, db


@pytest.fixture()
def app():
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "partstrack-testing-key",
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SQLALCHEMY_BINDS": {},
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "WTF_CSRF_ENABLED": False
    })

    with application.app_context():
        assert db.engine.url.get_backend_name() == "sqlite"
        assert db.engine.url.database == ":memory:"

        yield application

        db.session.remove()
        db.engine.dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def authenticated_client(app, client):
    from app.models import User

    user = User(
        username="testuser",
        role="employee",
        is_active=True
    )

    user.set_password("test-password")

    db.session.add(user)
    db.session.commit()

    with client.session_transaction() as session:
        session["_user_id"] = str(user.id)
        session["_fresh"] = True

    return client


@pytest.fixture()
def admin_client(app, authenticated_client):
    from app.models import User

    user = User.query.filter_by(
        username="testuser"
    ).one()

    user.role = "admin"

    db.session.commit()

    return authenticated_client
