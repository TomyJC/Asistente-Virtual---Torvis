// Integraciones: Explorar, Conectadas y, en su sitio, el diálogo abierto.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 14
    property bool connected: false
    signal toTop()
    readonly property string vista: integraciones.vista
    onVistaChanged: toTop()

    Loader {
        id: dialog
        visible: active
        active: integraciones.vista !== ""
        Layout.fillWidth: true
        source: ({ cuenta: "IntegracionCuenta.qml", navegador: "IntegracionNavegador.qml", moodle: "IntegracionMoodle.qml",
                   elegir: "IntegracionElegir.qml", mcp: "IntegracionMcp.qml" })[integraciones.vista] || ""
    }

    ColumnLayout {
        visible: integraciones.vista === ""
        spacing: 14
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Boton { small: true; text: torvis.tr("integ.explore"); selected: !page.connected; onClicked: page.connected = false }
            Boton { small: true; text: torvis.tr("integ.connected").replace("{count}", integraciones.conectadas.length); selected: page.connected; onClicked: page.connected = true }
            Boton { small: true; variant: "outline"; glyph: "plus"; text: torvis.tr("mcp.add"); onClicked: integraciones.abrir("elegir", "") }
        }
        Recuadro { visible: text !== ""; text: integraciones.aviso }
        Repeater {
            model: integraciones.ordenes
            RowLayout {
                id: command
                required property string modelData
                Copiar { variant: "outline"; text: command.modelData; content: command.modelData; hint: torvis.tr("voices.copy_command") }
            }
        }

        // --- explorar
        ColumnLayout {
            visible: !page.connected
            spacing: 14
            Repeater {
                model: integraciones.explorar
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
            Etiqueta { text: torvis.tr("integ.included"); size: 12; color: Tema.muted }
            Repeater {
                model: integraciones.incluido
                RowLayout {
                    id: included
                    required property var modelData
                    spacing: 12
                    Icono { name: included.modelData.glifo; color: Tema.muted }
                    ColumnLayout {
                        spacing: 2
                        Etiqueta { text: included.modelData.nombre; font.bold: true; Layout.fillWidth: true }
                        Nota { text: included.modelData.pista }
                    }
                    Etiqueta { text: torvis.tr(included.modelData.activo ? "integ.active" : "integ.off"); size: 12; color: included.modelData.activo ? Tema.accent : Tema.muted }
                }
            }
            Tarjeta {
                Etiqueta { text: torvis.tr("connectors.import_title"); font.bold: true }
                Nota { text: torvis.tr(integraciones.importados.length ? "connectors.import_hint" : "connectors.import_none") }
                Repeater {
                    model: integraciones.importados
                    ColumnLayout {
                        id: server
                        required property var modelData
                        readonly property bool usable: modelData.motivo === ""
                        spacing: 4
                        Etiqueta { visible: text !== ""; text: server.modelData.fuente; size: 12; color: Tema.accent; topPadding: 4 }
                        RowLayout {
                            spacing: 8
                            Icono { name: server.usable ? "plug" : "plug-connected-x"; size: 16; color: server.modelData.usar ? Tema.accent : Tema.muted }
                            ColumnLayout {
                                spacing: 2
                                Etiqueta { text: server.modelData.nombre; color: server.usable ? Tema.text : Tema.muted; Layout.fillWidth: true }
                                Nota { text: server.modelData.detalle; maximumLineCount: 1; elide: Text.ElideRight }
                                Etiqueta { visible: !server.usable; text: server.modelData.motivo; size: 12; color: Tema.error; Layout.fillWidth: true }
                            }
                            Boton { visible: server.modelData.propio; small: true; variant: "outline"; text: torvis.tr("integ.manage"); onClicked: integraciones.gestionarMcp(server.modelData.id) }
                            Interruptor {
                                Accessible.name: server.modelData.nombre
                                enabled: server.usable && !integraciones.ocupado
                                checked: server.modelData.usar
                                onClicked: integraciones.usarMcp(server.modelData.id, checked)
                            }
                        }
                    }
                }
            }
            Nota { text: torvis.tr("connectors.add_hint") }
        }

        // --- conectadas
        ColumnLayout {
            visible: page.connected
            spacing: 8
            Nota { visible: integraciones.conectadas.length === 0; text: torvis.tr("integ.none_connected") }
            Repeater {
                model: integraciones.conectadas
                Tarjeta {
                    id: linked
                    required property var modelData
                    RowLayout {
                        spacing: 12
                        Logo { name: linked.modelData.logo; size: 20 }
                        ColumnLayout {
                            spacing: 2
                            Etiqueta { text: linked.modelData.nombre; size: 15; font.bold: true; Layout.fillWidth: true }
                            Nota { text: linked.modelData.detalle; maximumLineCount: 1; elide: Text.ElideRight }
                        }
                        Boton { visible: linked.modelData.vista !== ""; small: true; variant: "outline"; text: torvis.tr("integ.manage"); onClicked: integraciones.abrir(linked.modelData.vista, linked.modelData.id) }
                    }
                }
            }
        }
        Nota { text: torvis.tr("integ.footnote") }
    }
}
