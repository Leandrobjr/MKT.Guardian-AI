#!/usr/bin/env python3
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot_service import load_state, save_state, handle, CHAT_ID
from telegram_api import call
state = load_state()
status, payload = call("getUpdates", {"offset": state["offset"], "timeout": 0, "allowed_updates": ["message"]})
processed = []
if status == 200 and payload.get("ok"):
    for update in payload.get("result", []):
        state["offset"] = update["update_id"] + 1
        msg = update.get("message") or {}
        if (msg.get("chat") or {}).get("id") == CHAT_ID and msg.get("text"):
            handle(msg["text"], state)
            processed.append(msg["text"])
        save_state(state)
print(json.dumps({"status": status, "processed": processed, "offset": state["offset"]}, ensure_ascii=False))
