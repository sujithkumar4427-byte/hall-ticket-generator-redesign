from conftest import login_admin


def test_admin_login_success(client, super_admin):
    resp = login_admin(client, super_admin)
    assert resp.status_code == 200
    assert b"Dashboard" in resp.data


def test_admin_login_wrong_password(client, super_admin):
    resp = client.post("/login", data={"username": "admin", "password": "wrong"}, follow_redirects=True)
    assert b"Invalid username or password" in resp.data


def test_admin_logout(client, super_admin):
    login_admin(client, super_admin)
    resp = client.get("/logout", follow_redirects=True)
    assert b"Log In" in resp.data or b"Login" in resp.data


def test_unauthenticated_redirects_to_login(client):
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_student_self_setup_and_login(client, app, super_admin):
    from app import db
    from models import Student

    login_admin(client, super_admin)
    with app.app_context():
        student = Student(roll_no="CSE101", name="Neha Sharma", email="neha@example.com")
        db.session.add(student)
        db.session.commit()
    client.get("/logout")

    # Wrong email should fail
    resp = client.post("/student/setup", data={
        "roll_no": "CSE101", "email": "wrong@example.com",
        "password": "student123", "confirm_password": "student123",
    }, follow_redirects=True)
    assert b"account" in resp.data.lower()

    # Correct email should succeed and allow login
    resp = client.post("/student/setup", data={
        "roll_no": "CSE101", "email": "neha@example.com",
        "password": "student123", "confirm_password": "student123",
    }, follow_redirects=True)
    assert resp.status_code == 200

    resp = client.post("/student/login", data={"roll_no": "CSE101", "password": "student123"},
                        follow_redirects=True)
    assert b"Neha Sharma" in resp.data or b"Welcome" in resp.data


def test_faculty_login(client, app, super_admin):
    from app import db
    from models import Faculty

    with app.app_context():
        faculty = Faculty(username="profsmith", name="Prof. Smith")
        faculty.set_password("faculty123")
        db.session.add(faculty)
        db.session.commit()

    resp = client.post("/faculty/login", data={"username": "profsmith", "password": "faculty123"},
                        follow_redirects=True)
    assert resp.status_code == 200
    assert b"Smith" in resp.data or b"Rooms" in resp.data
