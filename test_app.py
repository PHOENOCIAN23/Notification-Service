"""Test Suite for Real-Time Notification Service"""

import pytest
import json
from app import app, db, Notification, UserPreference, NotificationTemplate


@pytest.fixture
def client():
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["TESTING"] = True
    app.config["API_KEY"] = "test-key"
    with app.app_context():
        db.create_all()
        with app.test_client() as client:
            yield client
        db.drop_all()


@pytest.fixture
def headers():
    return {"X-API-Key": "test-key", "Content-Type": "application/json"}


@pytest.fixture
def template(client, headers):
    resp = client.post("/api/v1/templates", headers=headers, json={
        "name": "transaction_alert",
        "type": "transaction",
        "title_template": "Transaction: {{type}}",
        "body_template": "You {{type}}d {{amount}} on your account ending {{account}}.",
        "default_channel": "in_app",
        "default_priority": "high",
    })
    return json.loads(resp.data)["data"]


def send(client, headers, **overrides):
    payload = {
        "user_id": "USER-001", "type": "transaction",
        "title": "New Transaction", "body": "You received 50,000 NGN",
    }
    payload.update(overrides)
    return client.post("/api/v1/notifications", headers=headers, json=payload)


class TestHealth:
    def test_health(self, client):
        assert client.get("/health").status_code == 200


class TestSendNotification:
    def test_send_basic(self, client, headers):
        resp = send(client, headers)
        assert resp.status_code == 201
        data = json.loads(resp.data)["data"]
        assert data["status"] == "sent"
        assert data["user_id"] == "USER-001"

    def test_missing_fields(self, client, headers):
        resp = client.post("/api/v1/notifications", headers=headers, json={"user_id": "U1"})
        assert resp.status_code == 400

    def test_invalid_type(self, client, headers):
        resp = send(client, headers, type="invalid_type")
        assert resp.status_code == 400

    def test_with_metadata(self, client, headers):
        resp = send(client, headers, metadata={"transaction_id": "TXN-123", "amount": 50000})
        data = json.loads(resp.data)["data"]
        assert data["metadata"]["transaction_id"] == "TXN-123"

    def test_bulk_send(self, client, headers):
        resp = client.post("/api/v1/notifications/bulk", headers=headers, json={
            "user_ids": ["U1", "U2", "U3"],
            "title": "System Update", "body": "Scheduled maintenance tonight",
            "type": "system",
        })
        assert resp.status_code == 201
        assert json.loads(resp.data)["data"]["sent_count"] == 3

    def test_respects_user_preference(self, client, headers):
        # Disable transaction notifications via in_app
        client.put("/api/v1/users/USER-001/preferences", headers=headers, json={
            "type": "transaction", "channel": "in_app", "enabled": False
        })
        resp = send(client, headers, channel="in_app")
        assert resp.status_code == 200
        assert json.loads(resp.data)["data"] is None  # suppressed


class TestTemplates:
    def test_create_template(self, client, headers):
        resp = client.post("/api/v1/templates", headers=headers, json={
            "name": "welcome", "type": "system",
            "title_template": "Welcome {{name}}!",
            "body_template": "Your account is ready.",
        })
        assert resp.status_code == 201

    def test_duplicate_template(self, client, headers, template):
        resp = client.post("/api/v1/templates", headers=headers, json={
            "name": "transaction_alert", "type": "system",
            "title_template": "X", "body_template": "Y",
        })
        assert resp.status_code == 409

    def test_list_templates(self, client, headers, template):
        resp = client.get("/api/v1/templates", headers=headers)
        assert len(json.loads(resp.data)["data"]) >= 1

    def test_send_from_template(self, client, headers, template):
        resp = client.post("/api/v1/notifications/from-template", headers=headers, json={
            "template_name": "transaction_alert",
            "user_id": "USER-002",
            "variables": {"type": "receive", "amount": "50,000 NGN", "account": "1234"},
        })
        assert resp.status_code == 201
        data = json.loads(resp.data)["data"]
        assert "receive" in data["title"]
        assert "50,000 NGN" in data["body"]

    def test_template_not_found(self, client, headers):
        resp = client.post("/api/v1/notifications/from-template", headers=headers, json={
            "template_name": "nonexistent", "user_id": "U1",
        })
        assert resp.status_code == 404


class TestUserNotifications:
    def test_get_user_notifications(self, client, headers):
        send(client, headers)
        send(client, headers, title="Second")
        resp = client.get("/api/v1/users/USER-001/notifications", headers=headers)
        data = json.loads(resp.data)
        assert data["meta"]["total"] == 2
        assert data["meta"]["unread_count"] == 2

    def test_filter_unread(self, client, headers):
        resp1 = send(client, headers)
        send(client, headers, title="Second")
        # Mark first as read
        notif_id = json.loads(resp1.data)["data"]["id"]
        client.post(f"/api/v1/notifications/{notif_id}/read", headers=headers)

        resp = client.get("/api/v1/users/USER-001/notifications?unread=true", headers=headers)
        assert json.loads(resp.data)["meta"]["total"] == 1

    def test_filter_by_type(self, client, headers):
        send(client, headers, type="transaction")
        send(client, headers, type="security", title="Login", body="New login detected")
        resp = client.get("/api/v1/users/USER-001/notifications?type=security", headers=headers)
        assert json.loads(resp.data)["meta"]["total"] == 1

    def test_mark_read(self, client, headers):
        resp = send(client, headers)
        notif_id = json.loads(resp.data)["data"]["id"]
        resp = client.post(f"/api/v1/notifications/{notif_id}/read", headers=headers)
        assert resp.status_code == 200
        assert json.loads(resp.data)["data"]["status"] == "read"

    def test_mark_all_read(self, client, headers):
        send(client, headers)
        send(client, headers, title="Two")
        send(client, headers, title="Three")
        resp = client.post("/api/v1/users/USER-001/notifications/read-all", headers=headers)
        assert "3" in json.loads(resp.data)["message"]


class TestPreferences:
    def test_set_preference(self, client, headers):
        resp = client.put("/api/v1/users/USER-001/preferences", headers=headers, json={
            "type": "promotion", "channel": "email", "enabled": False
        })
        assert resp.status_code == 200
        assert json.loads(resp.data)["data"]["enabled"] is False

    def test_get_preferences(self, client, headers):
        client.put("/api/v1/users/USER-001/preferences", headers=headers, json={
            "type": "promotion", "channel": "email", "enabled": False
        })
        resp = client.get("/api/v1/users/USER-001/preferences", headers=headers)
        prefs = json.loads(resp.data)["data"]
        assert len(prefs) == 1

    def test_update_existing_preference(self, client, headers):
        client.put("/api/v1/users/USER-001/preferences", headers=headers, json={
            "type": "transaction", "channel": "sms", "enabled": True
        })
        client.put("/api/v1/users/USER-001/preferences", headers=headers, json={
            "type": "transaction", "channel": "sms", "enabled": False
        })
        resp = client.get("/api/v1/users/USER-001/preferences", headers=headers)
        prefs = json.loads(resp.data)["data"]
        assert len(prefs) == 1
        assert prefs[0]["enabled"] is False


class TestStats:
    def test_stats(self, client, headers):
        send(client, headers)
        resp = client.get("/api/v1/stats", headers=headers)
        data = json.loads(resp.data)["data"]
        assert data["total"] == 1
        assert data["by_status"]["sent"] == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
