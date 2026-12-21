// Una tarjeta: superficie redondeada que crece con su contenido.
import QtQuick
import QtQuick.Layouts

Rectangle {
    default property alias content: column.data
    property int padding: 14
    property alias gap: column.spacing
    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 2 * padding
    radius: 12
    color: Tema.surface
    border.width: 1
    border.color: Tema.outline
    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: parent.padding }
        spacing: 8
    }
}
