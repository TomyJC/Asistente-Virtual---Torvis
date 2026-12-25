// Un campo de texto con el marco del panel.
import QtQuick
import QtQuick.Controls

TextField {
    id: field
    color: Tema.text
    placeholderTextColor: Tema.muted
    selectionColor: Tema.accent
    selectedTextColor: Tema.backdrop
    font.pixelSize: Tema.px(14)
    padding: 9
    Accessible.name: placeholderText
    background: Rectangle {
        radius: 10
        color: Tema.surface
        border.width: field.activeFocus ? 2 : 1
        border.color: field.activeFocus ? Tema.accent : Tema.outline
    }
}
