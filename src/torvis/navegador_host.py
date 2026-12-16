"""El proceso que arranca el navegador para hablar con su extensión.

    python -m torvis.navegador_host

Con el navegador habla por stdin/stdout (mensajería nativa: longitud y JSON);
con Torvis, por un socket de una carpeta que solo abre el usuario. Termina
cuando el navegador cierra el canal. Solo pasa mensajes: no decide nada.
"""
import json
import os
import socket
import struct
import sys
import threading

from . import navegador

LIMIT = 1024 * 1024      # lo que acepta el navegador por mensaje


def peer_is_connector(link):
    """Solo el conector de Torvis: otro programa (una orden de Bash de la IA)
    se saltaría las preguntas."""
    pid = struct.unpack("3i", link.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[0]
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as file:
            words = file.read().split(b"\0")
    except OSError:
        return False
    return any(words[i:i + 2] in ([b"-m", b"torvis.navegador_mcp"], [b"-m", b"torvis"]) for i in range(len(words)))


class Host:
    def __init__(self, source, sink, allowed=peer_is_connector):
        self.source, self.sink, self.allowed = source, sink, allowed
        self.waiting = {}
        self.lock = threading.Lock()

    def send(self, message):
        data = json.dumps(message).encode()
        if len(data) > LIMIT:
            raise ValueError("mensaje demasiado grande")
        with self.lock:
            self.sink.write(struct.pack("=I", len(data)) + data)
            self.sink.flush()

    def exactly(self, size):
        data = bytearray()
        while len(data) < size:
            chunk = self.source.read(size - len(data))
            if not chunk:
                return None
            data += chunk
        return bytes(data)

    def listen_browser(self):
        while head := self.exactly(4):
            body = self.exactly(struct.unpack("=I", head)[0])
            if body is None:
                return
            message = json.loads(body)
            link = self.waiting.pop(message.get("id"), None)
            if link is not None:
                try:
                    link.sendall(json.dumps(message).encode() + b"\n")
                except OSError:
                    pass
                link.close()

    def serve(self, link):
        try:
            if not self.allowed(link):
                link.sendall(b'{"error": "Solo Torvis puede usar este canal."}\n')
                link.close()
                return
            link.settimeout(10)
            received = bytearray()
            while not received.endswith(b"\n"):
                chunk = link.recv(65536)
                if not chunk or len(received) > LIMIT:
                    link.close()
                    return
                received += chunk
            link.settimeout(None)
            message = json.loads(received)
            self.waiting[message["id"]] = link
            self.send(message)
        except (OSError, ValueError, KeyError, TypeError):
            link.close()

    def accept(self, server):
        while True:
            try:
                link, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(link,), daemon=True).start()


def main():
    folder = navegador.socket_dir()
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    for old in folder.glob("*.sock"):      # los de navegadores que ya no están
        if not os.path.exists(f"/proc/{old.stem}"):
            old.unlink(missing_ok=True)
    path = folder / f"{os.getpid()}.sock"
    path.unlink(missing_ok=True)
    host = Host(sys.stdin.buffer, sys.stdout.buffer)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        path.chmod(0o600)
        server.listen(8)
        threading.Thread(target=host.accept, args=(server,), daemon=True).start()
        try:
            host.send({"hola": 1})
            host.listen_browser()
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
