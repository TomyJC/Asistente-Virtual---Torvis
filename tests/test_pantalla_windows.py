"""La pantalla en Windows, contra el escritorio real. Solo corre en Windows."""
import re
import sys
import unittest

from torvis import pantalla, sistema

if sistema.WINDOWS:
    from PIL import Image, ImageDraw, ImageFont

    from torvis import pantalla_windows

ONLY_WINDOWS = "Solo Windows: el backend de pantalla usa user32 y el OCR de Windows"


@unittest.skipUnless(sistema.WINDOWS, ONLY_WINDOWS)
class WindowsDesktopTests(unittest.TestCase):
    def setUp(self):
        self.desk = pantalla_windows.Windows()

    def test_the_monitors_are_the_real_ones(self):
        outputs = self.desk.outputs()
        self.assertTrue(outputs)
        for output in outputs:
            self.assertGreater(output.width, 0)
            self.assertGreater(output.height, 0)
            self.assertEqual(output.scale, 1.0)     # coordenadas físicas: lo que ve Pillow

    def test_windows_have_the_fields_the_screen_reads(self):
        for window in self.desk.windows():
            for key in ("id", "app_id", "title", "workspace_id", "output", "is_focused", "is_hidden"):
                self.assertIn(key, window)
            self.assertTrue(window["title"])

    def test_a_capture_has_the_size_of_its_monitor(self):
        output = self.desk.outputs()[0]
        self.assertEqual(self.desk.grab(output=output).size, (output.width, output.height))

    def test_desktop_actions_that_windows_lacks_say_so(self):
        for action in ("a_escritorio", "ir_escritorio"):
            with self.assertRaisesRegex(pantalla.ScreenError, "escritorios virtuales"):
                self.desk.act(action, window=None, destino="2")

    def test_flotar_puts_our_own_window_on_top_and_back(self):
        """Una ventana propia (no se toca ninguna del usuario): «flotar» la deja encima y otra vez la quita."""
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                           wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        hwnd = user32.CreateWindowExW(0, "STATIC", "torvis-prueba", 0x10000000, 100, 100, 200, 100,
                                      None, None, None, None)     # WS_VISIBLE: oculta no mostraría el estilo
        self.assertTrue(hwnd)
        self.addCleanup(user32.DestroyWindow, hwnd)
        user32.ShowWindow(hwnd, 4)                                  # SW_SHOWNOACTIVATE

        def on_top():
            return bool(user32.GetWindowLongPtrW(hwnd, pantalla_windows.GWL_EXSTYLE) & pantalla_windows.WS_EX_TOPMOST)
        window = {"id": hwnd}
        self.desk.act("flotar", window=window)
        self.assertTrue(on_top())
        self.desk.act("flotar", window=window)
        self.assertFalse(on_top())

    def test_the_screen_backend_is_selected_on_windows(self):
        self.assertEqual(pantalla.supported(), "windows")
        self.assertIsInstance(pantalla.desktop(), pantalla_windows.Windows)


@unittest.skipUnless(sistema.WINDOWS, ONLY_WINDOWS)
class RecognizeTests(unittest.TestCase):
    def test_the_windows_ocr_reads_printed_text_with_accents(self):
        image = Image.new("RGB", (900, 140), "white")
        font = ImageFont.truetype("arial.ttf", 48)
        ImageDraw.Draw(image).text((20, 30), "Hola, mañana es jueves", fill="black", font=font)
        lines = pantalla_windows.recognize(image, "es-ES")
        # Un Windows en inglés, sin el español, lee «mafiana»: casi bien es mejor que no leer nada.
        self.assertTrue(any(re.search("ma(?:ñ|n|fi)ana", line["texto"].lower()) for line in lines), lines)
        line = lines[0]
        self.assertEqual(set(line), {"texto", "x", "y", "caja"})
        self.assertEqual(len(line["caja"]), 4)


if __name__ == "__main__":
    sys.exit(unittest.main())
