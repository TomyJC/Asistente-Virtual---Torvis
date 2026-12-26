"""Activación por palabra clave, confirmaciones y política de modo manual."""
import unittest

from torvis import policy, sistema
from torvis.policy import TOOLS, automatic, confirmation, describe, extract_command, reset_requested


class PolicyTests(unittest.TestCase):
    def test_activation(self):
        self.assertEqual(extract_command("Hola Torvis, abre Zen"), "abre Zen")
        self.assertIsNone(extract_command("estoy hablando de Torvis"))

    def test_confirmation_is_exact(self):
        for text in ("Confirmo.", "Sí, confirmo", "Torvis, confirmo", "Sí.", "Adelante", "Sí, hazlo"):
            self.assertIs(confirmation(text), True)
        for text in ("no confirmo", "Cancelar.", "No"):
            self.assertIs(confirmation(text), False)
        for text in ("si no sé", "tal vez confirmo", "no sé si confirmo", ""):
            self.assertIsNone(confirmation(text))

    def test_the_name_before_the_answer_does_not_count(self):
        """Lo que dijo el usuario en la prueba real: «Torvis, si hazlo» y «Torvis sí»."""
        for text in ("Torvis, si hazlo.", "Torvis sí.", "Torbis, dale", "Torvis, sí, por favor"):
            self.assertIs(confirmation(text), True, text)
        for text in ("Torvis, no.", "Torvis, no lo hagas", "Torvis cancelar"):
            self.assertIs(confirmation(text), False, text)
        for text in ("Torvis, sí pero luego", "Torvis", "Torvis, abre el navegador"):
            self.assertIsNone(confirmation(text), text)

    def test_a_no_is_understood_with_more_words(self):
        """En la prueba real, «¡No, déjalo!» acababa en «No entendí»."""
        for text in ("¡No, déjalo!", "No, mejor después", "mejor no", "Olvídalo", "Torvis, no, espera"):
            self.assertIs(confirmation(text), False, text)
        for text in ("no importa, hazlo", "no hay problema", "no sé", "no, sí, hazlo", "Noel", "déjalo así y borra"):
            self.assertIsNone(confirmation(text), text)

    def test_reading(self):
        for tool in ("Read", "Glob", "Grep"):
            self.assertTrue(automatic(tool, {}))

    def test_changes_require_confirmation(self):
        for tool in ("Write", "Edit", "Unknown"):
            self.assertFalse(automatic(tool, {}))
        self.assertFalse(automatic("Bash", {"command": "mkdir /tmp/example"}))

    def test_shell_injection_not_autoapproved(self):
        for command in ("pwd; touch /tmp/x", "pwd > /tmp/x", "$(pwd)",
                        "niri msg action focus-workspace 2 && echo x",
                        "niri msg action focus-workspace 2\necho x",
                        "niri msg action spawn sh", "sudo ls"):
            self.assertFalse(automatic("Bash", {"command": command}))

    def test_simple_actions(self):
        self.assertTrue(automatic("Bash", {"command": "niri msg action focus-workspace 2"}))
        self.assertTrue(automatic("Bash", {"command": "niri msg -j windows"}))
        self.assertFalse(automatic("Bash", {"command": "pwd", "run_in_background": True}))
        self.assertTrue(automatic("Bash", {"command": "command -v zen-browser"}))
        self.assertTrue(automatic("Bash", {"command": "niri msg action spawn -- zen-browser"}))
        self.assertFalse(automatic("Bash", {"command": "niri msg action spawn -- alacritty -e rm -rf x"}))

    def test_the_web_is_reachable(self):
        self.assertIn("WebSearch", TOOLS)
        self.assertIn("WebFetch", TOOLS)

    def test_a_search_is_a_read_but_fetching_a_url_is_not(self):
        # Una búsqueda es una lectura; una dirección concreta puede venir de un
        # archivo o de otra página, así que en modo manual se confirma.
        self.assertTrue(automatic("WebSearch", {"query": "tiempo en Madrid"}))
        self.assertFalse(automatic("WebFetch", {"url": "https://ejemplo.invalid"}))

    def test_web_actions_are_described_in_spanish(self):
        self.assertEqual(describe("WebSearch", {"query": "tiempo"}),
                         ("Buscar en internet", "tiempo"))
        self.assertEqual(describe("WebFetch", {"url": "https://x.invalid"}),
                         ("Leer una página de internet", "https://x.invalid"))

    def test_reset(self):
        self.assertTrue(reset_requested("Nueva conversación."))
        self.assertFalse(reset_requested("borra todos mis archivos"))


class ReadOnlyBashTests(unittest.TestCase):
    @unittest.skipIf(sistema.WINDOWS, "Windows pregunta awk a propósito: puede armar rutas dentro")
    def test_commands_that_only_look_pass(self):
        for command in ("df -h /", "free -h | grep Mem", "uname -r", "command -v htop", "wc -l /tmp/a.csv",
                        "which htop || echo 'no está'", "tail -n +2 a.csv | cut -d',' -f2 | sort -n | head -1",
                        "ls ~/Descargas 2>/dev/null", "grep -rn 'examen' ~/notas", "date +%H:%M",
                        "find ~/notas -name '*.md'", "systemctl --user status ollama", "ps aux | grep -c ollama",
                        'echo "a|b > c"', "wc -l < /tmp/datos.csv", "ls 2>&1 | head", "cat x 2> /dev/null",
                        "awk -F',' 'NR>1 {sum+=$2} END {print sum}' a.csv",
                        "awk -F , -v m=0 '$2>m{m=$2} END{print m}' f", "awk '$1==\"a\" || $2>3' f",
                        "df -h / | awk 'NR==2 {printf \"%s (%d%%)\\n\", $3, $5}'"):
            self.assertTrue(policy.read_only_bash(command), command)
        # Preguntar a un instalador no es instalar.
        for command in ("! pacman -Qi cowsay >/dev/null 2>&1 && echo no", "pacman -Ss editor", "flatpak list --app",
                        "apt list --installed | wc -l", "dpkg -l", "rpm -qa"):
            self.assertTrue(policy.read_only_bash(command), command)
        for command in ("! rm a", "pacman -Sy", "pacman -Syu", "paru -S x", "pacman -Scc", "flatpak install x",
                        "flatpak list --x", "pip download x", "rpm -qa --eval x", "dpkg -i x", "pacman", "!"):
            self.assertFalse(policy.read_only_bash(command), command)

    def test_anything_that_writes_runs_or_waits_is_asked(self):
        for command in ("df -h > /tmp/x", "cat a >> b", "echo hola > ~/x", "ls $(whoami)", "ls `id`",
                        "mkdir /tmp/x", "find . -delete", "find . -exec cat {} +", "sort -o out in", "sort -uo out in",
                        "sort --output=out in", "tail -f /var/log/x", "tail -fn 5 x", "date -s 10:00",
                        "uniq a b", "hostname otro", "command ls", "systemctl stop ollama", "ls & ", "(ls)",
                        "ls\nrm x", "cat <<EOF", "diff <(ls) <(ls)", "LD_PRELOAD=x ls", "python3 -c 1",
                        "awk '{print > \"x\"}' a", "awk '{system(\"id\")}'", "awk -f prog.awk a",
                        "awk '{print |\"sh\"}' a",
                        "awk '{\"date\" | getline d}'", "gawk '@load \"x\"'", "awk -i inplace 1 f", "awk",
                        "ls > /dev/null2", "cat < ", "ls >& f", "wc -l <&3",
                        "sed -i s/a/b/ f", "xargs ls", "ls | tee f", "file -C -m x", "free -s 1", "sensors -s",
                        "", "cat 'a", "ls; rm x"):
            self.assertFalse(policy.read_only_bash(command), command)
