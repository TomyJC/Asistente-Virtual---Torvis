"""Niveles de las órdenes de administrador (ejecutar_como_admin)."""
import unittest

from torvis import sistema
from torvis.policy import ADMIN_CRITICAL, ADMIN_FORBIDDEN, ADMIN_NORMAL, ADMIN_WARN, admin_level


def level(*command):
    return admin_level(list(command))[0]


@unittest.skipIf(sistema.WINDOWS, "Órdenes de Linux: las de Windows están en AdminLevelWindowsTests")
class AdminLevelTests(unittest.TestCase):
    def test_everyday_tasks_only_need_the_password(self):
        for command in (
            ["pacman", "-S", "--needed", "discord"],
            ["/usr/bin/pacman", "-Syu"],
            ["pacman", "-Rns", "discord"],
            ["systemctl", "restart", "bluetooth"],
            ["systemctl", "enable", "--now", "cups"],
            ["chmod", "+x", "/home/ana/Juegos/lanzador.sh"],
            ["chown", "-R", "ana:ana", "/home/ana/Juegos"],
            ["modprobe", "v4l2loopback"],
            ["flatpak", "install", "-y", "flathub", "com.discordapp.Discord"],
            ["sysctl", "kernel.yama.ptrace_scope"],   # solo leer
            ["ufw", "allow", "22"],
        ):
            with self.subTest(command=command):
                self.assertEqual(admin_level(command), (ADMIN_NORMAL, ""))

    def test_the_megaman_case_warns_and_explains(self):
        """La orden real del 27 de noviembre de 2026 para leer la memoria del juego."""
        result, reason = admin_level(["sysctl", "kernel.yama.ptrace_scope=0"])
        self.assertEqual(result, ADMIN_WARN)
        self.assertIn("memoria de otros", reason)
        self.assertIn("reinicies", reason)
        self.assertEqual(level("sysctl", "-w", "kernel.yama.ptrace_scope=0"), ADMIN_WARN)

    def test_lowering_security_or_touching_the_system_warns(self):
        for command in (
            ["sysctl", "vm.swappiness=10"],
            ["ufw", "disable"],
            ["systemctl", "--now", "disable", "ufw"],
            ["systemctl", "stop", "firewalld.service"],
            ["iptables", "-F"],
            ["setenforce", "0"],
            ["chmod", "777", "/etc/hosts"],
            ["chown", "ana", "/usr/local/bin/juego"],
            ["tee", "/etc/modprobe.d/joystick.conf"],
            ["rm", "/usr/local/bin/viejo"],
            ["systemctl", "reboot"],
            ["pacman", "-Rdd", "glibc"],
            ["pacman", "-U", "https://ejemplo.org/paquete.pkg.tar.zst"],
            ["mkinitcpio", "-P"],
            ["chmod", "-R", "777", "/home/ana"],
            ["programa-raro", "--hacer-algo"],   # desconocido: aviso, no prohibido
        ):
            with self.subTest(command=command):
                self.assertEqual(level(*command), ADMIN_WARN)

    def test_destroying_the_system_is_forbidden(self):
        for command in (
            ["rm", "-rf", "/"],
            ["rm", "-rf", "--no-preserve-root", "/"],
            ["rm", "-rf", "/usr"],
            ["rm", "-rf", "/etc/"],
            ["rm", "-rf", "/usr/../etc"],
            ["rm", "-rf", "/home/ana"],
            ["chmod", "-R", "777", "/"],
            ["chown", "-R", "ana", "/usr"],
            ["mv", "/etc", "/tmp/etc"],
            ["shred", "-u", "/"],
        ):
            with self.subTest(command=command):
                self.assertEqual(level(*command), ADMIN_FORBIDDEN)

    def test_disks_boot_and_accounts_need_a_click(self):
        """Decisión del dueño (27 de diciembre de 2026): si lo pide, se hace, con su clic."""
        for command in (
            ["mkfs.ext4", "/dev/sda1"],
            ["dd", "if=imagen.iso", "of=/dev/sdb"],
            ["fdisk", "/dev/nvme0n1"],
            ["parted", "/dev/sda", "mkpart", "primary", "ext4", "1MiB", "100%"],
            ["wipefs", "-a", "/dev/sda"],
            ["passwd", "ana"],
            ["usermod", "-aG", "wheel", "intruso"],
            ["visudo"],
            ["tee", "-a", "/etc/sudoers"],
            ["cp", "x", "/etc/sudoers.d/torvis"],
            ["cat", "/etc/shadow"],
            ["grub-install", "/dev/sda"],
            ["efibootmgr", "-b", "0001", "-B"],
        ):
            with self.subTest(command=command):
                result, why = admin_level(command)
                self.assertEqual(result, ADMIN_CRITICAL)
                self.assertIn("clic", why)

    def test_deleting_as_administrator_is_asked(self):
        for command in (["rm", "/var/tmp/viejo"], ["rm", "-r", "/srv/copia/2019"], ["rmdir", "/mnt/usb/vacia"]):
            with self.subTest(command=command):
                self.assertEqual(level(*command), ADMIN_WARN)

    def test_commands_that_hide_other_commands_are_forbidden(self):
        for command in (
            ["bash", "-c", "pacman -S discord"],
            ["sh", "-c", "rm -rf /"],
            ["/usr/bin/env", "rm", "-rf", "/"],
            ["sudo", "pacman", "-S", "x"],
            ["xargs", "rm"],
            ["python3.13", "-c", "import os"],
            ["find", "/", "-delete"],
            ["awk", "BEGIN{system(\"rm -rf /\")}"],
            ["FOO=bar", "pacman", "-S", "x"],
            ["pac man"],
        ):
            with self.subTest(command=command):
                self.assertEqual(level(*command), ADMIN_FORBIDDEN)

    def test_malformed_orders_are_forbidden(self):
        for command in ([], "pacman -S discord", [""], ["pacman", 3], ["pacman", "-S", "a\0b"], None):
            with self.subTest(command=command):
                self.assertEqual(admin_level(command)[0], ADMIN_FORBIDDEN)

    def test_every_critical_answer_says_what_is_at_stake(self):
        result, reason = admin_level(["mkfs.ext4", "/dev/sda1"])
        self.assertEqual(result, ADMIN_CRITICAL)
        self.assertIn("Formatea", reason)
        self.assertIn("borra todo", reason)


if __name__ == "__main__":
    unittest.main()


WINGET = ["--exact", "--source", "winget"]


@unittest.skipUnless(sistema.WINDOWS, "Órdenes de Windows")
class AdminLevelWindowsTests(unittest.TestCase):
    def test_everyday_installs_only_need_the_password(self):
        for command in (["winget", "install", "--id", "Discord.Discord", *WINGET],
                        ["choco", "install", "vlc"], ["sc", "query", "Spooler"]):
            self.assertEqual(level(*command), ADMIN_NORMAL, command)

    def test_hiding_other_commands_is_forbidden(self):
        for command in (["cmd", "/c", "dir"], ["powershell", "-c", "Remove-Item C:\\x"],
                        ["wscript", "x.vbs"], ["wsl", "rm", "-rf", "/"]):
            self.assertEqual(level(*command), ADMIN_FORBIDDEN, command)

    def test_destroying_the_system_is_forbidden(self):
        for command in (["rd", "/s", "/q", "C:\\Windows"], ["rd", "/s", "/q", "C:\\Program Files"]):
            self.assertEqual(level(*command), ADMIN_FORBIDDEN, command)

    def test_disks_boot_and_accounts_need_a_click(self):
        for command in (["format", "D:"], ["diskpart"], ["bcdedit", "/set", "x"], ["bootrec", "/fixmbr"],
                        ["net", "user", "nuevo", "x", "/add"], ["net", "localgroup", "Administradores", "x", "/add"],
                        ["vssadmin", "delete", "shadows", "/all"]):
            result, why = admin_level(list(command))
            self.assertEqual(result, ADMIN_CRITICAL, command)
            self.assertIn("clic", why)

    def test_lowering_security_touching_the_system_or_deleting_warns(self):
        for command in (["sc", "stop", "WinDefend"], ["sc", "config", "mpssvc", "start=disabled"],
                        ["netsh", "advfirewall", "set", "allprofiles", "state", "off"],
                        ["del", "C:\\Windows\\System32\\drivers\\x.sys"],
                        ["rd", "/s", "/q", "C:\\Users\\ana\\Juegos\\viejo"]):
            self.assertEqual(level(*command), ADMIN_WARN, command)

    def test_every_forbidden_answer_says_why(self):
        for command in (["cmd", "/c", "dir"], ["format", "D:"], ["net", "user", "x", "/add"]):
            _, why = admin_level(list(command))
            self.assertTrue(why and why.endswith("."), command)


class WingetTests(unittest.TestCase):
    """winget, solo de una forma (policy.winget_problem). Texto puro: también se prueba en Linux."""

    def test_install_upgrade_and_uninstall_by_exact_id(self):
        from torvis.policy import winget_problem
        for command in (
            ["winget", "install", "--id", "Mozilla.Firefox", "--exact", "--source", "winget"],
            ["winget", "upgrade", "--id", "Mozilla.Firefox", "-e", "-s", "winget"],
            ["winget", "uninstall", "--id", "Mozilla.Firefox", "--exact", "--source", "winget"],
            ["winget", "install", "--id", "Git.Git", "-e", "--source", "winget", "--silent",
             "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"],
            ["winget", "install", "--id", "Python.Python.3.13", "-e", "-s", "winget", "--scope", "user"],
            ["winget", "install", "--id", "Microsoft.VisualStudioCode", "-e", "-s", "winget", "--version", "1.96.2"],
            ["winget.exe", "install", "--id", "7zip.7zip", "--exact", "--source", "winget"],
        ):
            with self.subTest(command=command):
                self.assertIsNone(winget_problem(command))

    def test_everything_else_is_refused(self):
        from torvis.policy import winget_problem
        base = ["--id", "Mozilla.Firefox", "--exact", "--source", "winget"]
        for command in (
            ["winget", "install", *base, "--override", "/S /D=C:\\x"],
            ["winget", "install", *base, "--custom", "/quiet"],
            ["winget", "install", "--manifest", "C:\\Users\\ana\\x.yaml"],
            ["winget", "install", "-m", "x.yaml", "--exact", "--source", "winget"],
            ["winget", "install", "--id", "Mozilla.Firefox", "--exact", "--source", "msstore"],
            ["winget", "install", "--id", "Mozilla.Firefox", "--exact", "-s", "mi-fuente"],
            ["winget", "install", "--id", "Mozilla.Firefox", "--exact"],
            ["winget", "install", "--id", "Mozilla.Firefox", "--source", "winget"],
            ["winget", "install", "Firefox", "--exact", "--source", "winget"],
            ["winget", "install", "--name", "Firefox", "--exact", "--source", "winget"],
            ["winget", "install", "--id", "Mozilla.Firefox;calc", "--exact", "--source", "winget"],
            ["winget", "install", "--id", "-x", "--exact", "--source", "winget"],
            ["winget", "install", "--id", "A", "--id", "B", "--exact", "--source", "winget"],
            ["winget", "upgrade", "--all", "--exact", "--source", "winget"],
            ["winget", "upgrade", "--id", "Mozilla.Firefox", "--exact", "--source", "winget", "--version", "1"],
            ["winget", "install", *base, "--scope", "todo"],
            ["winget", "install", *base, "--location", "C:\\x"],
            ["winget", "install", *base, "--ignore-security-hash"],
            ["winget", "install", *base, "--force"],
            ["winget", "source", "add", "--name", "x", "--arg", "https://malo"],
            ["winget", "settings", "--enable", "LocalManifestFiles"],
            ["winget", "import", "-i", "lista.json"],
            ["winget", "list"],
            ["winget"],
            ["C:\\Users\\ana\\winget.exe", *["install"], *base],
            ["./winget", "install", *base],
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(winget_problem(command))
