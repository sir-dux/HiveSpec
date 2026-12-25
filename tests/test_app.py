from axiom_hive.domain.models import Operator
from axiom_hive.extensions import db


def test_home_explains_advisory_role(client):
    db.create_all()
    operator = Operator(name="Local administrator", roles=["admin"])
    db.session.add(operator)
    db.session.commit()
    with client.session_transaction() as session:
        session["operator_id"] = operator.id
        session["_authenticated_operator_id"] = operator.id
        session["_session_version"] = operator.session_version

    response = client.get("/")

    assert response.status_code == 200
    assert b"does not grant independent authority" in response.data


def test_health_endpoint(client):
    from axiom_hive.migrations import upgrade

    upgrade()
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_setup_and_operator_selection_create_local_profile(client):
    db.create_all()

    first = client.get("/")
    assert first.status_code == 302
    assert first.headers["Location"].endswith("/setup")
    setup = client.get("/setup")
    assert setup.status_code == 200
    with client.session_transaction() as session:
        csrf_token = session["_csrf_token"]
    created = client.post(
        "/setup",
        data={
            "_csrf_token": csrf_token,
            "name": "Local administrator",
            "password": "customer-ready-password",
        },
    )

    assert created.status_code == 302
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert b"Workspace dashboard" in dashboard.data


def test_state_change_without_csrf_is_rejected(client):
    db.create_all()
    response = client.post("/operators/select", data={"operator_id": "missing"})

    assert response.status_code == 400


def test_operator_password_is_required_for_sign_in(client):
    db.create_all()
    password = "customer-ready-password"
    operator = Operator(
        name="Customer",
        roles=["contributor"],
    )
    from werkzeug.security import generate_password_hash

    operator.password_hash = generate_password_hash(password)
    db.session.add(operator)
    db.session.commit()
    client.get("/")
    with client.session_transaction() as session:
        csrf_token = session["_csrf_token"]

    rejected = client.post(
        "/login",
        data={
            "_csrf_token": csrf_token,
            "operator_id": operator.id,
            "password": "wrong-password",
        },
    )
    assert rejected.status_code == 302
    accepted = client.post(
        "/login",
        data={
            "_csrf_token": csrf_token,
            "operator_id": operator.id,
            "password": password,
        },
    )
    assert accepted.status_code == 302
    with client.session_transaction() as session:
        assert session["_authenticated_operator_id"] == operator.id
        assert session["_session_version"] == operator.session_version


def test_admin_can_open_operator_administration(client):
    db.create_all()
    admin = Operator(
        name="Administrator",
        roles=["admin"],
        password_hash="unused-in-direct-session-test",
    )
    db.session.add(admin)
    db.session.commit()
    with client.session_transaction() as session:
        session["operator_id"] = admin.id
        session["_authenticated_operator_id"] = admin.id
        session["_session_version"] = admin.session_version
        session["authenticated_at"] = "2099-01-01T00:00:00+00:00"

    response = client.get("/admin/operators")

    assert response.status_code == 200
    assert b"Operator administration" in response.data


def test_password_change_revokes_existing_session(client):
    db.create_all()
    password = "original-password"
    from werkzeug.security import generate_password_hash

    operator = Operator(
        name="Session owner",
        roles=["contributor"],
        password_hash=generate_password_hash(password),
    )
    db.session.add(operator)
    db.session.commit()
    with client.session_transaction() as session:
        session["operator_id"] = operator.id
        session["_authenticated_operator_id"] = operator.id
        session["_session_version"] = operator.session_version
    from axiom_hive.services.operators import OperatorService

    OperatorService().change_password(
        operator.id,
        operator.id,
        current_password=password,
        new_password="replacement-password",
    )

    response = client.get("/projects")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")
