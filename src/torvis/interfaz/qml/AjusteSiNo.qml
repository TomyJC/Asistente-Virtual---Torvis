// Un ajuste de sí o no, en una línea, con su nota debajo si la lleva.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: row
    property string key
    property string label
    property string hint
    property string note
    // Lo que se guarda en cada posición.
    property var on: true
    property var off: false
    Layout.fillWidth: true
    spacing: 4
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && hint !== ""
    ToolTip.delay: 600
    ToolTip.text: hint
    RowLayout {
        spacing: 10
        Etiqueta {
            text: row.label + (row.key in ajustes.borrador ? torvis.tr("settings.modified") : "")
            Layout.fillWidth: true
            TapHandler { onTapped: toggle.flip() }
        }
        Interruptor {
            id: toggle
            Accessible.name: row.label
            Accessible.description: row.note || row.hint
            function flip() { ajustes.cambiar(row.key, ajustes.valores[row.key] === row.on ? row.off : row.on) }
            checked: ajustes.valores[row.key] === row.on
            onClicked: { flip(); checked = Qt.binding(() => ajustes.valores[row.key] === row.on) }
        }
    }
    Etiqueta { visible: row.note !== ""; text: row.note; size: 12; color: Tema.muted; Layout.fillWidth: true }
}
