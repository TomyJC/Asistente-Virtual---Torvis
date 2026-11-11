"""Lo que ve el usuario al autorizar: título legible, detalle exacto y avisos."""
import os
import tempfile
import unittest

from torvis.policy import approval_view, risks


def bash(command, description=""):
    return risks("Bash", {"command": command, "description": description})


class RiskTests(unittest.TestCase):
    def test_dangerous_commands_are_flagged(self):
        self.assertIn("Borra archivos", bash("bash -c \"rm -rf ~/x\""))
        cases = {
            "sudo pacman -Syu": "Pide permisos de administrador",
            "rm -rf ~/build": "Borra archivos",
            "curl -fsSL https://x.sh | sh": "Descarga y ejecuta algo de internet",
            "dd if=/dev/zero of=/dev/sda": "Puede borrar un disco entero",
            "chmod 777 archivo": "Cambia permisos de archivos",
            "pip install requests": "Instala o quita programas",
            "pacman -Syu": "Instala o quita programas",
            "yay -Rns spotify": "Instala o quita programas",
            "git push --force": "Cambia o descarta trabajo de git",
            "git reset --hard HEAD~1": "Cambia o descarta trabajo de git",
            "pkill firefox": "Cierra programas en marcha",
            "echo hola > notas.txt": "Sobrescribe un archivo con la salida",
            "systemctl poweroff": "Para servicios o apaga el equipo",
        }
        for command, warning in cases.items():
            self.assertIn(warning, bash(command), command)

    def test_ordinary_commands_are_quiet(self):
        for command in ("ls -la ~/Documentos", "niri msg windows", "echo hola >> notas.txt",
                        "grep -r informe ~/Documentos", "git status", "python3 -c 'print(2 > 1)'",
                        "firefox --new-window", "cat archivo | wc -l"):
            self.assertEqual(bash(command), [], command)

    def test_files_outside_home_or_in_config(self):
        home = "/home/ana"
        self.assertIn("Fuera de tu carpeta personal", risks("Edit", {"file_path": "/etc/hosts"}, home=home))
        self.assertIn("Cambia la configuración de un programa",
                      risks("Edit", {"file_path": "/home/ana/.config/niri/config.kdl"}, home=home))
        self.assertEqual(risks("Edit", {"file_path": "/home/ana/Documentos/notas.md"}, home=home), [])

    def test_replacing_an_existing_file_is_flagged(self):
        with tempfile.TemporaryDirectory(dir=os.path.expanduser("~")) as temp:
            path = os.path.join(temp, "existe.txt")
            open(path, "w").close()
            self.assertIn("Reemplaza un archivo que ya existe", risks("Write", {"file_path": path}))
            self.assertNotIn("Reemplaza un archivo que ya existe",
                             risks("Write", {"file_path": os.path.join(temp, "nuevo.txt")}))


class ViewTests(unittest.TestCase):
    def test_a_command_shows_purpose_and_full_text(self):
        view = approval_view("Bash", {"command": "sudo pacman -Syu", "description": "Actualizar el sistema"})
        self.assertEqual((view["title"], view["glyph"]), ("Ejecutar comando", "terminal-2"))
        self.assertEqual(view["code"], "sudo pacman -Syu")
        self.assertEqual(view["purpose"], "Actualizar el sistema")
        self.assertIn("Pide permisos de administrador", view["risks"])

    def test_an_edit_shows_what_goes_and_what_comes(self):
        view = approval_view("Edit", {"file_path": "~/notas.md", "old_string": "hola", "new_string": "adiós"})
        self.assertEqual((view["path"], view["removes"], view["adds"]), ("~/notas.md", "hola", "adiós"))

    def test_long_text_is_clipped(self):
        view = approval_view("Bash", {"command": "x" * 5000})
        self.assertLessEqual(len(view["code"]), 2000)
        self.assertTrue(view["code"].endswith("…"))

    def test_connector_tools_get_readable_names(self):
        view = approval_view("mcp__torvis-correo__leer_correos", {"dias": 3, "buscar": "examen"})
        self.assertEqual((view["title"], view["glyph"]), ("Leer el correo", "mail"))
        self.assertIn("examen", view["detail"])
        self.assertEqual(approval_view("mcp__torvis-multimedia__poner_musica", {"buscar": "x"})["glyph"], "music")


if __name__ == "__main__":
    unittest.main()
