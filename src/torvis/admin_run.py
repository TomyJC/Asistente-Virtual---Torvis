"""Lo que corre dentro de la terminal de administrador.

    python -m torvis.admin_run <id>

Muestra el motivo y la orden exacta, la ejecuta con sudo (que pide la
contraseña en esta terminal; Torvis nunca la ve) y guarda la salida y el
código de salida para que Torvis compruebe el resultado. Solo biblioteca
estándar.
"""
import json
import os
import shlex
import sys
import time

from . import admin

CLOSE_AFTER = 2   # segundos que se ve «Listo» antes de cerrar


def main(argv=None, spawn=None, wait_key=input, sleep=time.sleep, out=None):
    argv = sys.argv[1:] if argv is None else argv
    out = out or sys.stdout
    if spawn is None:
        import pty  # solo Unix; en Windows, admin_run no se usa
        spawn = pty.spawn
    directory = admin.jobs_dir()
    try:
        job = admin.read_job(argv[0] if argv else "", directory)
    except (admin.AdminError, OSError, ValueError):
        print("Torvis: no encuentro esta tarea. Puedes cerrar la ventana.", file=out)
        wait_key()
        return 2
    job_id = argv[0]
    (directory / f"{job_id}.pid").write_text(str(os.getpid()), encoding="utf-8")
    command = job["comando"]
    print("Torvis necesita permisos de administrador.\n", file=out)
    if job.get("motivo"):
        print(f"Para qué: {job['motivo']}", file=out)
    if job.get("nivel") == "aviso" and job.get("aviso"):
        print(f"Ojo: {job['aviso']}", file=out)
    print(f"Orden:    {shlex.join(command)}\n", file=out)
    print("Escribe tu contraseña para continuar, o cierra esta ventana para cancelar.\n", file=out)
    out.flush()
    log_path = directory / f"{job_id}.log"
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as log:
        def copy(master):
            data = os.read(master, 4096)
            log.write(data)
            log.flush()
            return data
        # -k: pide la contraseña aunque haya una sesión de sudo abierta, para
        # que cada orden de Torvis pase por ti. «--»: nada de la orden se toma
        # por una opción de sudo.
        status = spawn([admin.SUDO, "-k", "--", *command], copy)
    code = os.waitstatus_to_exitcode(status) if status is not None else 1
    result = directory / f"{job_id}.resultado"
    result.write_text(json.dumps({"codigo": code, "fin": time.time()}), encoding="utf-8")
    if code == 0:
        print(f"\nListo. Esta ventana se cierra en {CLOSE_AFTER} segundos.", file=out)
        out.flush()
        sleep(CLOSE_AFTER)
    else:
        print(f"\nNo salió bien (código {code}). Torvis ya lo sabe. Pulsa Enter para cerrar.", file=out)
        out.flush()
        try:
            wait_key()
        except EOFError:
            pass
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
