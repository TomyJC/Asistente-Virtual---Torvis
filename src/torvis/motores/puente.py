"""El conector que Antigravity arranca para llegar a las herramientas de Torvis:
solo pasa las líneas entre su entrada y salida y el socket (o la tubería de
Windows) de antigravity.Server. No decide ni ejecuta nada. Corre con
«python -I»: solo la biblioteca estándar."""
import os
import socket
import sys
import threading


def copy(read, write):
    while data := read(65536):
        write(data)


class PipeLink:
    """La tubería de Windows con la misma forma que el socket que se usa aquí."""

    def __init__(self, name):
        from multiprocessing.connection import Client
        self.connection, self.pending = Client(name, "AF_PIPE"), b""

    def sendall(self, data):
        self.connection.send_bytes(data)

    def recv(self, size):
        if not self.pending:
            try:
                self.pending = self.connection.recv_bytes()
            except EOFError:
                return b""
        data, self.pending = self.pending[:size], self.pending[size:]
        return data


def main(address):
    if os.name == "nt":
        link = PipeLink(address)
    else:
        link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        link.connect(address)

    def out(data):
        while data:
            data = data[os.write(1, data):]

    def inward():
        try:
            copy(link.recv, out)
        except OSError:
            pass
        os._exit(0)      # Torvis cerró: no queda nada que hacer
    threading.Thread(target=inward, daemon=True).start()
    copy(lambda size: os.read(0, size), link.sendall)


if __name__ == "__main__":
    main(sys.argv[1])
