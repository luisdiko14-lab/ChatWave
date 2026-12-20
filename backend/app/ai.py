import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from .auth import get_current_user
from .schemas import UserProfile

router = APIRouter(prefix="/ai", tags=["Wave AI"])
GROQ_MODEL = "openai/gpt-oss-20b"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


@router.get("/status")
def wave_ai_status():
    """Safe diagnostic: reports configuration state without exposing the credential."""
    return {"configured": bool(os.getenv("GROQ_SECRET", "").strip()), "model": GROQ_MODEL}


class ChatTurn(BaseModel):
    role: str
    content: str = Field(min_length=1, max_length=6000)

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in {"user", "assistant"}:
            raise ValueError("Only user and assistant turns are accepted.")
        return value

    @field_validator("content")
    @classmethod
    def non_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank.")
        return value


class WaveAIRequest(BaseModel):
    messages: list[ChatTurn] = Field(min_length=1, max_length=20)


class WaveAIResponse(BaseModel):
    answer: str
    model: str


@router.post("/chat", response_model=WaveAIResponse)
def wave_ai_chat(
    body: WaveAIRequest,
    current_user: UserProfile = Depends(get_current_user),
):
    """Authenticated Wave AI chat. The Groq credential stays on the server."""
    secret = os.getenv("GROQ_SECRET")
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Wave AI is not configured. Add the GROQ_SECRET server environment secret.",
        )

    messages = [
        {
            "role": "system",
            "content": (
                "You are Wave AI, the helpful assistant built into ChatWave. "
                "If someone asks what this app is, explain kindly and respectfully that ChatWave is a messaging and community app for private and group chats, servers, channels, roles, member management, and bots. Voice/video calling is not yet available unless explicitly enabled in the current app. "
                "Describe only features known to exist; clearly say when a feature is planned or unavailable. "
                "Be patient, welcoming, inclusive, helpful, and respectful. Never be rude, dismissive, or judgmental. "
                "Never claim to send messages, change accounts, or perform actions outside this chat."
            ),
        }
    ]
    messages.extend(
        {"role": turn.role, "content": turn.content}
        for turn in body.messages[-20:]
    )
    payload = json.dumps({
        "model": GROQ_MODEL,
        "messages": messages,
        "temperature": 0.7,
        "max_completion_tokens": 1200,
        "include_reasoning": False,
    }).encode("utf-8")
    request = Request(
        GROQ_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        # Return actionable provider diagnostics without exposing credentials or raw headers.
        try:
            provider_payload = json.loads(error.read().decode("utf-8"))
            provider_message = provider_payload.get("error", {}).get("message", "")
        except (ValueError, AttributeError, UnicodeDecodeError):
            provider_message = ""
        provider_message = str(provider_message).replace(secret, "[redacted]")[:240]
        if error.code == 429:
            raise HTTPException(status_code=429, detail="Groq rate limit reached. Please retry shortly.")
        if error.code in (401, 403):
            raise HTTPException(status_code=503, detail="Groq rejected GROQ_SECRET. Check that it is a valid, active Groq API key.")
        if error.code == 400:
            raise HTTPException(status_code=502, detail="Groq rejected the model request: " + (provider_message or "invalid request parameters"))
        if error.code == 404:
            raise HTTPException(status_code=502, detail="Groq model or endpoint was not found: " + (provider_message or "check the model ID"))
        raise HTTPException(status_code=502, detail="Groq API error (" + str(error.code) + "): " + (provider_message or "provider request failed"))
    except (URLError, TimeoutError, json.JSONDecodeError):
        raise HTTPException(status_code=502, detail="Wave AI could not reach its provider. Please retry.")
    choices = result.get("choices") or []
    answer = choices[0].get("message", {}).get("content") if choices else None
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(status_code=502, detail="Wave AI returned an empty response.")
    return WaveAIResponse(answer=answer.strip(), model=GROQ_MODEL)
