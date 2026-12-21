import QtQuick

Rectangle {
    property alias name: icon.name
    property int size: 22
    implicitWidth: size + 18
    implicitHeight: size + 18
    radius: 12
    color: Tema.surface
    border.width: 1
    border.color: Tema.outline
    Icono { id: icon; anchors.centerIn: parent; size: parent.size; color: Tema.accent }
}
