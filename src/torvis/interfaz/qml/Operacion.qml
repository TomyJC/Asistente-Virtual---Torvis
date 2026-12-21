// La operación exacta que se va a autorizar, tal cual; si es larga, se desplaza.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: caja
    property alias text: texto.text
    visible: text !== ""
    Layout.fillWidth: true
    implicitHeight: Math.min(texto.implicitHeight + 16, 160)
    radius: 8
    color: Tema.backdrop
    border.width: 1
    border.color: Tema.outline
    Flickable {
        id: vista
        objectName: "operacion"
        anchors { fill: parent; margins: 8 }
        contentHeight: texto.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: vista.contentHeight > vista.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        Etiqueta {
            id: texto
            width: vista.width - 12
            size: 12
            font.family: "monospace"
            wrapMode: Text.WrapAnywhere
            onTextChanged: vista.contentY = 0
        }
    }
}
