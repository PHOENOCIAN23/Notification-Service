# Real-Time Notification Service

An event-driven notification service for banking applications. Supports multiple channels (in-app, email, SMS, push), user preference management, templated messages, bulk sending, and delivery tracking.

## Features

- **Multi-Channel** — In-app, email, SMS, and push notification support
- **User Preferences** — Per-type, per-channel opt-in/out with automatic suppression
- **Notification Templates** — Pre-defined templates with variable substitution
- **Bulk Sending** — Send to multiple users in one call
- **Read Tracking** — Mark individual or all notifications as read
- **Priority Levels** — Low, normal, high, critical
- **Delivery Status** — Pending → Sent → Delivered → Read lifecycle
- **Filtering** — By type, read status, and channel
- **Statistics** — Breakdown by status and notification type

## Quick Start

```bash
git clone https://github.com/yourusername/notification-service.git
cd notification-service
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python app.py        # Runs on :5009
pytest test_app.py -v
```

## API Reference

### Sending
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/notifications` | Send notification |
| `POST` | `/api/v1/notifications/bulk` | Send to multiple users |
| `POST` | `/api/v1/notifications/from-template` | Send using template |

### User Notifications
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/users/:id/notifications` | Get user's notifications |
| `POST` | `/api/v1/notifications/:id/read` | Mark as read |
| `POST` | `/api/v1/users/:id/notifications/read-all` | Mark all read |

### Preferences & Templates
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/users/:id/preferences` | Get preferences |
| `PUT` | `/api/v1/users/:id/preferences` | Update preference |
| `POST` | `/api/v1/templates` | Create template |
| `GET` | `/api/v1/templates` | List templates |

## Design Decisions

- **Preference-based suppression**: Notifications are checked against user preferences before sending. If a user opts out of transaction alerts via SMS, those are silently suppressed — no error, just a 200 with null data.
- **Template variables**: Templates use `{{variable}}` syntax, keeping rendering logic server-side so clients don't need to assemble messages.
- **Unread count in every response**: The notification list endpoint always returns `unread_count` in metadata, powering badge counters without extra API calls.

## License

MIT
