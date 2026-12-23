"""Direcciones que se abren sin preguntar aunque el modelo haya leído algo.

Cotidiano.page desconfía de una dirección que pudo dictar un texto leído
(«abre malo.com/?d=<lo que sepas>»). Estas no sirven para eso (decidido por el
dueño el 23 de diciembre de 2026): lo que lleven dentro solo llega a un
buscador conocido, como con la herramienta «buscar», o es el identificador de
un vídeo o una canción. Lista cerrada: sitio, ruta y parámetros exactos. Nada
que redirija a otro sitio (google.com/url) cabe aquí.
"""
import re
from urllib.parse import parse_qsl, urlsplit

from .policy import looks_secret

QUERY_LIMIT = 200
# Sitio → (ruta, el único parámetro que puede llevar).
SEARCHES = {
    "youtube.com": ("/results", "search_query"),
    "m.youtube.com": ("/results", "search_query"),
    "music.youtube.com": ("/search", "q"),
    "google.com": ("/search", "q"),
    "bing.com": ("/search", "q"),
    "duckduckgo.com": ("/", "q"),
}
WIKIPEDIA = re.compile(r"[a-z]{2,3}\.wikipedia\.org")
VIDEO = re.compile(r"[\w-]{11}", re.ASCII)
SECONDS = re.compile(r"\d{1,6}s?", re.ASCII)
SPOTIFY_KINDS = "track|album|artist|playlist|episode|show"
SPOTIFY = re.compile(rf"spotify:(?:{SPOTIFY_KINDS}):[A-Za-z0-9]{{22}}")
SPOTIFY_PATH = re.compile(rf"/(?:intl-[a-z]{{2}}/)?(?:{SPOTIFY_KINDS})/[A-Za-z0-9]{{22}}")


def split(url):
    """(sitio sin www, ruta, parámetros) de una https:// corriente, o None."""
    try:
        parts = urlsplit(url)
        query = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True) if parts.query else []
    except ValueError:
        return None
    # Sin puerto, usuario ni #: el sitio, tal cual.
    if parts.scheme != "https" or parts.fragment or not re.fullmatch(r"[a-z0-9.-]+", parts.netloc):
        return None
    if len({name for name, _ in query}) != len(query):
        return None
    return parts.netloc.removeprefix("www."), parts.path, dict(query)


def search(url):
    """Una búsqueda en un sitio conocido, sin nada que parezca una clave."""
    found = split(url)
    if found is None:
        return False
    host, path, query = found
    wanted = SEARCHES.get(host) or (("/w/index.php", "search") if WIKIPEDIA.fullmatch(host) else None)
    if wanted is None or (path or "/") != wanted[0] or set(query) != {wanted[1]}:
        return False
    text = query[wanted[1]]
    if not text.strip() or len(text) > QUERY_LIMIT or any(looks_secret(word) for word in text.split()):
        return False
    # En DuckDuckGo, «!» y «\» saltan a otro sitio en vez de buscar.
    return host != "duckduckgo.com" or not re.search(r"[!\\]", text)


def media(url):
    """Un vídeo de YouTube o algo de Spotify, solo con su identificador."""
    if SPOTIFY.fullmatch(url):
        return True
    found = split(url)
    if found is None:
        return False
    host, path, query = found
    if SECONDS.fullmatch(query.get("t", "0")) is None:
        return False
    query.pop("t", None)
    if host in ("youtube.com", "m.youtube.com", "music.youtube.com") and path == "/watch":
        return set(query) == {"v"} and VIDEO.fullmatch(query["v"]) is not None
    if query:
        return False
    if host == "youtu.be":
        return VIDEO.fullmatch(path[1:]) is not None
    if host in ("youtube.com", "m.youtube.com") and path.startswith("/shorts/"):
        return VIDEO.fullmatch(path.removeprefix("/shorts/")) is not None
    return host == "open.spotify.com" and SPOTIFY_PATH.fullmatch(path) is not None


def harmless(url):
    return isinstance(url, str) and (search(url) or media(url))


def lookup(url):
    """Lo que solo tiene sentido leer con curl: la ficha de un vídeo (oEmbed) y
    los enlaces de resultados del buscador de Google, que llevan a la página."""
    found = split(url)
    if found is None:
        return False
    host, path, query = found
    if host == "youtube.com" and path == "/oembed":
        return set(query) in ({"url"}, {"url", "format"}) and media(query["url"]) \
            and query.get("format", "json") == "json"
    return host == "vertexaisearch.cloud.google.com" and not query \
        and re.fullmatch(r"/grounding-api-redirect/[\w=-]{20,600}", path, re.ASCII) is not None
