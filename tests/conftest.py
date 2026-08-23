import os
import sys
import tempfile

import pytest
import sqlalchemy as sa

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-secret-key")

from app import app as flask_app, db  # noqa: E402
from models import Admin, ROLE_SUPER_ADMIN, ROLE_STAFF  # noqa: E402


@pytest.fixture()
def app():
    db_fd, db_path = tempfile.mkstemp()
    os.close(db_fd)
    flask_app.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_path}",
        WTF_CSRF_ENABLED=False,  # simplifies test client POSTs; CSRF itself is covered by manual testing
        SERVER_NAME="localhost",
    )

    # Flask-SQLAlchemy 3.x binds its engine to the URI that was in app.config
    # at db.init_app() time (called once, at import time, in app.py) and does
    # NOT re-read app.config afterwards. Simply updating
    # SQLALCHEMY_DATABASE_URI above (and disposing the old engine) is NOT
    # enough -- the extension keeps using the original engine, which points
    # at the real hall_tickets.db. That means every test run would silently
    # read/write/DROP TABLES in the real database instead of this temporary
    # one. Calling db.init_app() again would fix this, but Flask forbids
    # re-registering teardown handlers on an app that has already served a
    # request (which happens as soon as more than one test runs). Instead,
    # rebuild just this app's cached engine directly so it picks up the
    # current (temp-file) URI.
    engines = db._app_engines.setdefault(flask_app, {})
    for engine in engines.values():
        engine.dispose()
    engines.clear()
    engines[None] = sa.engine_from_config(
        {"url": flask_app.config["SQLALCHEMY_DATABASE_URI"]}, prefix=""
    )

    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()
        db.engine.dispose()

    try:
        if os.path.exists(db_path):
            os.unlink(db_path)
    except OSError:
        pass


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def super_admin(app):
    with app.app_context():
        admin = Admin.query.filter_by(username="admin").first()
        if not admin:
            admin = Admin(username="admin", role=ROLE_SUPER_ADMIN)
            admin.set_password("admin123")
            db.session.add(admin)
            db.session.commit()
    return {"username": "admin", "password": "admin123"}


@pytest.fixture()
def staff_admin(app):
    with app.app_context():
        admin = Admin.query.filter_by(username="staffuser").first()
        if not admin:
            admin = Admin(username="staffuser", role=ROLE_STAFF)
            admin.set_password("staffpass123")
            db.session.add(admin)
            db.session.commit()
    return {"username": "staffuser", "password": "staffpass123"}


def login_admin(client, creds):
    return client.post("/login", data=creds, follow_redirects=True)
