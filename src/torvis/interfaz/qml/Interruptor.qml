import QtQuick
import QtQuick.Controls

Switch {
    id: control
    padding: 0
    implicitWidth: 40
    implicitHeight: 22
    indicator: Rectangle {
        width: 40
        height: 22
        radius: 11
        color: control.checked ? Tema.accent : Tema.surface
        border.width: 1
        border.color: control.checked || control.visualFocus ? Tema.accent : Tema.outline
        opacity: control.enabled ? 1 : 0.45
        Rectangle {
            width: 16; height: 16; radius: 8; y: 3
            x: control.checked ? parent.width - width - 3 : 3
            color: control.checked ? Tema.backdrop : Tema.muted
            Behavior on x { NumberAnimation { duration: 90 } }
        }
    }
    contentItem: null
}
