"""
Real-Time Notification Service
================================
An event-driven notification service pushing alerts for transactions,
low balances, security events, and system updates. Supports multiple
channels (in-app, email, SMS) with preference management and delivery tracking.
"""

from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from functools import wraps
from datetime import datetime, timezone, timedelta
from enum import Enum
import uuid
import hmac
import json
import os

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///notifications.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["API_KEY"] = os.getenv("API_KEY", "dev-api-key-change-in-production")

db = SQLAlchemy(app)


# =============================================================================
# Models
# =============================================================================

class NotificationType(str, Enum):
    TRANSACTION = "transaction"
    LOW_BALANCE = "low_balance"
    SECURITY = "security"
    SYSTEM = "system"
    PROMOTION = "promotion"


class Channel(str, Enum):
    IN_APP = "in_app"
    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


class DeliveryStatus(str, Enum):
    PENDING = "pending"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"


class Priority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(50), nullable=False, index=True)
    type = db.Column(db.String(20), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    channel = db.Column(db.String(10), nullable=False, default=Channel.IN_APP)
    priority = db.Column(db.String(10), default=Priority.NORMAL)
    status = db.Column(db.String(15), default=DeliveryStatus.PENDING, index=True)
    extra_data_json = db.Column(db.Text, default="{}")
    read_at = db.Column(db.DateTime, nullable=True)
    sent_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    @property
    def extra_data(self):
        try:
            return json.loads(self.extra_data_json or "{}")
        except (json.JSONDecodeError, TypeError):
            return {}

    def to_dict(self):
        return {
            "id": self.id, "user_id": self.user_id, "type": self.type,
            "title": self.title, "body": self.body, "channel": self.channel,
            "priority": self.priority, "status": self.status,
            "metadata": self.extra_data,
            "read_at": self.read_at.isoformat() if self.read_at else None,
            "sent_at": self.sent_at.isoformat() if self.sent_at else None,
            "created_at": self.created_at.isoformat(),
        }


class UserPreference(db.Model):
    __tablename__ = "user_preferences"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(50), nullable=False, index=True)
    notification_type = db.Column(db.String(20), nullable=False)
    channel = db.Column(db.String(10), nullable=False)
    enabled = db.Column(db.Boolean, default=True)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint("user_id", "notification_type", "channel", name="uq_user_pref"),
    )

    def to_dict(self):
        return {
            "notification_type": self.notification_type,
            "channel": self.channel,
            "enabled": self.enabled,
        }


class NotificationTemplate(db.Model):
    __tablename__ = "notification_templates"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(100), unique=True, nullable=False)
    type = db.Column(db.String(20), nullable=False)
    title_template = db.Column(db.String(200), nullable=False)
    body_template = db.Column(db.Text, nullable=False)
    default_channel = db.Column(db.String(10), default=Channel.IN_APP)
    default_priority = db.Column(db.String(10), default=Priority.NORMAL)

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "type": self.type,
            "title_template": self.title_template, "body_template": self.body_template,
            "default_channel": self.default_channel, "default_priority": self.default_priority,
        }

    def render(self, variables=None):
        vars_ = variables or {}
        title = self.title_template
        body = self.body_template
        for key, val in vars_.items():
            title = title.replace(f"{{{{{key}}}}}", str(val))
            body = body.replace(f"{{{{{key}}}}}", str(val))
        return title, body


# =============================================================================
# Helpers
# =============================================================================

def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get("X-API-Key")
        if not api_key or not hmac.compare_digest(api_key, app.config["API_KEY"]):
            return jsonify({"error": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated


# =============================================================================
# Routes — Health
# =============================================================================

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy", "service": "notification-service", "version": "1.0.0"})


# =============================================================================
# Routes — Send Notifications
# =============================================================================

@app.route("/api/v1/notifications", methods=["POST"])
@require_api_key
def send_notification():
    """Send a notification to a user."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    user_id = data.get("user_id", "").strip()
    title = data.get("title", "").strip()
    body = data.get("body", "").strip()
    notif_type = data.get("type", NotificationType.SYSTEM)

    if not user_id or not title or not body:
        return jsonify({"error": "user_id, title, and body are required"}), 400

    valid_types = [t.value for t in NotificationType]
    if notif_type not in valid_types:
        return jsonify({"error": f"type must be one of: {', '.join(valid_types)}"}), 400

    channel = data.get("channel", Channel.IN_APP)
    priority = data.get("priority", Priority.NORMAL)

    # Check user preferences
    pref = UserPreference.query.filter_by(
        user_id=user_id, notification_type=notif_type, channel=channel
    ).first()
    if pref and not pref.enabled:
        return jsonify({
            "message": "Notification suppressed by user preferences",
            "data": None,
        }), 200

    notif = Notification(
        user_id=user_id, type=notif_type, title=title, body=body,
        channel=channel, priority=priority,
        extra_data_json=json.dumps(data.get("metadata", {})),
        status=DeliveryStatus.SENT,
        sent_at=datetime.now(timezone.utc),
    )
    db.session.add(notif)
    db.session.commit()

    return jsonify({"message": "Notification sent", "data": notif.to_dict()}), 201


@app.route("/api/v1/notifications/bulk", methods=["POST"])
@require_api_key
def send_bulk():
    """Send notifications to multiple users."""
    data = request.get_json()
    if not data or not data.get("user_ids") or not data.get("title"):
        return jsonify({"error": "user_ids array, title, and body required"}), 400

    user_ids = data["user_ids"]
    if not isinstance(user_ids, list) or len(user_ids) == 0:
        return jsonify({"error": "user_ids must be a non-empty array"}), 400

    sent = []
    for uid in user_ids:
        notif = Notification(
            user_id=uid, type=data.get("type", "system"),
            title=data["title"], body=data.get("body", ""),
            channel=data.get("channel", Channel.IN_APP),
            priority=data.get("priority", Priority.NORMAL),
            status=DeliveryStatus.SENT,
            sent_at=datetime.now(timezone.utc),
        )
        db.session.add(notif)
        sent.append(uid)

    db.session.commit()
    return jsonify({"message": f"Sent to {len(sent)} users", "data": {"sent_count": len(sent)}}), 201


@app.route("/api/v1/notifications/from-template", methods=["POST"])
@require_api_key
def send_from_template():
    """Send a notification using a pre-defined template."""
    data = request.get_json() or {}
    template_name = data.get("template_name", "").strip()
    user_id = data.get("user_id", "").strip()

    if not template_name or not user_id:
        return jsonify({"error": "template_name and user_id required"}), 400

    template = NotificationTemplate.query.filter_by(name=template_name).first()
    if not template:
        return jsonify({"error": f"Template '{template_name}' not found"}), 404

    variables = data.get("variables", {})
    title, body = template.render(variables)

    notif = Notification(
        user_id=user_id, type=template.type, title=title, body=body,
        channel=data.get("channel", template.default_channel),
        priority=data.get("priority", template.default_priority),
        status=DeliveryStatus.SENT,
        sent_at=datetime.now(timezone.utc),
    )
    db.session.add(notif)
    db.session.commit()

    return jsonify({"message": "Notification sent from template", "data": notif.to_dict()}), 201


# =============================================================================
# Routes — User Notifications
# =============================================================================

@app.route("/api/v1/users/<user_id>/notifications", methods=["GET"])
@require_api_key
def get_user_notifications(user_id):
    """Get notifications for a user with filters."""
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 20, type=int), 100)
    unread_only = request.args.get("unread", "").lower() == "true"
    notif_type = request.args.get("type")

    query = Notification.query.filter_by(user_id=user_id)
    if unread_only:
        query = query.filter(Notification.read_at.is_(None))
    if notif_type:
        query = query.filter(Notification.type == notif_type)

    pagination = query.order_by(Notification.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    unread_count = Notification.query.filter_by(user_id=user_id).filter(
        Notification.read_at.is_(None)
    ).count()

    return jsonify({
        "data": [n.to_dict() for n in pagination.items],
        "meta": {"page": pagination.page, "per_page": pagination.per_page,
                 "total": pagination.total, "unread_count": unread_count}
    })


@app.route("/api/v1/notifications/<notif_id>/read", methods=["POST"])
@require_api_key
def mark_read(notif_id):
    """Mark a notification as read."""
    notif = db.session.get(Notification, notif_id)
    if not notif:
        return jsonify({"error": "Not found"}), 404
    if notif.read_at:
        return jsonify({"message": "Already read", "data": notif.to_dict()})

    notif.read_at = datetime.now(timezone.utc)
    notif.status = DeliveryStatus.READ
    db.session.commit()
    return jsonify({"message": "Marked as read", "data": notif.to_dict()})


@app.route("/api/v1/users/<user_id>/notifications/read-all", methods=["POST"])
@require_api_key
def mark_all_read(user_id):
    """Mark all notifications as read for a user."""
    now = datetime.now(timezone.utc)
    updated = Notification.query.filter_by(user_id=user_id).filter(
        Notification.read_at.is_(None)
    ).update({"read_at": now, "status": DeliveryStatus.READ})
    db.session.commit()
    return jsonify({"message": f"Marked {updated} notifications as read"})


# =============================================================================
# Routes — Preferences
# =============================================================================

@app.route("/api/v1/users/<user_id>/preferences", methods=["GET"])
@require_api_key
def get_preferences(user_id):
    prefs = UserPreference.query.filter_by(user_id=user_id).all()
    return jsonify({"data": [p.to_dict() for p in prefs]})


@app.route("/api/v1/users/<user_id>/preferences", methods=["PUT"])
@require_api_key
def update_preferences(user_id):
    """Update notification preferences. Body: {"type": "...", "channel": "...", "enabled": bool}"""
    data = request.get_json() or {}
    notif_type = data.get("type", "").strip()
    channel = data.get("channel", "").strip()
    enabled = data.get("enabled", True)

    if not notif_type or not channel:
        return jsonify({"error": "type and channel required"}), 400

    pref = UserPreference.query.filter_by(
        user_id=user_id, notification_type=notif_type, channel=channel
    ).first()

    if pref:
        pref.enabled = enabled
    else:
        pref = UserPreference(
            user_id=user_id, notification_type=notif_type,
            channel=channel, enabled=enabled
        )
        db.session.add(pref)

    db.session.commit()
    return jsonify({"message": "Preference updated", "data": pref.to_dict()})


# =============================================================================
# Routes — Templates
# =============================================================================

@app.route("/api/v1/templates", methods=["POST"])
@require_api_key
def create_template():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    if not name or not data.get("title_template") or not data.get("body_template"):
        return jsonify({"error": "name, title_template, and body_template required"}), 400

    if NotificationTemplate.query.filter_by(name=name).first():
        return jsonify({"error": "Template name already exists"}), 409

    tmpl = NotificationTemplate(
        name=name, type=data.get("type", "system"),
        title_template=data["title_template"],
        body_template=data["body_template"],
        default_channel=data.get("default_channel", Channel.IN_APP),
        default_priority=data.get("default_priority", Priority.NORMAL),
    )
    db.session.add(tmpl)
    db.session.commit()
    return jsonify({"data": tmpl.to_dict()}), 201


@app.route("/api/v1/templates", methods=["GET"])
@require_api_key
def list_templates():
    templates = NotificationTemplate.query.all()
    return jsonify({"data": [t.to_dict() for t in templates]})


# =============================================================================
# Routes — Stats
# =============================================================================

@app.route("/api/v1/stats", methods=["GET"])
@require_api_key
def stats():
    total = Notification.query.count()
    by_status = {}
    for s in DeliveryStatus:
        by_status[s.value] = Notification.query.filter_by(status=s).count()
    by_type = {}
    for t in NotificationType:
        by_type[t.value] = Notification.query.filter_by(type=t).count()

    return jsonify({"data": {
        "total": total, "by_status": by_status, "by_type": by_type,
    }})


def init_db():
    with app.app_context():
        db.create_all()


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5009)
