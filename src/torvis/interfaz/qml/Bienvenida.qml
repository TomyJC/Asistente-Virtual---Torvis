// La bienvenida, como en el panel: pasos con los mismos campos que Ajustes y
// el mismo borrador. Nada se guarda hasta «Guardar y empezar».
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 12
    readonly property string paso: bienvenida.paso
    readonly property bool tight: width < Tema.px(340)      // sin sitio, los botones de abajo van sin dibujo
    property bool masIA: false      // las IA que no son Claude, ChatGPT ni Gemini

    RowLayout {
        spacing: 6
        Repeater {
            model: bienvenida.total
            Rectangle {
                required property int index
                implicitWidth: 9; implicitHeight: 9; radius: 5
                color: index < bienvenida.numero ? Tema.accent : "transparent"
                border.width: 1
                border.color: index < bienvenida.numero ? Tema.accent : Tema.outline
            }
        }
        Etiqueta {
            text: torvis.tr("welcome.step").replace("{n}", bienvenida.numero).replace("{total}", bienvenida.total)
            size: 11
            color: Tema.muted
            Layout.fillWidth: true
        }
        Boton { small: true; text: torvis.tr("welcome.later"); enabled: !ajustes.guardando; onClicked: bienvenida.ahoraNo() }
    }
    Flickable {
        id: scroller
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentWidth: width
        contentHeight: fields.height + 4
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        // Al cambiar de paso o de pantalla dentro de él, desde arriba.
        readonly property string where: page.paso + (ajustes.iaVista.titulo || "") + integraciones.vista
        onWhereChanged: contentY = 0

        ColumnLayout {
            id: fields
            width: scroller.width - 14
            spacing: 14
            Etiqueta { text: torvis.tr("welcome." + page.paso + "_title"); size: 20; font.bold: true; color: Tema.accent; Layout.fillWidth: true }
            Nota { text: torvis.tr("welcome." + page.paso + "_text"); size: 13 }
            Loader {
                Layout.fillWidth: true
                sourceComponent: ({ hello: hello, ia: ai, mic: microphone, voice: voice, voiceprint: voiceprint,
                                    connect: accounts, use: use, done: done })[page.paso]
            }
        }
    }
    Etiqueta { visible: text !== ""; text: ajustes.fallo; color: Tema.error; Layout.fillWidth: true }
    RowLayout {
        spacing: 8
        Boton { glyph: page.tight ? "" : "arrow-left"; Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; text: torvis.tr("welcome.back"); enabled: bienvenida.numero > 1 && !ajustes.guardando; onClicked: bienvenida.atras() }
        Item { Layout.fillWidth: true }
        Boton { visible: !bienvenida.ultimo; Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; text: torvis.tr("welcome.skip"); onClicked: bienvenida.saltar() }
        Boton {
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth
            variant: "primary"
            glyph: page.tight ? "" : bienvenida.ultimo ? "rocket" : "arrow-right"
            text: torvis.tr(ajustes.guardando ? "settings.saving" : bienvenida.ultimo ? "welcome.finish" : "welcome.next")
            enabled: !ajustes.guardando
            onClicked: bienvenida.ultimo ? bienvenida.terminar() : bienvenida.siguiente()
        }
    }

    Component {
        id: hello
        ColumnLayout {
            spacing: 14
            AjusteTexto { key: "name"; label: torvis.tr("settings.name") }
            AjusteLista { visible: !ajustes.windows; key: "desktop.browser"; label: torvis.tr("settings.browser"); fila: ajustes.listas.navegador; libre: true }
            Nota { visible: !ajustes.windows; text: ajustes.listas.navegador_aviso }
        }
    }
    Component {
        id: ai
        ColumnLayout {
            spacing: 8
            IaConectar { Layout.fillWidth: true }
            IaClave { Layout.fillWidth: true }
            Repeater {
                model: ajustes.iaVista.vista === "" ? ajustes.guia : []
                Tarjeta {
                    id: service
                    required property var modelData
                    visible: modelData.principal || page.masIA
                    border.color: modelData.elegida ? Tema.accent : Tema.outline
                    GridLayout {
                        // En una ventana estrecha, los botones pasan debajo.
                        readonly property bool wide: page.width >= Tema.px(460)
                        columns: wide ? 4 : 3
                        columnSpacing: 8
                        rowSpacing: 6
                        ColumnLayout {
                            spacing: 2
                            Layout.columnSpan: parent.wide ? 1 : 3
                            Etiqueta { text: service.modelData.nombre; size: 15; font.bold: true; Layout.fillWidth: true }
                            Nota { text: service.modelData.pista }
                        }
                        Etiqueta {
                            visible: text !== ""
                            text: service.modelData.estado
                            size: 12
                            font.bold: service.modelData.elegida
                            color: service.modelData.elegida ? Tema.accent : Tema.muted
                        }
                        Boton {
                            visible: service.modelData.usar !== ""
                            small: true
                            variant: "outline"
                            text: torvis.tr(service.modelData.cargando ? "discovery.loading" : "engine.guided_use")
                            enabled: !ajustes.eligiendo
                            onClicked: ajustes.elegirServicio(service.modelData.usar)
                        }
                        Boton {
                            visible: text !== ""
                            small: true
                            variant: service.modelData.usar || service.modelData.elegida ? "ghost" : "outline"
                            text: service.modelData.boton
                            enabled: !ajustes.eligiendo
                            onClicked: ajustes.conectar(service.modelData.id)
                        }
                    }
                }
            }
            Boton {
                visible: ajustes.iaVista.vista === ""
                small: true
                glyph: page.masIA ? "chevron-down" : "chevron-right"
                text: torvis.tr("engine.guided_others")
                onClicked: page.masIA = !page.masIA
            }
        }
    }
    Component {
        id: microphone
        ColumnLayout {
            spacing: 14
            AjusteLista { key: "audio.device"; label: torvis.tr("window.microphone"); fila: ajustes.listas.microfono; libre: true }
            Nota { visible: text !== ""; text: ajustes.listas.microfono_aviso }
            Medidor { visible: torvis.connected; Layout.fillWidth: true }
            Nota { text: torvis.tr(torvis.connected ? "welcome.mic_meter_hint" : "welcome.mic_offline") }
            Etiqueta {
                visible: !!bienvenida.oido.texto
                text: torvis.tr("welcome.try_heard").replace("{text}", bienvenida.oido.texto || "")
                color: Tema.accent
                Layout.fillWidth: true
            }
        }
    }
    Component { id: voice; AjustesVoz {} }
    Component {
        id: voiceprint
        ColumnLayout {
            spacing: 14
            Huella { Layout.fillWidth: true }
            Nota { visible: !torvis.connected; text: torvis.tr("welcome.service_needed") }
        }
    }
    Component {
        id: accounts
        ColumnLayout {
            spacing: 14
            IntegracionAbierta { Layout.fillWidth: true }
            IntegracionTarjetas { visible: integraciones.vista === ""; soloCuentas: true; Layout.fillWidth: true }
        }
    }
    Component {
        id: use
        ColumnLayout {
            id: practice
            spacing: 14
            readonly property string heard: bienvenida.oido.texto || ""
            readonly property bool good: heard !== "" && bienvenida.oido.nombre
            // Dilo aquí mismo: enseña lo que oyó, contesta si está bien y no hace nada con ello.
            Tarjeta {
                visible: torvis.connected
                border.color: practice.good ? Tema.accent : Tema.outline
                GridLayout {
                    columns: page.width >= Tema.px(420) ? 2 : 1
                    columnSpacing: 18
                    rowSpacing: 10
                    Medidor {
                        back: Tema.backdrop
                        Layout.preferredWidth: Tema.px(176)
                        Layout.maximumWidth: Tema.px(176)
                        Layout.alignment: Qt.AlignVCenter
                    }
                    RowLayout {
                        spacing: 10
                        Icono { visible: practice.good; name: "check"; size: 22; color: Tema.accent }
                        ColumnLayout {
                            spacing: 2
                            Etiqueta {
                                text: torvis.tr(practice.good ? "welcome.try_ok" : practice.heard ? "welcome.try_name" : "welcome.try_title")
                                size: 14
                                font.bold: true
                                color: practice.good ? Tema.accent : Tema.text
                                Layout.fillWidth: true
                            }
                            Nota {
                                text: practice.heard ? torvis.tr("welcome.try_heard").replace("{text}", practice.heard)
                                                     : torvis.tr("welcome.try_hint")
                            }
                        }
                    }
                }
            }
            Repeater {
                model: [["welcome.use_examples", "welcome.use_ex1", "welcome.use_ex2", "welcome.use_ex3", "welcome.use_ex4"],
                        ["welcome.use_tips", "welcome.use_follow", "welcome.use_stop", "welcome.use_permission", "welcome.use_write"]]
                Tarjeta {
                    id: group
                    required property var modelData
                    Repeater {
                        model: group.modelData
                        Etiqueta {
                            required property string modelData
                            required property int index
                            text: torvis.tr(modelData)
                            size: 13
                            font.bold: index === 0
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }
    }
    Component {
        id: done
        ColumnLayout {
            spacing: 14
            Nota {
                text: ajustes.pendientes > 0 ? torvis.tr("welcome.done_pending").replace("{count}", ajustes.pendientes)
                                             : torvis.tr("welcome.done_nothing")
            }
            // Guardar reinicia Torvis, y con él se cortaría un inicio de sesión a medias.
            Recuadro { visible: integraciones.esperando; text: torvis.tr("catalog.login_pending") }
            AjusteSiNo { visible: !ajustes.windows; key: "desktop.botones_web"; label: torvis.tr("settings.web_buttons"); note: torvis.tr("settings.web_buttons_hint") }
            Nota { text: torvis.tr("welcome.done_later") }
        }
    }
}
