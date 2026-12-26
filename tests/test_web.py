from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from paperpilot import reader
from paperpilot.web import MAX_BODY, MAX_BYTES, create_app, network_of

PNG = b"\x89PNG\r\n\x1a\nphoto"


@pytest.fixture
def app(sarvam, tmp_path, monkeypatch):
    monkeypatch.setattr(reader.time, "sleep", lambda seconds: None)
    sarvam.steps = ["reminder", "reply_draft", "payment"]
    return create_app(lambda: sarvam, str(tmp_path / "web.db"), secure_cookie=False,
                      per_user=2, per_network=3)


@pytest.fixture
def me(app):
    return TestClient(app)


def upload(client, data=PNG, **form):
    return client.post("/api/papers", files={"file": ("bill.png", data)}, data=form)


def task(client, action):
    return next(t for t in client.get("/api/tasks").json() if t["action"] == action)


def test_paper_to_tasks(me):
    assert upload(me, language="ta-IN").status_code == 200
    states = {t["action"]: t["state"] for t in me.get("/api/tasks").json()}
    assert states == {"reminder": "done", "reply_draft": "done", "payment": "needs_tap"}


def test_tap_undo_and_log(me):
    upload(me)
    pay, reminder = task(me, "payment")["id"], task(me, "reminder")["id"]
    assert me.post(f"/api/tasks/{pay}/confirm").status_code == 409
    assert me.post(f"/api/tasks/{pay}/approve").json()["state"] == "approved"
    assert me.post(f"/api/tasks/{reminder}/undo").json()["state"] == "undone"
    assert [e["event"] for e in me.get(f"/api/tasks/{pay}/log").json()] == ["needs_tap", "approved"]


def test_reply_can_be_translated_but_payment_cannot(me):
    upload(me)
    reply, pay = task(me, "reply_draft")["id"], task(me, "payment")["id"]
    ok = me.post(f"/api/tasks/{reply}/translate", json={"language": "ta-IN"})
    assert ok.json() == {"text": "<Dear City Power, [yes or no]>"}
    assert me.post(f"/api/tasks/{pay}/translate", json={"language": "ta-IN"}).status_code == 409


def test_visitors_are_separate(app, me):
    upload(me)
    other, pay = TestClient(app), task(me, "payment")["id"]
    assert other.get("/api/tasks").json() == []
    assert other.post(f"/api/tasks/{pay}/approve").status_code == 409


@pytest.mark.parametrize("data, form, status", [
    (b"%PDF-1.4", {}, 415), (PNG + b"0" * MAX_BYTES, {}, 413), (PNG, {"language": "xx"}, 422)])
def test_bad_uploads_are_refused_before_any_paid_call(me, sarvam, data, form, status):
    assert upload(me, data, **form).status_code == status
    assert sarvam.requests == [] and len(sarvam.statuses) == 2


def test_daily_limit(me, sarvam):
    codes = []
    for _ in range(3):
        sarvam.statuses = ["completed"]
        codes.append(upload(me).status_code)
    assert codes == [200, 200, 429]


def test_a_new_cookie_does_not_reset_the_limit(app, sarvam):
    codes = []
    for _ in range(4):
        sarvam.statuses = ["completed"]
        codes.append(upload(TestClient(app)).status_code)
    assert codes == [200, 200, 200, 429]


def test_refused_answers_do_not_use_up_the_limit(me):
    for _ in range(40):
        assert me.post("/api/tasks/999/confirm").status_code == 409
        assert me.post("/api/tasks/999/answer", json={"value": "x"}).status_code == 409
    upload(me)
    assert task(me, "reply_draft")["state"] == "done"


def test_large_or_unmeasured_bodies_are_refused_unread(me):
    assert me.post("/api/papers", content=b"0" * (MAX_BODY + 1)).status_code == 413
    assert me.post("/api/papers", content=(b"x" for _ in range(3))).status_code == 411


def test_ipv6_visitors_are_counted_by_network():
    def seen(host):
        return network_of(SimpleNamespace(client=SimpleNamespace(host=host)))
    assert seen("2001:db8::1") == seen("2001:db8::ffff") != seen("2001:db8:0:1::1")
    assert seen("192.0.2.1") != seen("192.0.2.2")
    assert seen("::ffff:192.0.2.1") == seen("192.0.2.1") != seen("::ffff:192.0.2.2")


def test_a_restart_does_not_reset_the_limit(sarvam, tmp_path, monkeypatch):
    monkeypatch.setattr(reader.time, "sleep", lambda seconds: None)
    codes = []
    for _ in range(3):
        app = create_app(lambda: sarvam, str(tmp_path / "web.db"), secure_cookie=False, per_network=2)
        sarvam.statuses = ["completed"]
        codes.append(upload(TestClient(app)).status_code)
    assert codes == [200, 200, 429]


def test_failed_read_adds_nothing(me, sarvam):
    sarvam.statuses = ["failed"]
    assert upload(me).status_code == 502
    assert me.get("/api/tasks").json() == []


def test_page_has_a_strict_policy(me):
    page = me.get("/")
    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["content-security-policy"]
