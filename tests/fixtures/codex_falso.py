"""Un «codex app-server» de mentira: contesta según el guion de CODEX_HOME/guion.json."""
import json
import os
import sys
from pathlib import Path

HOME = Path(os.environ["CODEX_HOME"])
PLAN = json.loads((HOME / "guion.json").read_text())


def send(message):
    print(json.dumps(message), flush=True)


def note(entry):
    with open(HOME / "visto.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")


sys.stdin.reconfigure(encoding="utf-8")   # Torvis escribe UTF-8 por la tubería
note({"args": sys.argv[1:], "env": sorted(os.environ), "cwd": os.getcwd()})
for line in sys.stdin:
    message = json.loads(line)
    note(message)
    method, number = message.get("method"), message.get("id")
    if method is None:                              # la respuesta de Torvis a algo que pidió Codex
        events = PLAN["turno"].pop(0) if PLAN["turno"] else []
    elif number is None:
        continue
    else:
        send({"id": number, **PLAN.get(method, {"result": {}})})
        events = PLAN["turno"].pop(0) if method == "turn/start" else PLAN.get("avisos", []) \
            if method == "account/login/start" else []
    for event in events:
        send(event)
