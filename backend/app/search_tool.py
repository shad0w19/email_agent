from __future__ import annotations

import asyncio
import logging
from typing import Any

from duckduckgo_search import DDGS

logger = logging.getLogger(__name__)

COMMON_DOMAINS = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "protonmail.com"}


async def research_sender_domain(email_address: str) -> str:
    """
    Asynchronously research the sender's company domain using DuckDuckGo.
    
    Args:
        email_address: Sender's email address (e.g., hello@whimsical.com)
    
    Returns:
        A summary string of company information, or empty string if research fails or domain is common.
    """
    try:
        domain = email_address.split("@")[-1] if "@" in email_address else ""
        
        if not domain or domain.lower() in COMMON_DOMAINS:
            return ""
        
        def _search() -> str:
            """Perform synchronous search in thread pool to avoid blocking."""
            try:
                ddgs = DDGS()
                results = ddgs.text(f"{domain} company overview what do they do", max_results=3)
                if not results:
                    return ""
                
                summaries = [result.get("body", "") for result in results if result.get("body")]
                combined = " ".join(summaries)
                return combined[:500] if combined else ""
            except Exception as e:
                logger.warning(f"DuckDuckGo search warning for domain {domain}: {type(e).__name__}")
                return ""
        
        loop = asyncio.get_event_loop()
        research_result = await loop.run_in_executor(None, _search)
        return research_result
    except Exception as e:
        logger.warning(f"research_sender_domain warning: {type(e).__name__}")
        return ""
