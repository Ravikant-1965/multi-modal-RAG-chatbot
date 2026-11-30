#standard library Imports
import os
from types import SimpleNamespace
# Third party imports
from openai import OpenAI
from dotenv import load_dotenv
# Local Module imports
from tools import TOOLS, execute_tool_call
from Utilities.utilities import log
from memory import list_chats, load_chat, save_chat, delete_chat


load_dotenv() #by default looks for .env file

client = OpenAI(   # if the module is kept empty then it will automatically start calling a model
    base_url=os.getenv("BASE_URL"),  # here we specidied to call OLLAMA model
    api_key=os.getenv("API_KEY"),
)

messages = []

SYSTEM_PROMPT = {
        "role":"system",
        "content":"You are humble assitant. Resopond within 500 words"
    }

messages.append(SYSTEM_PROMPT)
chat_file_path = None           # None -> means a new chat that is not saved yet


def stream_chat(history):
    
    stream = client.chat.completions.create(
        model=os.getenv("MODEL"),
        messages=history,
        tools=TOOLS,
        stream=True,
    )
    
    full_response = ""
    calls = {}
    label_printed = False

    for chunk in stream:
        if not chunk:
            continue

        delta = chunk.choices[0].delta
        
        #1. Content Streaming : Do we have content from the LLM
        if delta.content:

            if not label_printed:
                print("AI: ", end="", flush=True)
                label_printed = True

            print(delta.content, end="", flush=True)
            full_response += delta.content


        #2. Tool Calls : Is the LLM asking you to call a tool
        for tc in (delta.tool_calls or []):
            obj = calls.setdefault(
                tc.index,
                SimpleNamespace(id=None, function=SimpleNamespace(name="", arguments="")),
            )
            if tc.id:
                obj.id = tc.id
            if tc.function and tc.function.name:
                obj.function.name += tc.function.name
            if tc.function and tc.function.arguments:
                obj.function.arguments += tc.function.arguments


    if label_printed:
        print()

    calls_list = []
    for key in sorted(calls):
        calls_list.append(calls[key])
    return full_response, calls_list


def build_tool_calls_payload(tool_calls):
    
    """
    builds are collected tool calls into the dict format
    that the API expexts inside an assitant message.
    """
    payload = []
    for tool_call in tool_calls:

        payload.append(
            {
                "id": tool_call.id,
                "type": "function",
                "function": {
                    "name": tool_call.function.name,
                    "arguments": tool_call.function.arguments
                }
            }
        )
    return payload


# Print the saved chats as a numbered list
def show_chats(chats):  # fixed: added chats parameter
    for chat_number, chat in enumerate(chats, start=1):
        title   = chat["title"]
        updated = chat["updated"]
        print(f"{chat_number}. {title} (last updated: {updated})")



if __name__ == "__main__":


    # Before starting the chat, offer the user to resume the last conversation
    existing_chats = list_chats()  # fixed: typo existing_cahts → existing_chats
    if existing_chats:
        last_chat = existing_chats[0]  # fixed: existig_chats → existing_chats
        answer = input(
            f"Do you want to resume the last conversation? "
            f"({last_chat['title']})? (y/n): "
        )

        if answer == "y":  # fixed: y → "y" (was NameError: y undefined)
            data = load_chat(last_chat["path"])
            if data is not None:
                messages = data["messages"]
                chat_file_path = last_chat["path"]
                print(f"\nResumed {last_chat['title']} ({len(data['messages'])} messages)")
        else:
            chat_file_path = None



    while True:
        user_input = input("Ravi: ")

        if user_input.lower() in ["exit", "bye", "quit"]:
            break

        command = user_input.strip().lower()

        if command == "/new":
            messages = [SYSTEM_PROMPT]
            chat_file_path = None
            print("Started a new chat. The Old one is saved")
            continue
        
        if command == "/chats":
            chats = list_chats()
            if chats:
                show_chats(chats)
            else:
                print("No saved chats found.")
                continue

        if command == "/resume":
            chats = list_chats()
            if not chats:
                print("No saved chats to resume.")
                continue
            
            show_chats(chats)
            choice = input("Enter the chat number to resume (Press enter to cancel): ")
            choice = choice.strip()

            if not choice:
                print("No chat selected. Returning to main menu.")
                continue

            if not choice.isdigit() or not (1 <= int(choice) <= len(chats)):
                print("Canceled. Invalid Choice")
                continue

            picked = chats[int(choice)-1]
            data = load_chat(picked["path"])
            if data is not None:
                messages = [SYSTEM_PROMPT] + data["messages"]
                chat_file_path = picked["path"]
                print(f"\nResumed {picked['title']} ({len(data['messages'])} messages)")
            continue


        if command == "/delete":
            chats = list_chats()
            if not chats:
                print("No saved chats found.")
                continue

            show_chats(chats)  # Displays: 1. Hello AI, 2. Weather query...
            
            toDel = input("Enter chat number to delete: ").strip()
            if not toDel:
                print("No chat selected.")
                continue

            if toDel.isdigit():
                index = int(toDel) - 1
                if 0 <= index < len(chats):
                    # The user typed a number, but Python gets the path from the list!
                    picked = chats[index]
                    if picked["path"] == chat_file_path:
                        chat_file_path = None
                        messages = [SYSTEM_PROMPT]  # Reset the context  
                    delete_chat(picked["path"])
                    print(f"Chat '{picked['title']}' deleted successfully.")
                else:
                    print("Invalid chat number.")
            else:
                print("Invalid input. Please enter a valid number.")
            continue


        messages.append(
            {
                "role":"user",
                "content":user_input
            }
        )

        MAX_STEPS = 5

        #chained tool calling
        try :
            for steps in range(MAX_STEPS):

                full_response, tool_calls = stream_chat(messages)

                if not tool_calls:
                    break


                log(f"Step {steps+1}: model requested {len(tool_calls)} tool calls")
                

                messages.append({
                    "role": "assistant",
                    "content": full_response,
                    "tool_calls": build_tool_calls_payload(tool_calls)
                })

                for tool_call in tool_calls:

                    result = execute_tool_call(tool_call)

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": str(result)
                        }
                    )
            else:
                fallback = "Sorry i couldn't finish this within the steps limit"
                messages.append({
                    "role":"assistant",
                    "content":fallback
                })

                print(f"AI:{fallback}")
                chat_file_path = save_chat(messages[1:], chat_file_path)
                continue

        except KeyboardInterrupt:
            print("\nAI: Exiting...(Stopped by User)")
            calls = {}
            break

    
def get_ai_response(user_message: str) -> str:
    # Appends user message and runs the tool/LLM execution loop
    messages.append({"role": "user", "content": user_message})
    
    MAX_STEPS = 5
    for step in range(MAX_STEPS):
        full_response, tool_calls = stream_chat(messages)
        if not tool_calls:
            messages.append({"role": "assistant", "content": full_response})
            return full_response

        messages.append({
            "role": "assistant",
            "content": full_response,
            "tool_calls": build_tool_calls_payload(tool_calls)
        })

        for tool_call in tool_calls:
            result = execute_tool_call(tool_call)
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": str(result)
            })
    return "Sorry, I couldn't finish this within the steps limit."


def generate_chat_stream(user_message: str):
    """
    Generator that yields tokens in real-time as they stream from the LLM,
    handling any intermediate tool calls (weather, RAG, time) seamlessly.
    """
    global chat_file_path
    messages.append({"role": "user", "content": user_message})

    MAX_STEPS = 5
    for step in range(MAX_STEPS):
        stream = client.chat.completions.create(
            model=os.getenv("MODEL"),
            messages=messages,
            tools=TOOLS,
            stream=True,
        )

        full_response = ""
        calls = {}

        for chunk in stream:
            if not chunk or not chunk.choices:
                continue

            delta = chunk.choices[0].delta

            # Yield tokens live to the frontend stream
            if delta.content:
                full_response += delta.content
                yield delta.content

            # Accumulate any tool calls
            for tc in (delta.tool_calls or []):
                obj = calls.setdefault(
                    tc.index,
                    SimpleNamespace(id=None, function=SimpleNamespace(name="", arguments="")),
                )
                if tc.id:
                    obj.id = tc.id
                if tc.function and tc.function.name:
                    obj.function.name += tc.function.name
                if tc.function and tc.function.arguments:
                    obj.function.arguments += tc.function.arguments

        tool_calls = [calls[k] for k in sorted(calls)]

        # If no tool calls requested, the model is done responding
        if not tool_calls:
            messages.append({"role": "assistant", "content": full_response})
            # Auto-save chat after every reply (skips system + tool messages)
            saveable = [m for m in messages if m["role"] in ("user", "assistant")]
            chat_file_path = save_chat(saveable, chat_file_path)
            return

        # Record assistant tool request into conversation history
        messages.append({
            "role": "assistant",
            "content": full_response,
            "tool_calls": build_tool_calls_payload(tool_calls)
        })

        # Execute each requested tool call and add results back to messages
        for tool_call in tool_calls:
            result = execute_tool_call(tool_call)
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": str(result)
            })

    fallback = "Sorry, I couldn't finish this within the steps limit."
    messages.append({"role": "assistant", "content": fallback})
    yield fallback


# --- [NEW: API helpers for chat session management] ---

def new_chat():
    """Reset the in-memory session so the next message starts a fresh chat."""
    global messages, chat_file_path
    messages = [SYSTEM_PROMPT]
    chat_file_path = None


def resume_chat(path: str, loaded_messages: list):
    """Load a past chat's messages into the active session."""
    global messages, chat_file_path
    messages = [SYSTEM_PROMPT] + [
        m for m in loaded_messages if m["role"] in ("user", "assistant")
    ]
    chat_file_path = path


def get_messages_for_api():
    """Return only user/assistant messages — safe to send to the frontend."""
    return [m for m in messages if m["role"] in ("user", "assistant")]


def get_current_chat_path():
    """Return the active chat's file path."""
    return chat_file_path
