// Una orden que pide datos en una terminal: un botón que la abre y, al lado, copiarla para quien lo prefiera.
import QtQuick
import QtQuick.Layouts

Flow {
    id: row
    property string text
    property bool ready: true
    Layout.fillWidth: true
    spacing: 8
    Boton { small: true; variant: "outline"; text: torvis.tr("window.open_terminal"); enabled: row.ready; onClicked: ajustes.enTerminal(row.text) }
    Copiar { text: row.text; content: row.text; hint: torvis.tr("voices.copy_command") }
}
