from __future__ import annotations

import json
import re
from typing import Any

from groq import Groq
from pydantic import BaseModel, Field, ValidationError
from tenacity import retry, stop_after_attempt, wait_exponential

from .config import Settings


INBOUND_PROMPT = """
You are an AI email assistant for Gmail.
Analyze the inbound email and respond with valid JSON only.

Return exactly these keys:
- Category
- Summary
- Draft_Reply

Category must be one of:
- Action Required
- Information
- Meeting
- Support
- Personal
- Ignore
- Spam
- Other

Rules:
- If the email is a newsletter, marketing blast, cold sales pitch, spam, or promotional content, categorize it EXACTLY as 'Ignore'.
- Do NOT waste tokens on emails categorized as 'Ignore'; use a generic no-reply message.
- Summary must be under 50 words.
- Draft_Reply must be concise, professional, and ready to send.
- Do not include markdown, explanations, or code fences.
""".strip()

OUTBOUND_PROMPT = """
You are an AI email drafting assistant.
Transform a shorthand user request into a valid email draft and respond with JSON only.

Return exactly these keys:
- To_Email
- Subject
- Body

Rules:
- To_Email should be null if the prompt does not specify a clear recipient email address.
- Subject must be concise and professional.
- Body must be complete, polished, and ready to send.
- Do not include markdown, explanations, or code fences.
""".strip()


class InboundResult(BaseModel):
    category: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    draft_reply: str = Field(min_length=1)


class OutboundResult(BaseModel):
    to_email: str | None = None
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


def parse_inbound_response(payload: dict[str, Any]) -> InboundResult:
    normalized = {
        "category": payload.get("Category") or payload.get("category") or "Other",
        "summary": payload.get("Summary") or payload.get("summary") or "No summary provided.",
        "draft_reply": payload.get("Draft_Reply") or payload.get("draft_reply") or "Thanks for your email.",
    }
    return InboundResult.model_validate(normalized)


def parse_outbound_response(payload: dict[str, Any]) -> OutboundResult:
    normalized = {
        "to_email": payload.get("To_Email") or payload.get("to_email"),
        "subject": payload.get("Subject") or payload.get("subject") or "Quick follow-up",
        "body": payload.get("Body") or payload.get("body") or "Hello,\n\nFollowing up as discussed.\n\nBest regards,",
    }
    return OutboundResult.model_validate(normalized)


class GroqClient:
    def __init__(self, settings: Settings) -> None:
        self.client = Groq(api_key=settings.groq_api_key, timeout=settings.request_timeout_seconds)
        self.model = settings.groq_model

    @retry(wait=wait_exponential(multiplier=1, min=2, max=16), stop=stop_after_attempt(3), reraise=True)
    def analyze_inbound(self, from_email: str, subject: str, body_clean: str, research_context: str = "") -> dict[str, str]:
        context_note = f"\nBackground info on the sender's company: {research_context}. Use this to make the reply highly personalized and relevant." if research_context else ""
        content = self._complete(
            system_prompt=INBOUND_PROMPT + context_note,
            user_prompt=(
                f"Sender: {from_email}\n"
                f"Subject: {subject}\n"
                f"Email Body:\n{body_clean}\n\n"
                "Return JSON now."
            ),
            temperature=0.2,
        )
        payload = self._load_json(content)
        try:
            parsed = parse_inbound_response(payload)
        except ValidationError as exc:
            raise RuntimeError(f"Inbound LLM response did not match schema: {payload}") from exc
        return {
            "category": parsed.category,
            "summary": parsed.summary,
            "draft_reply": parsed.draft_reply,
        }

    @retry(wait=wait_exponential(multiplier=1, min=2, max=16), stop=stop_after_attempt(3), reraise=True)
    def generate_outbound(self, prompt: str) -> dict[str, str | None]:
        sanitized_prompt = re.sub(r"[\x00-\x1f\x7f]", " ", prompt).strip()
        content = self._complete(
            system_prompt=OUTBOUND_PROMPT,
            user_prompt=f"User request:\n{sanitized_prompt}\n\nReturn JSON now.",
            temperature=0.4,
        )
        payload = self._load_json(content)
        try:
            parsed = parse_outbound_response(payload)
        except ValidationError as exc:
            raise RuntimeError(f"Outbound LLM response did not match schema: {payload}") from exc
        return {
            "to_email": parsed.to_email,
            "subject": parsed.subject,
            "body": parsed.body,
        }

    def _complete(self, system_prompt: str, user_prompt: str, temperature: float) -> str:
        completion = self.client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return completion.choices[0].message.content or "{}"

    @staticmethod
    def _load_json(content: str) -> dict[str, Any]:
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"LLM returned non-JSON output: {content}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError(f"LLM returned unexpected JSON type: {type(payload).__name__}")
        return payload
