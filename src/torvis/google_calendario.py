"""Google Calendar: los próximos eventos, para la agenda y el resumen del día.

Lee con la sesión de Google del catálogo (google_cuenta, en el llavero) y el
permiso calendar.readonly, que tienen todos los niveles. Solo lectura. Los
eventos se guardan en una caché (calendario.json, en la carpeta de estado)
que se refresca cada media hora en segundo plano: una orden nunca espera a
Google. El conector de agenda lee esa caché.

Las bibliotecas de Google se importan dentro de las funciones: son un extra.
Los textos de los eventos son datos, nunca órdenes.
"""
import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from . import agenda

API = "https://www.googleapis.com/calendar/v3"
CACHE = "calendario.json"
CACHE_AGE = 30 * 60
DAYS = 60                 # cuántos días hacia delante se guardan
MAX_CALENDARS = 20
MAX_EVENTS = 1000         # por calendario
TIMEOUT = 10
IMPORTANT = re.compile(r"\b(tarea|entrega|trabajo|proyecto|informe|presentaci[oó]n|vence|deadline)\b", re.I)


def to_event(item):
    """Un evento de la API como los de la agenda, o None si no sirve."""
    if not isinstance(item, dict) or item.get("status") == "cancelled":
        return None
    start, end = item.get("start") or {}, item.get("end") or {}
    try:
        if "dateTime" in start:
            moment = datetime.fromisoformat(start["dateTime"]).astimezone().replace(tzinfo=None)
            finish = (datetime.fromisoformat(end["dateTime"]).astimezone().replace(tzinfo=None)
                      if "dateTime" in end else None)
            all_day = False
        elif "date" in start:
            moment = datetime.combine(date.fromisoformat(start["date"]), datetime.min.time())
            finish, all_day = None, True
        else:
            return None
    except (TypeError, ValueError):
        return None
    event = {"inicio": moment, "fin": finish, "todo_el_dia": all_day,
             "titulo": " ".join(str(item.get("summary") or "").split())[:agenda.TEXT_LIMIT * 2],
             "lugar": " ".join(str(item.get("location") or "").split())[:agenda.TEXT_LIMIT]}
    if not event["titulo"]:
        return None
    # Una tarea o una entrega apuntada en el calendario importa aunque no sea
    # un examen: el resumen la dice también en los días siguientes.
    event["importante"] = IMPORTANT.search(event["titulo"]) is not None
    return {**event, **agenda.describe(event)}


def fetch(session, start, end, http=None, save=None):
    """Los eventos de [start, end) de los calendarios visibles de la cuenta."""
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.credentials import Credentials

    from . import google_cuenta
    creds = Credentials.from_authorized_user_info(google_cuenta.server_file(session))
    http = http or AuthorizedSession(creds)
    reply = http.get(f"{API}/users/me/calendarList", params={"minAccessRole": "reader"}, timeout=TIMEOUT)
    reply.raise_for_status()
    calendars = [c for c in reply.json().get("items", [])
                 if isinstance(c, dict) and c.get("id") and c.get("selected", True) and not c.get("hidden")]
    events = []
    for calendar in calendars[:MAX_CALENDARS]:
        reply = http.get(f"{API}/calendars/{quote(calendar['id'], safe='')}/events", timeout=TIMEOUT, params={
            "timeMin": start.astimezone().isoformat(), "timeMax": end.astimezone().isoformat(),
            "singleEvents": "true", "orderBy": "startTime", "maxResults": MAX_EVENTS})
        if reply.status_code != 200:
            continue   # un calendario compartido que ya no se puede leer no tumba los demás
        events += [e for e in map(to_event, reply.json().get("items", [])) if e]
    # Si la biblioteca renovó el token, se guarda en el llavero (como google_cuenta.check).
    if creds.token and creds.token != session.get("token"):
        (save or google_cuenta.save)({**session, "token": creds.token,
                                      "expiry": creds.expiry.isoformat() if creds.expiry else None})
    return events


def _dump(events):
    return [{**e, "inicio": e["inicio"].isoformat(), "fin": e["fin"].isoformat() if e.get("fin") else None}
            for e in events]


def _restore(rows):
    events = []
    for row in rows if isinstance(rows, list) else []:
        try:
            events.append({**row, "inicio": datetime.fromisoformat(row["inicio"]),
                           "fin": datetime.fromisoformat(row["fin"]) if row.get("fin") else None})
        except (KeyError, TypeError, ValueError):
            continue
    return events


def load_cache(state_dir):
    """Los eventos guardados (sin pedir nada a Google)."""
    try:
        saved = json.loads((Path(state_dir) / CACHE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return _restore(saved.get("eventos")) if isinstance(saved, dict) else []


def forget(state_dir):
    """Borra los eventos guardados. Al desconectar Google no debe quedar la agenda."""
    path = Path(state_dir) / CACHE
    for file in (path, path.with_suffix(".tmp")):
        file.unlink(missing_ok=True)


def cached(state_dir, read_session, now=None, wait=None, fetcher=fetch):
    """Los eventos de la caché. Si tiene más de CACHE_AGE, se piden de nuevo en
    segundo plano; con wait, se espera hasta ese tiempo a la respuesta (el
    resumen del día prefiere datos de hoy si llegan pronto)."""
    path = Path(state_dir) / CACHE
    now = time.time() if now is None else now
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    if now - saved.get("pedido", 0) > CACHE_AGE:
        def update():
            try:
                session = read_session()
                if not session:
                    return
                start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                events = fetcher(session, start, start + timedelta(days=DAYS + 1))
                if not read_session():      # se desconectó mientras Google contestaba
                    return
            except Exception:   # sin sesión, caducada o sin red: se sigue con lo que haya
                return
            data = json.dumps({"pedido": time.time(), "eventos": _dump(events)}, ensure_ascii=False)
            temp = path.with_suffix(".tmp")
            temp.write_text(data, encoding="utf-8")
            temp.replace(path)
        worker = threading.Thread(target=update, daemon=True)
        worker.start()
        if wait:
            worker.join(wait)
            return load_cache(state_dir)
    return _restore(saved.get("eventos"))
