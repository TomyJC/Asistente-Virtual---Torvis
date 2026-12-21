// Copia un texto y lo confirma un momento con una marca.
import QtQuick

Boton {
    id: copy
    property string content
    small: true
    glyph: done.running ? "check" : "copy"
    onClicked: { conversacion.copiar(content); done.restart() }
    Timer { id: done; interval: 2000 }
}
