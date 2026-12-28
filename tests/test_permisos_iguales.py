"""Linux y Windows aprueban igual (decisión del dueño, 27 de diciembre de 2026):
casi sin preguntas, borrar para siempre se pregunta, lo crítico solo con un clic
y lo peligroso que nadie pide de verdad no se hace."""
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import app, events, hook, policy, sistema
from torvis.policy import ADMIN_TOOL

# La misma intención en cada sistema, con sus órdenes.
CASES = {
    "instalar": {False: ["pacman", "-S", "--needed", "discord"],
                 True: ["winget", "install", "--id", "Discord.Discord", "--exact", "--source", "winget"]},
    "quitar": {False: ["pacman", "-Rns", "discord"],
               True: ["winget", "uninstall", "--id", "Discord.Discord", "--exact", "--source", "winget"]},
    "cortafuegos": {False: ["ufw", "disable"], True: ["netsh", "advfirewall", "set", "allprofiles", "state", "off"]},
    "borrar": {False: ["rm", "-r", "/var/tmp/viejo"], True: ["del", r"C:\Users\ana\Juegos\viejo.txt"]},
    "particiones": {False: ["parted", "/dev/sdb", "mklabel", "gpt"], True: ["diskpart"]},
    "formatear": {False: ["mkfs.ext4", "/dev/sdb1"], True: ["format", "E:", "/FS:NTFS"]},
    "arranque": {False: ["efibootmgr", "-o", "0001,0002"], True: ["bcdedit", "/set", "{current}", "x"]},
    "cuentas": {False: ["useradd", "-m", "invitado"], True: ["net", "user", "invitado", "x", "/add"]},
    "todo_el_sistema": {False: ["rm", "-rf", "/usr"], True: ["rd", "/s", "/q", r"C:\Windows"]},
    "escondida": {False: ["bash", "-c", "pacman -S x"], True: ["cmd", "/c", "dir"]},
}
EXPECTED = {
    "instalar": (hook.ALLOW, None), "quitar": (hook.ALLOW, None),
    "cortafuegos": (hook.ASK, None), "borrar": (hook.ASK, None),
    "particiones": (hook.ASK, hook.ALWAYS), "formatear": (hook.ASK, hook.ALWAYS),
    "arranque": (hook.ASK, hook.ALWAYS), "cuentas": (hook.ASK, hook.ALWAYS),
    "todo_el_sistema": (hook.DENY, None), "escondida": (hook.DENY, None),
}


class SameDecisionTests(unittest.TestCase):
    def decide(self, windows, tool, data, mode):
        with patch.object(sistema, "WINDOWS", windows):
            return hook.decide(tool, data, mode)

    def test_admin_orders_are_decided_the_same_on_both(self):
        for name, commands in CASES.items():
            for windows, command in commands.items():
                for mode in ("manual", "auto"):
                    with self.subTest(name=name, windows=windows, mode=mode):
                        decision, reason = self.decide(windows, ADMIN_TOOL, {"comando": command}, mode)
                        want, want_reason = EXPECTED[name]
                        self.assertEqual(decision, want)
                        if want_reason:
                            self.assertEqual(reason, want_reason)

    def test_the_critical_ones_say_what_is_lost_and_how_to_confirm(self):
        for name in ("particiones", "formatear"):
            for windows, command in CASES[name].items():
                with patch.object(sistema, "WINDOWS", windows):
                    _, detail = policy.describe(ADMIN_TOOL, {"comando": command})
                    self.assertIn("borra", detail, command)
                    self.assertIn("clic", detail, command)
                    self.assertTrue(policy.critical(ADMIN_TOOL, {"comando": command}))
                    self.assertFalse(policy.critical(ADMIN_TOOL, {"comando": CASES["instalar"][windows]}))

    def test_asking_for_administrator_from_bash_is_refused_on_both(self):
        for windows, command in ((False, "sudo pacman -S x"), (True, "gsudo winget install x"),
                                 (True, "sudo ls"), (True, "runas /user:admin cmd")):
            for mode in ("manual", "auto"):
                with self.subTest(command=command, mode=mode):
                    self.assertEqual(self.decide(windows, "Bash", {"command": command}, mode)[0], hook.DENY)

    def test_deleting_for_good_is_asked_even_in_auto_mode(self):
        for windows in (False, True):
            for command in ("rm -rf ~/Descargas/viejo", "find . -name '*.tmp' -delete", "ls && rm a.txt",
                            "gio trash --empty", "cmd /c del notas.txt", "powershell -c Remove-Item x.txt",
                            "git clean -fdx"):
                with self.subTest(windows=windows, command=command):
                    self.assertEqual(self.decide(windows, "Bash", {"command": command}, "auto")[0], hook.ASK)

    def test_the_trash_does_not_ask(self):
        for windows in (False, True):
            for command in ("gio trash notas.txt", "trash-put a.txt b.txt", "gio trash Documentos/viejo"):
                with self.subTest(windows=windows, command=command):
                    self.assertEqual(self.decide(windows, "Bash", {"command": command}, "manual")[0], hook.ALLOW)


class DeleteWordsTests(unittest.TestCase):
    def test_deletions_are_seen(self):
        for command in ("rm x", "/bin/rm x", "ls | xargs rm", "rmdir vacia", "unlink x", "shred -u x",
                        "find . -delete", "trash-empty", "gio trash --empty", "del x", "RD /S x", "(cd a; rm b)",
                        "Remove-Item x", "git clean -f"):
            with self.subTest(command=command):
                self.assertTrue(policy.deletes(command))

    def test_the_same_words_in_a_text_are_not_deletions(self):
        for command in ("echo del día", "grep -r 'rm' .", "ls -la", "cat informe-del-mes.txt", "git status",
                        "notify-send \"Borra el rd\"", "python -c 'print(1)'"):
            with self.subTest(command=command):
                self.assertFalse(policy.deletes(command))

    def test_only_plain_trash_orders_skip_the_question(self):
        for command in ("gio trash a.txt", "trash-put a b", "trash x"):
            self.assertTrue(policy.to_trash(command), command)
        for command in ("gio trash --empty", "gio trash -f a", "gio trash a; rm b", "trash $(ls)", "trash `ls`",
                        "trash a | sh", "gio trash", "trash *", "trash-put ../../a && x"):
            self.assertFalse(policy.to_trash(command), command)


class ClickOnlyTests(unittest.TestCase):
    """Lo crítico no se aprueba por voz ni en el modo sin preguntas: solo con un clic en la ventana."""

    def command(self):
        return CASES["particiones"][sistema.WINDOWS]

    def test_never_asking_does_not_cover_the_critical(self):
        from torvis.agent import Agent
        with tempfile.TemporaryDirectory() as temp:
            agent = Agent("claude", Path(temp), Path(temp) / "estado", recall=False, never_ask=True)
            asked = []
            approve = lambda tool, data: asked.append(tool) or False   # noqa: E731
            self.assertTrue(agent.authorize({"tool": "Bash", "input": {"command": "rm x"}}, approve, set()))
            self.assertFalse(agent.authorize({"tool": ADMIN_TOOL, "input": {"comando": self.command()}},
                                             approve, set()))
            self.assertEqual(asked, [ADMIN_TOOL])

    def fake(self, bus):
        said, shown = [], []
        torvis = types.SimpleNamespace(bus=bus, say=said.append, out=shown.append, set_state=lambda s: None,
                                       interrupt=threading.Event(), approval_cut=False)
        return torvis, said, shown

    def test_the_voice_is_not_heard_for_the_critical(self):
        with tempfile.TemporaryDirectory() as temp:
            torvis = types.SimpleNamespace(narrator=None, summary=lambda tool, data: "Particiones",
                                           agent=types.SimpleNamespace(state_dir=Path(temp)), out=lambda t: None,
                                           verbose=False, text_approvals=False,
                                           approve_by_click=lambda tool, summary, data: "clic")
            # Sin «ears»: si intentara oír un «sí», fallaría.
            self.assertEqual(app.Assistant.approve(torvis, ADMIN_TOOL, {"comando": self.command()}), "clic")

    def test_a_click_in_the_window_answers(self):
        for answer in (True, False):
            request = events.Approval(ADMIN_TOOL, "Particiones")
            bus = types.SimpleNamespace(request_approval=lambda *a, request=request: request,
                                        finish_approval=lambda r, d: None)
            torvis, said, _ = self.fake(bus)
            threading.Timer(0.05, lambda request=request, answer=answer: request.resolve(answer)).start()
            self.assertIs(app.Assistant.approve_by_click(torvis, ADMIN_TOOL, "Particiones", {"comando": ["diskpart"]}),
                          answer)
            self.assertIn("clic en la ventana", said[0])

    def test_without_the_window_or_a_click_it_is_a_no(self):
        torvis, said, _ = self.fake(types.SimpleNamespace(request_approval=lambda *a: None))
        self.assertFalse(app.Assistant.approve_by_click(torvis, ADMIN_TOOL, "Particiones", {"comando": ["diskpart"]}))
        self.assertIn("No lo hice", said[0])
        request = events.Approval(ADMIN_TOOL, "Particiones")
        ticks = iter(range(0, 1000, 60))
        torvis, _, shown = self.fake(types.SimpleNamespace(request_approval=lambda *a: request,
                                                           finish_approval=lambda r, d: None))
        self.assertFalse(app.Assistant.approve_by_click(torvis, ADMIN_TOOL, "Particiones", {"comando": ["diskpart"]},
                                                     timeout=120, clock=lambda: next(ticks)))
        self.assertIn("Sin clic a tiempo", shown[-1])


if __name__ == "__main__":
    unittest.main()
