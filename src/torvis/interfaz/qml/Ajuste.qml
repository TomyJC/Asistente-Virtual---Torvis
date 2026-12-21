// Un ajuste: su nombre (marcado si no está guardado) y el control debajo.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: row
    property string key
    property string label
    property string hint
    property bool edited: key in ajustes.borrador
    Layout.fillWidth: true
    spacing: 5
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && hint !== ""
    ToolTip.delay: 600
    ToolTip.text: hint
    Etiqueta {
        text: row.label + (row.edited ? torvis.tr("settings.modified") : "")
        size: 12
        color: Tema.muted
        Layout.fillWidth: true
    }
}
