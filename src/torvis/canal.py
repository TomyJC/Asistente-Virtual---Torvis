"""Cómo se hablan los procesos de Torvis: un socket en Linux, tuberías en Windows.

En Linux, un socket Unix dice qué proceso llama, y events.py decide con eso
quién puede aprobar. En Windows ese dato se puede falsificar, así que hay dos
canales distintos:

- La ventana habla por su entrada y salida, dos tuberías sin nombre que solo
  tienen ella y el Torvis que la arrancó (serve_window y Window). Ser quien
  está al otro lado es la prueba: solo por ahí se aprueba o se escribe.
- Los demás usan una tubería con nombre, donde quien llama es desconocido
  (caller devuelve None) y solo puede pedir lo inofensivo.

Las órdenes que la ventana ejecuta («torvis --mcp-guardar»…) son otros
procesos. Para demostrar de quién vienen llevan un pase: un secreto de un
minuto que Torvis da a la ventana por su canal privado.
"""
import contextlib
import hashlib
import json
import os
import queue
import select
import socket
import struct
import sys
import threading

from . import sistema

PENDING = 512            # mensajes sin leer antes de soltar a quien no lee
MAX_LINE = 64 * 1024     # lo más largo que manda la ventana


# --- El canal general ------------------------------------------------------------------

def caller(conn):
    """(pid, uid) de quien llama, o (None, None) si el sistema no lo garantiza.
    En Windows, la tubería dice el PID; el usuario lo garantiza la carpeta de datos."""
    if isinstance(conn, Pipe):
        return client_pid(conn), None
    pid, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
    return pid, uid


def listen(path):
    """Un servidor con accept(espera) → conexión o None, y close()."""
    return PipeServer(path) if sistema.WINDOWS else SocketServer(path)


def connect(path, timeout=2):
    if sistema.WINDOWS:
        return pipe_connect(path, timeout)
    conn = sistema.local_socket()
    try:
        conn.settimeout(timeout)
        conn.connect(str(path))
    except OSError:
        conn.close()
        raise
    return conn


class SocketServer:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path.parent, 0o700)
        path.unlink(missing_ok=True)   # el cerrojo garantiza que no es de otra instancia viva
        self.server = sistema.local_socket()
        try:
            self.server.bind(str(path))
            os.chmod(path, 0o600)
            self.server.listen(8)
        except OSError:
            self.server.close()
            raise

    def accept(self, wait):
        ready, _, _ = select.select([self.server], [], [], wait)
        if not ready:
            return None
        try:
            return self.server.accept()[0]
        except OSError:
            return None

    def close(self):
        self.server.close()
        self.path.unlink(missing_ok=True)


# --- Tuberías con nombre (Windows) --------------------------------------------------------

def pipe_name(path):
    """Una por carpeta de datos, que es de cada usuario."""
    return r"\\.\pipe\torvis-" + hashlib.sha256(os.path.normcase(os.path.abspath(path)).encode()).hexdigest()[:32]


class Writer:
    """Escribe en su propio hilo: quien no lee no puede dejar parado a Torvis."""

    def __init__(self, write, finish):
        self.write, self.finish = write, finish
        self.queue = queue.Queue(PENDING)
        self.broken = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while (data := self.queue.get()) is not None:
            if not self.broken:
                try:
                    self.write(data)
                except (OSError, ValueError):
                    self.broken = True
        with contextlib.suppress(OSError):
            self.finish()

    def put(self, data):
        if self.broken:
            raise BrokenPipeError("El otro lado cerró el canal.")
        try:
            self.queue.put_nowait(bytes(data))
        except queue.Full:
            self.broken = True
            raise BrokenPipeError("El otro lado no lee.") from None

    def close(self):
        """Tras mandar lo pendiente. Si está atascado, lo suelta el fin del proceso."""
        with contextlib.suppress(queue.Full):
            self.queue.put_nowait(None)


class Pipe:
    """Una conexión de multiprocessing con lo que events.py usa de un socket."""

    def __init__(self, connection):
        self.connection = connection
        self.timeout = None
        self.pending = b""
        self.writer = Writer(connection.send_bytes, connection.close)

    def settimeout(self, seconds):
        self.timeout = seconds

    def sendall(self, data):
        self.writer.put(data)

    def recv(self, size):
        if not self.pending:
            if not self.connection.poll(self.timeout):
                raise TimeoutError("El otro lado no contesta.")
            try:
                self.pending = self.connection.recv_bytes()
            except EOFError:
                return b""
        data, self.pending = self.pending[:size], self.pending[size:]
        return data

    def close(self):
        self.writer.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class PipeServer:
    """Falla si ya existe una tubería con ese nombre: nadie puede ponerse antes."""

    def __init__(self, path):
        from multiprocessing.connection import Listener
        self.name = pipe_name(path)
        self.listener = Listener(self.name, "AF_PIPE")
        self.waiting = queue.Queue()
        self.closing = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.closing:
            try:
                connection = self.listener.accept()
            except (OSError, EOFError):
                if self.closing:
                    return
                continue        # quien llamaba colgó antes de tiempo
            self.waiting.put(connection)

    def accept(self, wait):
        try:
            return Pipe(self.waiting.get(timeout=wait))
        except queue.Empty:
            return None

    def close(self):
        self.closing = True
        # Despierta a accept(), que no se puede interrumpir de otro modo.
        with contextlib.suppress(OSError):
            from multiprocessing.connection import Client
            Client(self.name, "AF_PIPE").close()
        self.listener.close()


def client_pid(conn):
    """El PID de quien está al otro lado de una tubería de Windows, o None.
    Para comprobar quién llama; el resto de canal no lo usa para decidir."""
    if not isinstance(conn, Pipe) or not sistema.WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetNamedPipeClientProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    pid = wintypes.ULONG()
    if kernel.GetNamedPipeClientProcessId(conn.connection.fileno(), ctypes.byref(pid)):
        return pid.value
    return None


def pipe_connect(path, timeout):
    from multiprocessing.connection import Client
    conn = Pipe(Client(pipe_name(path), "AF_PIPE"))
    conn.settimeout(timeout)
    return conn


# --- El canal privado de la ventana ---------------------------------------------------------

class Subscriber:
    """Los eventos que Torvis manda a su ventana."""

    def __init__(self, writer):
        self.writer = writer

    def sendall(self, data):
        self.writer.put(data)

    def close(self):
        pass        # la tubería se cierra con la ventana


def serve_window(source, sink, answer, subscribe):
    """Atiende a la ventana en otro hilo hasta que se cierre. source y sink son
    los extremos de Torvis; answer(petición) contesta y subscribe(destino) la
    apunta a los eventos."""
    def write(data):
        sink.write(data)
        sink.flush()
    writer = Writer(write, sink.close)

    def run():
        while True:
            try:
                line = source.readline(MAX_LINE + 1)
            except (OSError, ValueError):
                break
            if not line or len(line) > MAX_LINE:
                break
            try:
                request = json.loads(line)
            except ValueError:
                continue
            if not isinstance(request, dict):
                continue
            try:
                if request.get("cmd") == "subscribe":
                    subscribe(Subscriber(writer))
                else:
                    threading.Thread(target=reply, args=(request,), daemon=True).start()
            except OSError:
                break
        writer.close()

    def reply(request):
        text = json.dumps({"respuesta": request.get("n"), **answer(request)}, ensure_ascii=False)
        with contextlib.suppress(OSError):
            writer.put((text + "\n").encode())
    threading.Thread(target=run, daemon=True).start()


class Window:
    """El otro extremo, dentro de la ventana: lo mismo que events.request y
    events.subscribe, por su entrada y salida estándar."""

    def __init__(self, source, sink):
        self.source, self.sink = source, sink
        self.lock = threading.Lock()
        self.count, self.waiting, self.closed = 0, {}, False

    @classmethod
    def standard(cls):
        """Se queda con la entrada y la salida: lo que alguien imprima, a la nada."""
        source, sink = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
        null = os.open(os.devnull, os.O_RDWR)
        os.dup2(null, 0)
        os.dup2(null, 1)
        sys.stdin, sys.stdout = open(0, encoding="utf-8", closefd=False), open(1, "w", encoding="utf-8", closefd=False)
        return cls(source, sink)

    def _send(self, message):
        with self.lock:
            self.sink.write((json.dumps(message) + "\n").encode())
            self.sink.flush()

    def request(self, payload, path=None, timeout=10):
        done, holder = threading.Event(), {}
        with self.lock:
            if self.closed:
                raise ConnectionError("Torvis cerró el canal.")
            self.count += 1
            number = self.count
            self.waiting[number] = done, holder
        try:
            self._send({**payload, "n": number})
            if not done.wait(timeout):
                raise TimeoutError("Torvis no contesta.")
        finally:
            with self.lock:
                self.waiting.pop(number, None)
        if "reply" not in holder:
            raise ConnectionError("Torvis cerró el canal.")
        return holder["reply"]

    def subscribe(self, write, path=None):
        """Lee hasta que Torvis se cierre. Sin esto en marcha, request no recibe nada."""
        try:
            self._send({"cmd": "subscribe"})
            for line in self.source:
                if not line.strip():
                    continue
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if "respuesta" in message:
                    done, holder = self.waiting.get(message.pop("respuesta"), (None, None))
                    if done:
                        holder["reply"] = message
                        done.set()
                else:
                    write(line.decode("utf-8", errors="replace"))
        finally:
            with self.lock:
                self.closed = True
                left = list(self.waiting.values())
            for done, _ in left:
                done.set()

    def credentials(self):
        """El entorno de una orden de la ventana, con su pase."""
        reply = self.request({"cmd": "pase"})
        return {**os.environ, sistema.PASS_VARIABLE: reply.get("pase") or ""}
