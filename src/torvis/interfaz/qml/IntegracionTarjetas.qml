// Lo que se puede conectar, por grupos. soloCuentas: sin el navegador.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    property bool soloCuentas: false
    spacing: 14
    Repeater {
        model: page.soloCuentas ? integraciones.explorar.filter((group) => group.titulo !== "") : integraciones.explorar
        ColumnLayout {
            id: group
            required property var modelData
            spacing: 8
            Etiqueta { visible: text !== ""; text: group.modelData.titulo; size: 12; color: Tema.muted }
            Repeater {
                model: group.modelData.filas
                Tarjeta {
                    id: entry
                    required property var modelData
                    RowLayout {
                        spacing: 12
                        Logo { name: entry.modelData.logo }
                        ColumnLayout {
                            spacing: 2
                            Etiqueta { text: entry.modelData.nombre; size: 15; font.bold: true; Layout.fillWidth: true }
                            Nota { text: entry.modelData.sub }
                        }
                    }
                    Etiqueta { text: entry.modelData.descripcion; size: 13; Layout.fillWidth: true }
                    RowLayout {
                        spacing: 8
                        Etiqueta {
                            text: entry.modelData.estado
                            size: 12
                            color: entry.modelData.conectado ? Tema.accent : Tema.muted
                            Layout.fillWidth: true
                        }
                        Boton {
                            small: true
                            variant: entry.modelData.destacado ? "primary" : "outline"
                            text: entry.modelData.boton
                            Accessible.name: text + " " + entry.modelData.nombre
                            onClicked: integraciones.abrir(entry.modelData.vista, entry.modelData.id)
                        }
                    }
                }
            }
        }
    }
}
