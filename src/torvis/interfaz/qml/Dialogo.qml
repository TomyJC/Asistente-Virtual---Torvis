// Una pantalla dentro de Ajustes: volver, título y lo que lleve.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: frame
    property string titulo
    property string texto
    default property alias content: inside.data
    signal back()
    spacing: 14
    RowLayout {
        spacing: 6
        Boton { small: true; glyph: "arrow-left"; hint: torvis.tr("integ.back"); onClicked: frame.back() }
        Etiqueta { text: frame.titulo; size: 16; font.bold: true; Layout.fillWidth: true }
        Boton { small: true; glyph: "x"; hint: torvis.tr("integ.close"); onClicked: integraciones.cerrar() }
    }
    Nota { visible: frame.texto !== ""; text: frame.texto }
    ColumnLayout { id: inside; spacing: 14; Layout.fillWidth: true }
}
