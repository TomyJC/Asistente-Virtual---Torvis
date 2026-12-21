// Añadir un servidor MCP: remoto o de este equipo.
import QtQuick
import QtQuick.Layouts

Dialogo {
    titulo: torvis.tr("mcp.add_title")
    texto: torvis.tr("mcp.add_body")
    onBack: integraciones.cerrar()
    Repeater {
        model: [["world", "mcp.remote", "mcp.remote_hint", true], ["device-desktop", "mcp.local", "mcp.local_hint", false]]
        Tarjeta {
            id: option
            required property var modelData
            RowLayout {
                spacing: 12
                Logo { name: option.modelData[0] }
                ColumnLayout {
                    spacing: 2
                    Etiqueta { text: torvis.tr(option.modelData[1]); size: 15; font.bold: true; Layout.fillWidth: true }
                    Nota { text: torvis.tr(option.modelData[2]) }
                }
                Boton { small: true; variant: "outline"; text: torvis.tr("mcp.choose"); onClicked: integraciones.nuevoMcp(option.modelData[3]) }
            }
        }
    }
    Nota { text: torvis.tr("mcp.add_note") }
}
