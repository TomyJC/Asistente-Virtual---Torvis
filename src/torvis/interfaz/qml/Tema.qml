// Colores, iconos y robot del panel de Noctalia (panel.luau): la misma
// identidad en cualquier escritorio, clara u oscura según el sistema.
pragma Singleton
import QtQuick

QtObject {
    id: tema
    property SystemPalette sys: SystemPalette { colorGroup: SystemPalette.Active }
    // Lo que pide el escritorio; si no lo dice, lo que se deduce de su paleta
    // (en GNOME sigue clara aunque el modo oscuro esté puesto).
    property int scheme: Application.styleHints.colorScheme
    readonly property bool dark: scheme === Qt.ColorScheme.Unknown ? sys.window.hslLightness < 0.5 : scheme === Qt.ColorScheme.Dark

    readonly property color accent: dark ? "#58e0d2" : "#006b65"
    readonly property color backdrop: dark ? "#111c28" : "#edf5f8"
    readonly property color surface: dark ? "#172636" : "#ffffff"
    readonly property color surfaceAccent: dark ? "#152a33" : "#e0f2ef"
    readonly property color selected: dark ? "#203d40" : "#ccece7"
    readonly property color primary: dark ? "#1d4f4c" : "#b5e3dc"
    // En Noctalia estos salen del tema del sistema (on_surface, outline…).
    readonly property color text: dark ? "#e3eaf0" : "#16212b"
    readonly property color muted: dark ? "#9fb0bf" : "#50606e"
    readonly property color outline: dark ? "#2b3d4f" : "#c6d3dc"
    readonly property color error: dark ? "#ffb4ab" : "#ba1a1a"

    // Cuánto se agranda la letra (Main.qml lo toma de ajustes.letra).
    property real escala: 1
    function px(size) { return Math.round(size * escala) }

    property FontLoader font: FontLoader { source: "tabler-torvis.ttf" }
    readonly property var glyphs: ({
        "robot": "\uf00b",
        "message-circle": "\ueaed",
        "settings": "\ueb20",
        "player-play": "\ued46",
        "player-pause": "\ued45",
        "player-stop": "\ued4a",
        "microphone": "\ueaf0",
        "microphone-off": "\ued16",
        "ear": "\uebce",
        "ear-off": "\uee84",
        "layout": "\ueadb",
        "music": "\ueafc",
        "mail": "\ueae5",
        "school": "\uecf7",
        "flask": "\uebd2",
        "clock": "\uea70",
        "book": "\uea39",
        "calendar": "\uea53",
        "x": "\ueb55",
        "hand-stop": "\uec2e",
        "loader-2": "\uf226",
        "plug-connected-x": "\uf0a0",
        "wave-sine": "\uecd4",
        "brain": "\uf59f",
        "volume": "\ueb51",
        "alert-triangle": "\uea06",
        "alert-circle": "\uea05",
        "fingerprint": "\uebd1",
        "plus": "\ueb0b",
        "refresh": "\ueb13",
        "send": "\ueb1e",
        "chevron-down": "\uea5f",
        "arrow-left": "\uea19",
        "copy": "\uea7a",
        "check": "\uea5e",
        "chevron-right": "\uea61",
        "star": "\ueb2e",
        "star-filled": "\uf6a6",
        "download": "\uea96",
        "map-pin": "\ueae8",
        "device-floppy": "\ueb62",
        "brand-google": "\uec1f",
        "brand-spotify": "\ued03",
        "brand-github": "\uec1c",
        "world": "\ueb54",
        "plug": "\uebd9",
        "folder": "\ueaad",
        "file-code": "\uebd0",
        "key": "\ueac7",
        "lock": "\ueae2",
        "device-desktop": "\uea89",
        "eye": "\uea9a",
        "sparkles": "\uf6d7",
        "rocket": "\uec45",
        "arrow-right": "\uea1f"
    })

    // Apariencia de cada estado (LOOKS en panel.luau).
    function look(state) {
        const looks = {
            offline: ["plug-connected-x", muted, "home.hint.offline"],
            starting: ["loader-2", muted, "home.hint.starting"],
            listening: ["microphone", text, "home.hint.ready"],
            hearing: ["wave-sine", accent, "home.hint.hearing"],
            paused: ["microphone-off", muted, "home.hint.paused"],
            thinking: ["brain", accent, "home.hint.thinking"],
            speaking: ["volume", accent, "home.hint.speaking"],
            approval: ["alert-triangle", error, "approval.hint"],
            enrolling: ["fingerprint", accent, "home.hint.enrolling"],
            error: ["alert-circle", error, "home.hint.error"]
        }
        const it = looks[state] || looks.listening
        return { glyph: it[0], color: it[1], hint: it[2] }
    }
}
