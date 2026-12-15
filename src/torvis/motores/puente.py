"""El conector que Antigravity arranca para llegar a las herramientas de Torvis:
solo pasa las líneas entre su entrada y salida y el socket de antigravity.Server.
No decide ni ejecuta nada. Corre con «python -I»: solo la biblioteca estándar."""
import os
import socket
import sys
import threading


def copy(read, write):
    while data := read(65536):
        write(data)


def main(address):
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
