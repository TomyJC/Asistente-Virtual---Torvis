// Botón del panel: «ghost» sin marco, «outline» con borde o «primary» relleno.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Button {
    id: control
    property string variant: "ghost"
    property string glyph
    property bool small: false
    property bool selected: false
    property bool alignLeft: false
    property string hint
    hoverEnabled: true
    padding: small ? 6 : 8
    leftPadding: text ? 12 : padding
    rightPadding: leftPadding
    opacity: enabled ? 1 : 0.45
    Accessible.name: text || hint
    ToolTip.visible: hovered && hint !== ""
    ToolTip.delay: 600
    ToolTip.text: hint
    background: Rectangle {
        radius: 10
        color: control.selected ? Tema.selected : control.variant === "primary" ? Tema.primary : "transparent"
        border.width: control.variant === "ghost" && !control.visualFocus ? 0 : 1
        border.color: Tema.accent
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: Tema.text
            opacity: control.down ? 0.14 : control.hovered ? 0.07 : 0
        }
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            anchors.verticalCenter: parent.verticalCenter
            x: control.alignLeft ? 0 : (parent.width - width) / 2
            spacing: 7
            Icono {
                visible: control.glyph !== ""
                name: control.glyph
                size: control.small ? 15 : 17
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                visible: control.text !== ""
                text: control.text
                color: Tema.text
                font.pixelSize: control.small ? 12 : 14
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
}
