from axiom_hive.domain.models import Operator
from axiom_hive.extensions import db


def test_home_explains_advisory_role(client):
    db.create_all()
    operator = Operator(name="Local administrator", roles=["admin"])
    db.session.add(operator)
    db.session.commit()
    with client.session_transaction() as session:
        session["operator_id"] = operator.id

    response = client.get("/")

    assert response.status_code == 200
    assert b"does not grant independent authority" in response.data


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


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
        data={"_csrf_token": csrf_token, "name": "Local administrator"},
    )

    assert created.status_code == 302
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert b"Workspace dashboard" in dashboard.data


def test_state_change_without_csrf_is_rejected(client):
    db.create_all()
    response = client.post("/operators/select", data={"operator_id": "missing"})

    assert response.status_code == 400
