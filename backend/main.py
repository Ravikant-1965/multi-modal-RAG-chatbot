from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# --- [PREVIOUS: Synchronous / Static JSON response] ---
# from simple_ai_assistant import get_ai_response

# --- [NEW: Generator for real-time token streaming & chat session helpers] ---
from simple_ai_assistant import (
    generate_chat_stream,
    new_chat,
    resume_chat,
    get_messages_for_api,
    get_current_chat_path,
)
from memory import list_chats, load_chat, delete_chat

app = FastAPI()

# Allow React (running on localhost:5173 or fallback ports) to call this backend
app.add_middleware(
    CORSMiddleware,
    # --- [PREVIOUS: Fixed list of origins] ---
    # allow_origins=[
    #     "http://localhost:5173",
    #     "http://localhost:5174",
    #     "http://127.0.0.1:5173",
    #     "http://127.0.0.1:5174",
    # ],
    # --- [NEW: Allow any local frontend origin so no port is ever blocked by CORS] ---
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class MessageRequest(BaseModel):
    message: str


class ChatPathRequest(BaseModel):
    path: str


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