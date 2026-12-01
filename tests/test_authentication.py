
import pytest

from app import db
from app.models import User


def make_user(
    username="testuser",
    password="test-password",
    role="employee",
    active=True
):
    user = User(
        username=username,
        role=role,
        is_active=active
    )

    user.set_password(password)

    db.session.add(user)
    db.session.commit()

    return user


# --------------------------------------------------
# Password Security
# --------------------------------------------------


def test_password_not_stored_as_plain_text():
    user = User(username="testuser")

    user.set_password("test-password")

    assert user.password_hash
    assert user.password_hash != "test-password"


def test_correct_password_accepted():
    user = User(username="testuser")

    user.set_password("test-password")

    assert user.check_password("test-password") is True


def test_incorrect_password_rejected():
    user = User(username="testuser")

    user.set_password("test-password")

    assert user.check_password("wrong-password") is False


def test_identical_passwords_have_different_hashes():
    user1 = User(username="user1")
    user2 = User(username="user2")

    user1.set_password("test-password")
    user2.set_password("test-password")

    assert user1.password_hash != user2.password_hash

    assert user1.check_password("test-password")
    assert user2.check_password("test-password")


@pytest.mark.parametrize(
    "role, expected",
    [
        ("admin", True),
        ("employee", False)
    ]
)
def test_admin_property(role, expected):
    user = User(
        username="testuser",
        role=role
    )

    assert user.is_admin == expected


# --------------------------------------------------
# Login
# --------------------------------------------------


def test_login_page_accessible(client):
    response = client.get("/login")

    assert response.status_code == 200


def test_successful_login(app, client):
    user = make_user()

    response = client.post(
        "/login",
        data={
            "username": "testuser",
            "password": "test-password"
        }
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/"

    with client.session_transaction() as session:
        assert session["_user_id"] == str(user.id)


def test_login_trims_username_whitespace(app, client):
    user = make_user()

    response = client.post(
        "/login",
        data={
            "username": "  testuser  ",
            "password": "test-password"
        }
    )

    assert response.status_code == 302

    with client.session_transaction() as session:
        assert session["_user_id"] == str(user.id)


@pytest.mark.parametrize(
    "username, password",
    [
        ("testuser", "wrong-password"),
        ("unknown-user", "test-password"),
        ("", "test-password"),
        ("testuser", ""),
        ("", "")
    ]
)
def test_invalid_login_rejected(
    app,
    client,
    username,
    password
):
    make_user()

    response = client.post(
        "/login",
        data={
            "username": username,
            "password": password
        }
    )

    assert response.status_code == 200

    with client.session_transaction() as session:
        assert "_user_id" not in session


def test_inactive_user_cannot_login(app, client):
    make_user(active=False)

    response = client.post(
        "/login",
        data={
            "username": "testuser",
            "password": "test-password"
        }
    )

    assert response.status_code == 200

    with client.session_transaction() as session:
        assert "_user_id" not in session


def test_authenticated_user_redirected_from_login(
    authenticated_client
):
    response = authenticated_client.get("/login")

    assert response.status_code == 302
    assert response.headers["Location"] == "/"


# --------------------------------------------------
# Logout and Session Protection
# --------------------------------------------------


def test_logout_clears_session(authenticated_client):
    response = authenticated_client.post("/logout")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    with authenticated_client.session_transaction() as session:
        assert "_user_id" not in session


def test_dashboard_blocked_after_logout(
    authenticated_client
):
    authenticated_client.post("/logout")

    response = authenticated_client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_deactivated_user_loses_access(
    app,
    authenticated_client
):
    user = User.query.filter_by(
        username="testuser"
    ).one()

    user.is_active = False

    db.session.commit()

    response = authenticated_client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    with authenticated_client.session_transaction() as session:
        assert "_user_id" not in session


def test_deleted_user_loses_access(
    app,
    authenticated_client
):
    user = User.query.filter_by(
        username="testuser"
    ).one()

    db.session.delete(user)
    db.session.commit()

    response = authenticated_client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_reactivated_user_must_login_again(
    app,
    authenticated_client
):
    user = User.query.filter_by(
        username="testuser"
    ).one()

    user.is_active = False
    db.session.commit()

    response = authenticated_client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    user.is_active = True
    db.session.commit()

    response = authenticated_client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    with authenticated_client.session_transaction() as session:
        assert "_user_id" not in session
