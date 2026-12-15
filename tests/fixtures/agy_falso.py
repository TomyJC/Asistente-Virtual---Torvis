"""Un «agy acp» de mentira: contesta según guion.json y usa el puente de Torvis como el de verdad."""
import json
import os
import subprocess
import sys
from pathlib import Path

FOLDER = Path(sys.argv[sys.argv.index("--gemini-dir") + 1])
BASE = FOLDER.parent
PLAN = json.loads((BASE / "guion.json").read_text())


def send(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def note(entry):
    with open(BASE / "visto.jsonl", "a") as file:
        file.write(json.dumps(entry) + "\n")


note({"args": sys.argv[1:], "env": sorted(os.environ), "cwd": os.getcwd(),
      "reglas": json.loads((FOLDER / "antigravity-cli/settings.json").read_text()),
      "agente": (FOLDER / "config/agents/torvis.md").read_text()})
server = json.loads((FOLDER / "config/mcp_config.json").read_text())["mcpServers"].get("torvis")
bridge = None
if server:
    bridge = subprocess.Popen([server["command"], *server["args"]], stdin=-1, stdout=-1, text=True)


def ask(number, method, params):
    bridge.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}) + "\n")
    bridge.stdin.flush()
    return json.loads(bridge.stdout.readline())


if bridge:
    ask(1, "initialize", {"protocolVersion": "2025-06-18"})
    note({"herramientas": ask(2, "tools/list", {})["result"]["tools"], "ajustes": server["tools"]})
for line in sys.stdin:
    message = json.loads(line)
    note(message)
    method, number = message.get("method"), message.get("id")
    if method is None:
        continue
    if method == "session/prompt":
        for event in PLAN.get("turno", []):
            if "usa" in event:
                note({"resultado": ask(9, "tools/call", {"name": event["usa"], "arguments": event["con"]})["result"]})
            elif "update" in event:
                send({"method": "session/update", "params": {"update": event["update"]}})
            else:
                send(event)
        send({"id": number, **PLAN.get("fin", {"result": {"stopReason": "end_turn"}})})
        continue
    replies = PLAN.get(method, {"result": {}})
    send({"id": number, **(replies.pop(0) if isinstance(replies, list) else replies)})
