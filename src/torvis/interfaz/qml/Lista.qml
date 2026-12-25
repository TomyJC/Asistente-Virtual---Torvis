// Un desplegable con el marco del panel. fila: {opciones, actual} de ajustes.py.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ComboBox {
    id: box
    property var fila: ({ opciones: [], actual: -1 })
    signal picked(string value)
    Layout.fillWidth: true
    implicitHeight: Tema.px(38)
    wheelEnabled: false     // girar la rueda al pasar por encima no cambia nada
    textRole: "label"
    model: fila.opciones
    currentIndex: fila.actual
    enabled: count > 0
    displayText: count === 0 ? torvis.tr("discovery.loading") : currentIndex < 0 ? "—" : currentText
    onActivated: (index) => {
        box.picked(fila.opciones[index].value)
        currentIndex = Qt.binding(() => box.fila.actual)
    }
    // Al llegar otra lista, Qt pierde la elegida: se vuelve a enlazar.
    onFilaChanged: currentIndex = Qt.binding(() => box.fila.actual)
    font.pixelSize: Tema.px(14)
    contentItem: Text {
        leftPadding: 10
        rightPadding: 30
        text: box.displayText
        color: Tema.text
        font.pixelSize: Tema.px(14)
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    indicator: Icono { name: "chevron-down"; size: 16; color: Tema.muted; x: box.width - width - 10; anchors.verticalCenter: parent.verticalCenter }
    background: Rectangle {
        radius: 10
        color: Tema.surface
        border.width: box.visualFocus ? 2 : 1
        border.color: box.visualFocus ? Tema.text : box.popup.visible ? Tema.accent : Tema.outline
    }
}
