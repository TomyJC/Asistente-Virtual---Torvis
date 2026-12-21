// El título de una pantalla de la IA, con volver y cerrar.
import QtQuick
import QtQuick.Layouts

RowLayout {
    id: head
    property bool back: true
    default property alias actions: extra.data
    spacing: 6
    Boton { visible: head.back; small: true; glyph: "arrow-left"; hint: torvis.tr("integ.back"); onClicked: ajustes.volver() }
    Etiqueta { text: ajustes.iaVista.titulo || ""; size: 16; font.bold: true; Layout.fillWidth: true }
    RowLayout { id: extra; spacing: 6 }
    Boton { small: true; glyph: "x"; hint: torvis.tr("integ.close"); onClicked: ajustes.cerrar() }
}
