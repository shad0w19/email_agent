from __future__ import annotations

import base64
import re
from email.mime.text import MIMEText
from email.utils import parseaddr
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google_auth_oauthlib.flow import InstalledAppFlow
from tenacity import retry, stop_after_attempt, wait_exponential

from .config import Settings


HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
ON_WROTE_PATTERN = re.compile(r"^On .+wrote:$", re.IGNORECASE)
FORWARD_PATTERN = re.compile(r"^-{2,}\s*Forwarded message\s*-{2,}$", re.IGNORECASE)


class GmailClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.service = self._build_service()

    def _build_service(self):
        creds = self._load_credentials(
            token_path=self.settings.resolved_gmail_token_path,
            credentials_path=self.settings.resolved_gmail_credentials_path,
            scopes=self.settings.parsed_gmail_scopes,
        )
        return build("gmail", "v1", credentials=creds)

    def _load_credentials(
        self, token_path: Path, credentials_path: Path, scopes: list[str]
    ) -> Credentials:
        creds = None
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), scopes)

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())

        if not creds or not creds.valid:
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), scopes)
            creds = flow.run_local_server(port=0)
            token_path.write_text(creds.to_json(), encoding="utf-8")

        return creds

    @retry(wait=wait_exponential(multiplier=1, min=1, max=8), stop=stop_after_attempt(3), reraise=True)
    def list_unread_message_ids(self, max_results: int = 5) -> list[str]:
        try:
            response = (
                self.service.users()
                .messages()
                .list(userId="me", q="is:unread", maxResults=max_results)
                .execute()
            )
            messages = response.get("messages", [])
            return [message["id"] for message in messages]
        except HttpError as exc:
            raise RuntimeError(f"Failed to list unread emails: {exc}") from exc

    @retry(wait=wait_exponential(multiplier=1, min=1, max=8), stop=stop_after_attempt(3), reraise=True)
    def get_message(self, message_id: str) -> dict[str, str]:
        try:
            raw_message = (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )
        except HttpError as exc:
            raise RuntimeError(f"Failed to fetch message {message_id}: {exc}") from exc

        payload = raw_message.get("payload", {})
        headers = self._headers_to_map(payload.get("headers", []))

        from_header = headers.get("From", "")
        from_email = parseaddr(from_header)[1] or from_header
        subject = headers.get("Subject", "(No Subject)")
        body_raw = self._extract_body(payload) or raw_message.get("snippet", "")
        body_clean = self._clean_text(body_raw)

        return {
            "id": raw_message["id"],
            "from_email": from_email,
            "subject": subject,
            "body_clean": body_clean,
        }

    def fetch_unread(self, max_results: int = 5) -> list[dict[str, str]]:
        message_ids = self.list_unread_message_ids(max_results=max_results)
        return [self.get_message(message_id) for message_id in message_ids]

    @retry(wait=wait_exponential(multiplier=1, min=1, max=8), stop=stop_after_attempt(3), reraise=True)
    def send_email(self, to: str, subject: str, body: str) -> str:
        mime = MIMEText(body)
        mime["To"] = to
        mime["Subject"] = subject

        encoded = base64.urlsafe_b64encode(mime.as_bytes()).decode("utf-8")
        request_body: dict[str, Any] = {"raw": encoded}

        try:
            response = self.service.users().messages().send(userId="me", body=request_body).execute()
            return response["id"]
        except HttpError as exc:
            raise RuntimeError(f"Failed to send email to {to}: {exc}") from exc

    def _extract_body(self, payload: dict[str, Any]) -> str:
        mime_type = payload.get("mimeType", "")
        body_data = payload.get("body", {}).get("data")
        parts = payload.get("parts", [])

        if mime_type == "text/plain" and body_data:
            return self._decode_base64url(body_data)

        if mime_type == "text/html" and body_data:
            return self._decode_base64url(body_data)

        for part in parts:
            value = self._extract_body(part)
            if value:
                return value

        if body_data:
            return self._decode_base64url(body_data)
        return ""

    def _clean_text(self, raw_text: str) -> str:
        if not raw_text:
            return ""

        plain = raw_text
        if HTML_TAG_PATTERN.search(raw_text):
            plain = BeautifulSoup(raw_text, "html.parser").get_text(separator="\n")

        lines = [line.rstrip() for line in plain.splitlines()]
        cleaned: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith(">"):
                continue
            if ON_WROTE_PATTERN.match(stripped) or FORWARD_PATTERN.match(stripped):
                break
            cleaned.append(line)

        joined = "\n".join(cleaned).split("\n--\n", maxsplit=1)[0]
        normalized_lines = [re.sub(r"\s+", " ", line).strip() for line in joined.replace("\t", " ").splitlines()]
        return "\n".join(line for line in normalized_lines if line).strip()

    @staticmethod
    def _decode_base64url(data: str) -> str:
        padding = "=" * (-len(data) % 4)
        decoded = base64.urlsafe_b64decode(data + padding)
        return decoded.decode("utf-8", errors="ignore")

    @staticmethod
    def _headers_to_map(headers: list[dict[str, str]]) -> dict[str, str]:
        return {header.get("name", ""): header.get("value", "") for header in headers}
