import os
import json

from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

CHAT_FOLDER = os.getenv("CHAT_FOLDER", "saved_chats")


# Load one chat file. Returns None if file is missing or corrupted.
def load_chat(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading chat from {path}: {e}")
        return None


# List the saved chats, most recently used first
def list_chats():
    if not os.path.exists(CHAT_FOLDER):
        return []
    
    chats = []

    for filename in os.listdir(CHAT_FOLDER):
        if not filename.endswith(".json"):
            continue

        path = os.path.join(CHAT_FOLDER, filename)
        data = load_chat(path)

        if data is None:
            print(f"skipped unreadable chat file: {filename}")
            continue

        chats.append({
            "filename": filename,
            "path": path,
            "title": data.get("title", "Untitled"),
            "updated": data.get("updated", datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M:%S")),
        })

    # Sort the chats by updated timestamp, most recent first
    chats.sort(key=lambda x: x["updated"], reverse=True)
    return chats


# Save a chat. path=None means a brand new chat — creates a new file.
# If path is provided, it updates (overwrites) that existing file.
# Returns the path of the saved file.
def save_chat(messages, path=None):
    if not os.path.exists(CHAT_FOLDER):
        os.makedirs(CHAT_FOLDER, exist_ok=True)

    # Derive a title from the first user message in the list
    user_messages = [m for m in messages if m.get("role") == "user"]
    title = user_messages[0]["content"][:40] if user_messages else "Untitled"

    data = {
        "title": title,
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "messages": messages
    }

    if path is None:
        # Brand-new chat: generate a filename from the current timestamp
        fileName = datetime.now().strftime("chat_%Y%m%d_%H%M%S")
        path = os.path.join(CHAT_FOLDER, f"{fileName}.json")

    # Write to a temp file first, then atomically replace — file is never left empty
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)
    return path



def delete_chat(path):
    if os.path.exists(path):
        os.remove(path)
        print(f"Deleted chat at: {path}")
        return True
    else:
        print(f"Chat not found: {path}")
        return False
