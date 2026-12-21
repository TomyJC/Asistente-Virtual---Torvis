// Un aviso con su raya de color.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: box
    property string text
    Layout.fillWidth: true
    implicitHeight: label.implicitHeight + 16
    radius: 6
    color: Tema.surface
    Rectangle { width: 3; height: parent.height; color: Tema.accent }
    Etiqueta { id: label; text: box.text; size: 13; anchors { left: parent.left; right: parent.right; margins: 13; verticalCenter: parent.verticalCenter } }
}
