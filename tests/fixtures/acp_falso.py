"""Un «copilot --acp» o «grok agent stdio» de mentira: contesta según guion.json
y usa el conector que Torvis le pasa en session/new."""
import json
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(os.environ.get("COPILOT_HOME") or os.environ["GROK_HOME"])
PLAN = json.loads((BASE / "guion.json").read_text())
for channel in (sys.stdin, sys.stdout):     # en Windows no hablarían UTF-8, como los de verdad
    channel.reconfigure(encoding="utf-8")


def send(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def note(entry):
    with open(BASE / "visto.jsonl", "a") as file:
        file.write(json.dumps(entry) + "\n")


def ask(number, method, params):
    bridge.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}) + "\n")
    bridge.stdin.flush()
    return json.loads(bridge.stdout.readline())


bridge = None
profile = next((a for a in sys.argv if a.endswith("torvis.md")), None)
text = Path(profile).read_text() if profile else "".join(p.read_text() for p in (BASE / "agents").glob("*.md"))
note({"args": sys.argv[1:], "env": dict(os.environ), "agente": text})
(BASE / "sessions").mkdir(exist_ok=True)
(BASE / "session-state").mkdir(exist_ok=True)
for line in sys.stdin:
    message = json.loads(line)
    note(message)
    method, number = message.get("method"), message.get("id")
    if method == "session/new" and message["params"]["mcpServers"]:
        server = message["params"]["mcpServers"][0]
        bridge = subprocess.Popen([server["command"], *server["args"]], stdin=-1, stdout=-1, text=True)
        ask(1, "initialize", {})
        ask(2, "tools/list", {})
    if method == "session/prompt":
        for event in PLAN["turno"]:
            if "usa" in event:
                note({"resultado": ask(9, "tools/call", {"name": event["usa"], "arguments": event["con"]})["result"]})
            else:
                send({"method": "session/update", "params": {"update": event}})
        send({"id": number, **PLAN.get("fin", {"result": {"stopReason": "end_turn"}})})
    elif method:
        send({"id": number, **PLAN.get(method, {"result": {}})})
