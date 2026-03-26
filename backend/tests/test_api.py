from unittest.mock import patch, AsyncMock

from fastapi.testclient import TestClient

from backend.app.main import create_app


class FakeGmailClient:
    def fetch_unread(self, max_results: int = 5):
        return [
            {
                "id": "msg-1",
                "from_email": "sender@example.com",
                "subject": "Status request",
                "body_clean": "Can you share the latest project status?",
            }
        ]

    def send_email(self, to: str, subject: str, body: str) -> str:
        return "sent-message-123"


class FakeGroqClient:
    def analyze_inbound(self, from_email: str, subject: str, body_clean: str, research_context: str = ""):
        return {
            "category": "Action Required",
            "summary": "Requester wants a status update.",
            "draft_reply": "Thanks for the note. I will send the latest project status shortly.",
        }

    def generate_outbound(self, prompt: str):
        return {
            "to_email": "alex@example.com",
            "subject": "Running Late",
            "body": "Hi Alex, I will be 15 minutes late. Please start without me.",
        }


def build_test_client() -> TestClient:
    app = create_app(with_clients=False)
    app.state.gmail = FakeGmailClient()
    app.state.groq = FakeGroqClient()
    return TestClient(app)


def test_health_route() -> None:
    with build_test_client() as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@patch("backend.app.main.research_sender_domain", new_callable=AsyncMock)
def test_inbound_route(mock_research) -> None:
    mock_research.return_value = ""  # Mock research returns empty string
    with build_test_client() as client:
        response = client.get("/api/inbound")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["category"] == "Action Required"
    mock_research.assert_called_once()


def test_outbound_route() -> None:
    with build_test_client() as client:
        response = client.post("/api/outbound", json={"prompt": "Tell Alex I will be late"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["subject"] == "Running Late"
    assert payload["to_email"] == "alex@example.com"


def test_send_route() -> None:
    with build_test_client() as client:
        response = client.post(
            "/api/send",
            json={"to": "alex@example.com", "subject": "Running Late", "body": "Hello there"},
        )
    assert response.status_code == 200
    assert response.json()["message_id"] == "sent-message-123"


def test_send_rejects_invalid_email() -> None:
    with build_test_client() as client:
        response = client.post(
            "/api/send",
            json={"to": "invalid-email", "subject": "Running Late", "body": "Hello there"},
        )
    assert response.status_code == 422


def test_send_rejects_too_long_subject() -> None:
    with build_test_client() as client:
        response = client.post(
            "/api/send",
            json={"to": "alex@example.com", "subject": "A" * 501, "body": "Hello there"},
        )
    assert response.status_code == 422


def test_send_rejects_too_long_body() -> None:
    with build_test_client() as client:
        response = client.post(
            "/api/send",
            json={"to": "alex@example.com", "subject": "Running Late", "body": "B" * 10001},
        )
    assert response.status_code == 422
