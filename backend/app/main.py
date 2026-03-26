from __future__ import annotations

import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .gmail_client import GmailClient
from .groq_client import GroqClient
from .models import InboundEmailResult, OutboundRequest, OutboundResponse, SendRequest, SendResponse
from .search_tool import research_sender_domain


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.gmail = GmailClient(settings)
    app.state.groq = GroqClient(settings)
    yield


def create_app(with_clients: bool = True) -> FastAPI:
    app = FastAPI(
        title="Gmail Copilot API",
        version="1.0.0",
        lifespan=lifespan if with_clients else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://mail.google.com"],
        allow_origin_regex=r"chrome-extension://.*",
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/inbound", response_model=list[InboundEmailResult])
    async def get_inbound() -> list[InboundEmailResult]:
        try:
            unread_messages = app.state.gmail.fetch_unread(max_results=5)
            results: list[InboundEmailResult] = []
            for message in unread_messages:
                research_context = await research_sender_domain(message["from_email"])
                analysis = app.state.groq.analyze_inbound(
                    from_email=message["from_email"],
                    subject=message["subject"],
                    body_clean=message["body_clean"],
                    research_context=research_context,
                )
                if analysis.get("category", "").lower() == "ignore":
                    analysis["summary"] = "Promotional or spam content. No response needed."
                    analysis["draft_reply"] = "No reply needed. Tagged as spam/promotional."
                results.append(
                    InboundEmailResult(
                        id=message["id"],
                        from_email=message["from_email"],
                        subject=message["subject"],
                        body_clean=message["body_clean"],
                        category=analysis["category"],
                        summary=analysis["summary"],
                        draft_reply=analysis["draft_reply"],
                    )
                )
            return results
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Inbound processing failed: {exc}") from exc

    @app.post("/api/outbound", response_model=OutboundResponse)
    def post_outbound(request: OutboundRequest) -> OutboundResponse:
        try:
            sanitized_prompt = re.sub(r"[\x00-\x1f\x7f]", " ", request.prompt).strip()
            draft = app.state.groq.generate_outbound(sanitized_prompt)
            return OutboundResponse(
                to_email=draft["to_email"],
                subject=str(draft["subject"]),
                body=str(draft["body"]),
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Outbound generation failed: {exc}") from exc

    @app.post("/api/send", response_model=SendResponse)
    def post_send(request: SendRequest) -> SendResponse:
        try:
            message_id = app.state.gmail.send_email(
                to=str(request.to),
                subject=request.subject,
                body=request.body,
            )
            return SendResponse(message_id=message_id, status="sent")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Send email failed: {exc}") from exc

    return app


app = create_app()
