// La operación exacta que se va a autorizar, tal cual; si es larga, se desplaza.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: caja
    property alias text: texto.text
    property int most: 160      // el alto máximo, para que los botones de debajo siempre quepan
    visible: text !== ""
    Layout.fillWidth: true
    implicitHeight: Math.min(texto.implicitHeight + 16, most)
    radius: 8
    color: Tema.backdrop
    border.width: vista.activeFocus ? 2 : 1
    border.color: vista.activeFocus ? Tema.text : Tema.outline
    Flickable {
        id: vista
        objectName: "operacion"
        anchors { fill: parent; margins: 8 }
        contentHeight: texto.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        // Con el teclado también se lee entera: Tab llega aquí y las flechas la mueven.
        activeFocusOnTab: contentHeight > height
        function move(by) { contentY = Math.max(0, Math.min(contentHeight - height, contentY + by)) }
        Keys.onUpPressed: move(-40)
        Keys.onDownPressed: move(40)
        Accessible.role: Accessible.StaticText
        Accessible.name: texto.text
        ScrollBar.vertical: ScrollBar { id: barra; policy: vista.contentHeight > vista.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        Etiqueta {
            id: texto
            width: vista.width - Math.max(12, barra.width + 4)
            size: 12
            font.family: torvis.mono
            wrapMode: Text.WrapAnywhere
            onTextChanged: vista.contentY = 0
        }
    }
}
