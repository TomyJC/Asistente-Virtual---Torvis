// «Más opciones» al pie de una sección, plegado.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: more
    default property alias content: inside.data
    property string text: torvis.tr(open ? "settings.less" : "settings.advanced")
    property bool open: false
    Layout.fillWidth: true
    spacing: 14
    Boton { small: true; glyph: more.open ? "chevron-down" : "chevron-right"; text: more.text; onClicked: more.open = !more.open }
    ColumnLayout { id: inside; visible: more.open; Layout.fillWidth: true; spacing: 14 }
}
