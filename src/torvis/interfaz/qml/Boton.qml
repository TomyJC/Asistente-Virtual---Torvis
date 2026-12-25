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
    Accessible.description: text ? hint : ""
    // Si no cabe entero, lo que dice sale al pasar por encima o al llegar con el teclado.
    ToolTip.visible: (hovered || visualFocus) && ToolTip.text !== ""
    ToolTip.delay: 600
    ToolTip.text: hint || (label.truncated ? text : "")
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    background: Rectangle {
        radius: 10
        color: control.selected ? Tema.selected : control.variant === "primary" ? Tema.primary : "transparent"
        border.width: control.visualFocus ? 2 : control.variant === "ghost" ? 0 : 1
        border.color: control.visualFocus ? Tema.text : Tema.accent
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: Tema.text
            opacity: control.down ? 0.14 : control.hovered ? 0.07 : 0
        }
    }
    contentItem: Item {
        id: inside
        readonly property real beside: icon.visible ? icon.width + (label.visible ? row.spacing : 0) : 0
        implicitWidth: Math.ceil(beside + (label.visible ? label.implicitWidth : 0))
        implicitHeight: Math.max(icon.visible ? icon.height : 0, label.visible ? label.height : 0)
        Row {
            id: row
            anchors.verticalCenter: parent.verticalCenter
            x: control.alignLeft ? 0 : Math.max(0, (parent.width - width) / 2)
            spacing: 7
            Icono {
                id: icon
                visible: control.glyph !== ""
                name: control.glyph
                size: control.small ? 15 : 17
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                id: label
                visible: control.text !== ""
                text: control.text
                textFormat: Text.PlainText
                color: Tema.text
                font.pixelSize: Tema.px(control.small ? 12 : 14)
                width: Math.min(Math.ceil(implicitWidth), Math.max(0, inside.width - inside.beside))
                elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
}
