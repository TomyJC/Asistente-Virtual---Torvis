import QtQuick
import QtQuick.Controls

Switch {
    id: control
    padding: 0
    implicitWidth: 44
    implicitHeight: 28      // se puede pulsar algo más de lo que se dibuja
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    indicator: Rectangle {
        x: 2
        y: 3
        width: 40
        height: 22
        radius: 11
        color: control.checked ? Tema.accent : Tema.surface
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? Tema.text : control.checked ? Tema.accent : Tema.muted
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
