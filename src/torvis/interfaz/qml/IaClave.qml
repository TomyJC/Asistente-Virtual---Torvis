// Pegar la clave de un servicio dentro de Torvis: no se muestra al escribirla y no pasa por una terminal.
import QtQuick
import QtQuick.Layouts

Dialogo {
    id: dialog
    readonly property var vista: ajustes.iaVista
    visible: vista.vista === "clave"
    titulo: torvis.tr("engine.key_title")
    texto: torvis.tr("engine.key_hint_window")
    onBack: ajustes.cancelarClave()

    Etiqueta { text: dialog.vista.nombre || ""; size: 14; font.bold: true }
    readonly property bool ready: !ajustes.comprobando && (vista.proveedor === "compatible" ? address.text.trim() !== "" : key.text.trim() !== "")
    function send() { if (ready) { ajustes.conectarClave(vista.proveedor, key.text, address.text); key.text = "" } }
    Campo { id: key; onAccepted: dialog.send(); Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: torvis.tr("engine.key_placeholder") }
    Campo { id: address; onAccepted: dialog.send(); visible: dialog.vista.proveedor === "compatible"; Layout.fillWidth: true; placeholderText: torvis.tr("engine.key_address") }
    RowLayout {
        spacing: 8
        Boton { text: torvis.tr("engine.key_cancel"); variant: "ghost"; onClicked: ajustes.cancelarClave() }
        Boton {
            variant: "primary"
            text: torvis.tr(ajustes.comprobando ? "mcp.checking" : "engine.key_connect")
            enabled: dialog.ready
            onClicked: dialog.send()
        }
    }
}
