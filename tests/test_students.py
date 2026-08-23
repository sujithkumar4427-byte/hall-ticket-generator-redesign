from conftest import login_admin


def _setup_academics(client):
    client.post("/departments/new", data={"name": "Computer Science", "code": "CSE"})
    client.post("/semesters/new", data={"number": "5", "label": "Semester 5"})


def test_create_student(client, super_admin):
    login_admin(client, super_admin)
    _setup_academics(client)

    resp = client.post("/students/new", data={
        "roll_no": "CSE101", "name": "Neha Sharma",
        "department_id": "1", "semester_id": "1", "email": "neha@example.com",
    }, follow_redirects=True)
    assert resp.status_code == 200

    resp = client.get("/students")
    assert b"Neha Sharma" in resp.data
    assert b"CSE101" in resp.data


def test_duplicate_roll_number_rejected(client, super_admin):
    login_admin(client, super_admin)
    client.post("/students/new", data={"roll_no": "CSE101", "name": "First Student"})
    resp = client.post("/students/new", data={"roll_no": "CSE101", "name": "Second Student"},
                        follow_redirects=True)
    assert b"already exists" in resp.data


def test_edit_student(client, super_admin):
    login_admin(client, super_admin)
    client.post("/students/new", data={"roll_no": "CSE101", "name": "Original Name"})
    resp = client.post("/students/1/edit", data={"roll_no": "CSE101", "name": "Updated Name"},
                        follow_redirects=True)
    assert resp.status_code == 200
    resp = client.get("/students")
    assert b"Updated Name" in resp.data


def test_delete_student_requires_super_admin(client, staff_admin):
    login_admin(client, staff_admin)
    client.post("/students/new", data={"roll_no": "CSE101", "name": "Test Student"})
    resp = client.post("/students/1/delete", follow_redirects=True)
    # staff (non-super-admin) should be blocked
    assert b"Super Admin" in resp.data
    resp = client.get("/students")
    assert b"Test Student" in resp.data  # still exists
