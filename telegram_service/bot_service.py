#!/usr/bin/env python3
"""MKT Guardian Telegram bot running with Pipa: wizard /nova, 6 perguntas."""
import json, os, time, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from telegram_api import call

CHAT_ID = 6449709268
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
REQUESTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pedidos_campanha.jsonl")

STEPS = [
    ("publico", "1/6 — Para quem é a campanha?", ["Idosos", "Pais", "Empresários", "Escolas"]),
    ("golpe", "2/6 — Qual golpe?", ["Falso parente", "PIX", "Falsa central", "Clonagem de voz", "Phishing", "Link malicioso", "Falso emprego", "Falso investimento"]),
    ("midia", "3/6 — Tipo de mídia? (o formato eu ajusto pelo canal)", ["Vídeo curto", "Imagem", "Você decide o melhor"]),
    ("canal", "4/6 — Canal?", ["Instagram", "TikTok", "Instagram e TikTok"]),
    ("objetivo", "5/6 — Objetivo?", ["Teste grátis", "Instalar o app", "Conhecer o Guardian AI"]),
    ("revisao", "6/6 — Revisão?", ["Revisar antes de produzir", "Produzir direto e me mostrar"]),
]

def load_state():
    try: return json.load(open(STATE_FILE))
    except Exception: return {"offset": 623089714, "sessions": {}}

def save_state(s):
    tmp = STATE_FILE + ".tmp"
    json.dump(s, open(tmp, "w"))
    os.replace(tmp, STATE_FILE)

def send(text, options=None):
    body = {"chat_id": CHAT_ID, "text": text}
    if options is None:
        body["reply_markup"] = {"remove_keyboard": True}
    if options:
        body["reply_markup"] = {"keyboard": [[{"text": o}] for o in options],
                                "resize_keyboard": True, "one_time_keyboard": True}
    return call("sendMessage", body)

def ask_step(session):
    key, question, options = STEPS[session["step"]]
    send(question, options)

def handle(text, state):
    sessions = state.setdefault("sessions", {})
    session = sessions.get(str(CHAT_ID))
    cmd = text.strip().lower()
    if cmd in ("/start", "/ajuda", "ajuda"):
        send("Olá, Leandro! Sou o robô da fábrica MKT Guardian AI, rodando com a Pipa. ✅\n\n/nova — criar uma campanha\n/cancelar — cancelar o pedido atual")
        return
    if cmd == "/cancelar":
        sessions.pop(str(CHAT_ID), None)
        send("Pedido cancelado. Manda /nova quando quiser recomeçar.")
        return
    if cmd == "/nova":
        sessions[str(CHAT_ID)] = {"step": 0, "answers": {}}
        ask_step(sessions[str(CHAT_ID)])
        return
    if session is not None:
        key, question, options = STEPS[session["step"]]
        if text.strip() not in options:
            send("Escolhe uma das opções do teclado, por favor.", options)
            return
        session["answers"][key] = text.strip()
        session["step"] += 1
        if session["step"] < len(STEPS):
            ask_step(session)
        else:
            answers = session["answers"]
            sessions.pop(str(CHAT_ID), None)
            with open(REQUESTS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps({"chat_id": CHAT_ID, "answers": answers,
                                    "ts": int(time.time())}, ensure_ascii=False) + "\n")
            resumo = "\n".join(f"• {k}: {v}" for k, v in answers.items())
            send(f"Pedido registrado! ✅\n\n{resumo}\n\nA Pipa vai produzir o criativo e te mostrar para aprovação. Nada é publicado sem o teu OK.")
        return
    todas_opcoes = [o for _, _, opts in STEPS for o in opts]
    if text.strip() in todas_opcoes:
        send("Esse botão era do pedido anterior, que já foi registrado e atendido. ✅\n\nPara um novo pedido, manda /nova.")
        return
    send("Manda /nova para criar uma campanha, ou /ajuda para ver os comandos.")

def main():
    state = load_state()
    while True:
        try:
            status, payload = call("getUpdates", {"offset": state["offset"], "timeout": 25,
                                                  "allowed_updates": ["message"]})
            if status == 200 and payload.get("ok"):
                for update in payload.get("result", []):
                    state["offset"] = update["update_id"] + 1
                    msg = update.get("message") or {}
                    if (msg.get("chat") or {}).get("id") != CHAT_ID:
                        continue
                    if msg.get("text"):
                        handle(msg["text"], state)
                    save_state(state)
            else:
                print("getUpdates falhou", status, payload, flush=True)
                time.sleep(5)
        except Exception as exc:
            print("erro", repr(exc), flush=True)
            time.sleep(5)

if __name__ == "__main__":
    main()
