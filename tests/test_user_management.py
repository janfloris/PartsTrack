
import pytest

from app import db
from app.models import User


def make_employee():
    user = User(
        username="employee2",
        role="employee",
        is_active=True
    )

    user.set_password("original-password")

    db.session.add(user)
    db.session.commit()

    return user


def get_admin():
    return User.query.filter_by(
        username="testuser"
    ).one()


# --------------------------------------------------
# Administrator Permissions
# --------------------------------------------------


def test_anonymous_user_cannot_manage_users(client):
    response = client.get("/users")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_employee_cannot_manage_users(
    authenticated_client
):
    response = authenticated_client.get("/users")

    assert response.status_code == 403


def test_admin_can_manage_users(admin_client):
    response = admin_client.get("/users")

    assert response.status_code == 200


def test_employee_cannot_create_users(
    app,
    authenticated_client
):
    response = authenticated_client.post(
        "/users/create",
        data={
            "username": "unauthorized-user",
            "password": "test-password",
            "role": "admin"
        }
    )

    assert response.status_code == 403
    assert User.query.count() == 1


@pytest.mark.parametrize(
    "action, data",
    [
        (
            "reset-password",
            {"new_password": "changed-password"}
        ),
        (
            "change-role",
            {"role": "admin"}
        ),
        (
            "toggle-active",
            {}
        )
    ]
)
def test_employee_cannot_modify_other_users(
    app,
    authenticated_client,
    action,
    data
):
    employee = make_employee()

    response = authenticated_client.post(
        f"/users/{employee.id}/{action}",
        data=data
    )

    assert response.status_code == 403

    db.session.refresh(employee)

    assert employee.role == "employee"
    assert employee.is_active is True
    assert employee.check_password("original-password")


# --------------------------------------------------
# User Creation
# --------------------------------------------------


@pytest.mark.parametrize(
    "role",
    ["employee", "admin"]
)
def test_admin_can_create_user(
    app,
    admin_client,
    role
):
    response = admin_client.post(
        "/users/create",
        data={
            "username": "newuser",
            "password": "new-password",
            "role": role
        }
    )

    assert response.status_code == 302

    user = User.query.filter_by(
        username="newuser"
    ).one()

    assert user.role == role
    assert user.is_active is True
    assert user.check_password("new-password")
    assert user.password_hash != "new-password"


@pytest.mark.parametrize(
    "username, password, role",
    [
        ("", "new-password", "employee"),
        ("newuser", "", "employee"),
        ("newuser", "abc", "employee"),
        ("x" * 81, "new-password", "employee"),
        ("newuser", "new-password", "invalid-role"),
        ("testuser", "new-password", "employee")
    ]
)
def test_invalid_user_creation_rejected(
    app,
    admin_client,
    username,
    password,
    role
):
    response = admin_client.post(
        "/users/create",
        data={
            "username": username,
            "password": password,
            "role": role
        }
    )

    assert response.status_code == 302
    assert User.query.count() == 1


# --------------------------------------------------
# Password Reset
# --------------------------------------------------


def test_admin_can_reset_password(app, admin_client):
    employee = make_employee()

    response = admin_client.post(
        f"/users/{employee.id}/reset-password",
        data={
            "new_password": "changed-password"
        }
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.check_password("changed-password")
    assert not employee.check_password("original-password")


def test_short_password_reset_rejected(app, admin_client):
    employee = make_employee()

    original_hash = employee.password_hash

    response = admin_client.post(
        f"/users/{employee.id}/reset-password",
        data={"new_password": "abc"}
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.password_hash == original_hash


# --------------------------------------------------
# Role Management
# --------------------------------------------------


def test_admin_can_promote_employee(app, admin_client):
    employee = make_employee()

    response = admin_client.post(
        f"/users/{employee.id}/change-role",
        data={"role": "admin"}
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.role == "admin"
    assert employee.is_admin is True


def test_admin_can_demote_other_admin(app, admin_client):
    employee = make_employee()

    employee.role = "admin"
    db.session.commit()

    response = admin_client.post(
        f"/users/{employee.id}/change-role",
        data={"role": "employee"}
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.role == "employee"
    assert employee.is_admin is False


def test_invalid_role_change_rejected(app, admin_client):
    employee = make_employee()

    response = admin_client.post(
        f"/users/{employee.id}/change-role",
        data={"role": "invalid-role"}
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.role == "employee"


def test_admin_cannot_remove_own_privileges(
    app,
    admin_client
):
    admin = get_admin()

    response = admin_client.post(
        f"/users/{admin.id}/change-role",
        data={"role": "employee"}
    )

    assert response.status_code == 302

    db.session.refresh(admin)

    assert admin.role == "admin"
    assert admin.is_admin is True


# --------------------------------------------------
# Account Activation
# --------------------------------------------------


def test_admin_can_deactivate_employee(app, admin_client):
    employee = make_employee()

    response = admin_client.post(
        f"/users/{employee.id}/toggle-active"
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.is_active is False


def test_admin_can_reactivate_employee(app, admin_client):
    employee = make_employee()

    employee.is_active = False
    db.session.commit()

    response = admin_client.post(
        f"/users/{employee.id}/toggle-active"
    )

    assert response.status_code == 302

    db.session.refresh(employee)

    assert employee.is_active is True


def test_admin_cannot_deactivate_own_account(
    app,
    admin_client
):
    admin = get_admin()

    response = admin_client.post(
        f"/users/{admin.id}/toggle-active"
    )

    assert response.status_code == 302

    db.session.refresh(admin)

    assert admin.is_active is True


# --------------------------------------------------
# Missing User Protection
# --------------------------------------------------


@pytest.mark.parametrize(
    "action, data",
    [
        (
            "reset-password",
            {"new_password": "new-password"}
        ),
        (
            "change-role",
            {"role": "admin"}
        ),
        (
            "toggle-active",
            {}
        )
    ]
)
def test_nonexistent_user_returns_404(
    admin_client,
    action,
    data
):
    response = admin_client.post(
        f"/users/999999/{action}",
        data=data
    )

    assert response.status_code == 404
