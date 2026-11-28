from models.user import User


def login(client, email, password):
    return client.post(
        "/auth/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )


def test_home_page_loads(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"SmartLearn" in resp.data


def test_signup_validation_and_success(client, app):
    # Mismatched passwords
    resp = client.post(
        "/auth/signup",
        data={
            "name": "Alice",
            "email": "alice@example.com",
            "password": "password123",
            "confirm_password": "different123",
        },
        follow_redirects=True,
    )
    assert b"Passwords do not match" in resp.data

    # Short password
    resp = client.post(
        "/auth/signup",
        data={
            "name": "Alice",
            "email": "alice@example.com",
            "password": "short",
            "confirm_password": "short",
        },
        follow_redirects=True,
    )
    assert b"at least 8 characters" in resp.data

    # Valid signup
    resp = client.post(
        "/auth/signup",
        data={
            "name": "Alice Student",
            "email": "alice@example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Account created successfully" in resp.data

    with app.app_context():
        user = User.query.filter_by(email="alice@example.com").first()
        assert user is not None
        assert user.role == "student"


def test_login_logout_and_role_access(client, student_user, admin_user):
    # Unauthenticated access redirects to login
    resp = client.get("/student/dashboard")
    assert resp.status_code == 302
    assert "/auth/login" in resp.location

    # Invalid password
    resp = client.post(
        "/auth/login",
        data={"email": student_user.email, "password": "wrongpassword"},
        follow_redirects=True,
    )
    assert b"Invalid email or password" in resp.data

    # Valid student login
    resp = login(client, student_user.email, "password123")
    assert resp.status_code == 302
    assert "/student/dashboard" in resp.location

    # Student cannot access admin routes
    resp = client.get("/admin/dashboard", follow_redirects=True)
    assert b"Admin access is required" in resp.data

    # Logout
    resp = client.get("/auth/logout", follow_redirects=True)
    assert b"You have been logged out" in resp.data

    # Admin login redirects to admin dashboard
    resp = login(client, admin_user.email, "adminpass123")
    assert resp.status_code == 302
    assert "/admin/dashboard" in resp.location


def test_student_profile_update_and_password_change(client, student_user, app):
    login(client, student_user.email, "password123")

    resp = client.post(
        "/student/profile",
        data={"action": "update_profile", "name": "Updated Student"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Profile updated successfully" in resp.data

    resp = client.post(
        "/student/profile",
        data={
            "action": "change_password",
            "current_password": "password123",
            "new_password": "newpassword456",
            "confirm_password": "newpassword456",
        },
        follow_redirects=True,
    )
    assert b"Password updated successfully" in resp.data

    with app.app_context():
        user = User.query.filter_by(email=student_user.email).first()
        assert user.name == "Updated Student"
        assert user.check_password("newpassword456")
