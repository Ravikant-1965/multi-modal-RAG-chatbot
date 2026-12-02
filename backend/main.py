import base64
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# --- [PREVIOUS: Synchronous / Static JSON response] ---
# from simple_ai_assistant import get_ai_response

# --- [NEW: Generator for real-time token streaming & chat session helpers] ---
from simple_ai_assistant import (
    client,
    generate_chat_stream,
    new_chat,
    resume_chat,
    get_messages_for_api,
    get_current_chat_path,
)
from memory import list_chats, load_chat, delete_chat

app = FastAPI()

frontend_urls = [
    url.strip().rstrip("/")
    for url in os.getenv("FRONTEND_URL", "").split(",")
    if url.strip()
]

# Allow local React dev servers, configured FRONTEND_URL, and Vercel deployments
app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_urls,
    allow_origin_regex=r"(http://(localhost|127\.0\.0\.1)(:\d+)?|https://.*\.vercel\.app)",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class MessageRequest(BaseModel):
    message: str


class ChatPathRequest(BaseModel):
    path: str


class TranscribeRequest(BaseModel):
    audio_base64: str
    mime_type: str = "audio/webm"


MIME_TO_EXT = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
}


def _is_known_chat_path(path: str) -> bool:
    return any(chat["path"] == path for chat in list_chats())


# --- [PREVIOUS: Static JSON endpoint that returned all text in one shot] ---
# @app.post("/api/chat")
# def chat_endpoint(req: MessageRequest):
#     reply = get_ai_response(req.message)
#     return {"reply": reply}

# --- [NEW: StreamingResponse endpoint yielding live tokens to React] ---
@app.post("/api/chat")
def chat_endpoint(req: MessageRequest):
    return StreamingResponse(
        generate_chat_stream(req.message),
        media_type="text/plain"
    )


@app.get("/api/chats")
def get_chats_endpoint():
    return {
        "chats": list_chats(),
        "current_path": get_current_chat_path(),
        "messages": get_messages_for_api(),
    }


@app.post("/api/chats/new")
def new_chat_endpoint():
    new_chat()
    return {
        "status": "ok",
        "current_path": get_current_chat_path(),
        "messages": [],
    }


@app.post("/api/chats/resume")
def resume_chat_endpoint(req: ChatPathRequest):
    if not _is_known_chat_path(req.path):
        raise HTTPException(status_code=404, detail="Chat not found")

    data = load_chat(req.path)
    if data is None:
        raise HTTPException(status_code=500, detail="Failed to load chat")

    resume_chat(req.path, data.get("messages", []))
    return {
        "status": "ok",
        "current_path": get_current_chat_path(),
        "messages": get_messages_for_api(),
    }


@app.delete("/api/chats")
def delete_chat_endpoint(req: ChatPathRequest):
    if not _is_known_chat_path(req.path):
        raise HTTPException(status_code=404, detail="Chat not found")

    if req.path == get_current_chat_path():
        new_chat()

    deleted = delete_chat(req.path)
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat not found")

    return {
        "status": "ok",
        "current_path": get_current_chat_path(),
        "messages": get_messages_for_api(),
    }


@app.post("/api/transcribe")
def transcribe_endpoint(req: TranscribeRequest):
    raw_b64 = req.audio_base64.strip()
    if "," in raw_b64:
        raw_b64 = raw_b64.split(",", 1)[1]

    try:
        audio_bytes = base64.b64decode(raw_b64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 audio data")

    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording")

    base_mime = req.mime_type.split(";", 1)[0].strip().lower()
    ext = MIME_TO_EXT.get(base_mime, ".webm")
    whisper_model = os.getenv("WHISPER_MODEL", "whisper-large-v3-turbo")

    try:
        transcript = client.audio.transcriptions.create(
            model=whisper_model,
            file=(f"recording{ext}", audio_bytes, base_mime or "audio/webm"),
        )
        return {"text": (getattr(transcript, "text", "") or "").strip()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e}")