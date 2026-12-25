// Inicio, como en el panel de Noctalia: el robot y sus controles a la
// izquierda; a la derecha, lo que está en curso, tu día y la última respuesta.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Flickable {
    id: page
    signal openChat()
    signal openPrivacy()
    contentWidth: width
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
    contentHeight: Math.max(grid.implicitHeight, height)
    readonly property bool wide: width >= Tema.px(520)
    readonly property var look: Tema.look(torvis.state)
    readonly property var day: torvis.day
    readonly property bool hasDay: day.items.length + day.correos.length > 0
    readonly property var heard: torvis.listening

    Item {
        width: page.width
        // Centrado si cabe; si no, se desplaza.
        height: Math.max(grid.implicitHeight, page.height)

        GridLayout {
            id: grid
            width: parent.width
            anchors.verticalCenter: parent.verticalCenter
            columns: page.wide ? 3 : 1
            columnSpacing: 22
            rowSpacing: 18

            ColumnLayout {
                Layout.preferredWidth: Tema.px(190)
                Layout.maximumWidth: Tema.px(190)
                Layout.alignment: page.wide ? Qt.AlignVCenter : Qt.AlignHCenter
                spacing: 12
                Robot { state_: torvis.state; implicitWidth: 168; implicitHeight: 168; Layout.alignment: Qt.AlignHCenter }
                Etiqueta {
                    text: torvis.tr("state." + torvis.state)
                    size: 18
                    font.bold: true
                    color: page.look.color
                    horizontalAlignment: Text.AlignHCenter
                    Layout.fillWidth: true
                }
                Etiqueta {
                    text: torvis.tr(torvis.state === "hearing" && torvis.conversation
                                    ? (torvis.wake ? "home.hint.wake" : "home.hint.conversation") : page.look.hint)
                    size: 12
                    color: Tema.muted
                    horizontalAlignment: Text.AlignHCenter
                    Layout.fillWidth: true
                }
                // En pausa deja su hueco: si los botones subieran, un doble clic
                // en «Pausar» encendería «Escuchar el equipo».
                Medidor { opacity: torvis.connected && !torvis.paused ? 1 : 0; Layout.fillWidth: true; Layout.margins: 7 }
                Boton {
                    Layout.alignment: Qt.AlignHCenter
                    variant: "outline"
                    glyph: torvis.paused ? "player-play" : "player-pause"
                    text: torvis.tr(torvis.paused ? "action.resume" : "action.pause")
                    enabled: torvis.connected
                    onClicked: torvis.togglePause()
                }
                Boton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: torvis.busy
                    variant: "primary"
                    glyph: "player-stop"
                    text: torvis.tr("action.interrupt")
                    hint: torvis.tr("action.interrupt_hint")
                    onClicked: torvis.interrupt()
                }
                Boton {
                    Layout.alignment: Qt.AlignHCenter
                    small: true
                    glyph: page.heard.active ? "ear-off" : "ear"
                    text: torvis.tr(page.heard.active ? "hear.stop" : "hear.start")
                    hint: torvis.tr("hear.hint")
                    enabled: torvis.connected
                    onClicked: torvis.listen(page.heard.active ? "stop" : "start")
                }
                Boton { Layout.alignment: Qt.AlignHCenter; small: true; text: torvis.tr("home.privacy"); onClicked: page.openPrivacy() }
            }

            Rectangle { visible: page.wide; Layout.fillHeight: true; implicitWidth: 1; color: Tema.outline }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                spacing: 14
                Etiqueta { text: torvis.tr("home.eyebrow"); size: 12; color: Tema.accent }
                Etiqueta { text: torvis.tr("home.title"); size: 24; font.bold: true; Layout.fillWidth: true }
                Etiqueta { text: torvis.tr("home.body"); size: 12; color: Tema.muted; Layout.fillWidth: true }

                Tarjeta {
                    visible: torvis.order !== "" || torvis.tasks.length > 0
                    Etiqueta { text: torvis.tr("tasks.title"); size: 11; color: Tema.accent }
                    RowLayout {
                        visible: torvis.order !== ""
                        spacing: 10
                        Icono { name: "player-play"; color: Tema.accent }
                        Etiqueta { text: torvis.order; size: 13; wrapMode: Text.NoWrap; elide: Text.ElideRight; Layout.fillWidth: true }
                        Etiqueta { text: torvis.tr("tasks.now"); size: 11; color: Tema.muted }
                    }
                    Repeater {
                        model: torvis.tasks
                        RowLayout {
                            id: task
                            required property var modelData
                            property bool cancelling: false
                            spacing: 10
                            Icono { name: task.modelData.espera ? "hand-stop" : "loader-2"; color: task.modelData.espera ? Tema.error : Tema.accent }
                            Etiqueta { text: task.modelData.texto; size: 13; wrapMode: Text.NoWrap; elide: Text.ElideRight; Layout.fillWidth: true }
                            Etiqueta {
                                size: 11
                                color: task.modelData.espera ? Tema.error : Tema.muted
                                text: task.cancelling ? torvis.tr("tasks.cancelling")
                                    : task.modelData.espera ? torvis.tr("tasks.waiting")
                                    : task.modelData.minutos < 1 ? torvis.tr("tasks.just_now")
                                    : torvis.tr("tasks.minutes").replace("{count}", task.modelData.minutos)
                            }
                            Boton {
                                small: true
                                glyph: "x"
                                hint: torvis.tr("tasks.cancel")
                                enabled: !task.cancelling
                                onClicked: { task.cancelling = true; torvis.cancelTask(task.modelData.id) }
                            }
                        }
                    }
                }

                Tarjeta {
                    visible: page.heard.active || page.heard.lines.length > 0 || page.heard.error !== ""
                    RowLayout {
                        spacing: 8
                        Icono { name: page.heard.active ? "ear" : "ear-off"; color: Tema.accent }
                        Etiqueta {
                            text: page.heard.active ? torvis.tr("hear.since").replace("{time}", page.heard.since) : torvis.tr("hear.stopped")
                            size: 11
                            color: Tema.accent
                            Layout.fillWidth: true
                        }
                        Boton { small: true; text: torvis.tr("hear.clear"); enabled: page.heard.lines.length > 0; onClicked: torvis.listen("clear") }
                    }
                    Etiqueta { visible: text !== ""; text: page.heard.error; size: 12; color: Tema.error; Layout.fillWidth: true }
                    Repeater {
                        model: page.heard.lines
                        Etiqueta { required property string modelData; text: modelData; size: 13; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true }
                    }
                    Etiqueta { text: torvis.tr(page.heard.lines.length > 0 ? "hear.ask" : "hear.waiting"); size: 11; color: Tema.muted; Layout.fillWidth: true }
                }

                Tarjeta {
                    visible: page.hasDay
                    Etiqueta { text: torvis.tr("home.day"); size: 11; color: Tema.accent }
                    Repeater {
                        model: page.day.items.concat(page.day.correos)
                        RowLayout {
                            id: item
                            required property var modelData
                            spacing: 10
                            Icono { name: item.modelData.glyph; size: 18; color: Tema.accent }
                            ColumnLayout {
                                spacing: 1
                                Etiqueta { text: item.modelData.texto; size: 13; maximumLineCount: 2; elide: Text.ElideRight; Layout.fillWidth: true }
                                Etiqueta { text: item.modelData.detalle; size: 11; color: Tema.muted; elide: Text.ElideRight; maximumLineCount: 1; Layout.fillWidth: true }
                            }
                        }
                    }
                }

                Repeater {
                    model: page.hasDay ? [] : [integraciones.niri ? ["layout", "home.example.desktop"] : ["world", "home.example.browser"], ["music", "home.example.music"], ["mail", "home.example.mail"]]
                    ColumnLayout {
                        id: example
                        required property var modelData
                        spacing: 14
                        Linea {}
                        RowLayout {
                            spacing: 10
                            Icono { name: example.modelData[0]; size: 20; color: Tema.accent }
                            Etiqueta { text: torvis.tr(example.modelData[1]); size: 13; Layout.fillWidth: true }
                        }
                    }
                }

                Tarjeta {
                    color: Tema.surfaceAccent
                    border.color: Tema.accent
                    gap: 6
                    Etiqueta { text: torvis.tr("home.last_answer"); size: 11; color: Tema.accent }
                    Etiqueta {
                        text: torvis.lastAnswer || torvis.tr("home.no_answer")
                        maximumLineCount: 4
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    Boton { Layout.alignment: Qt.AlignRight; small: true; glyph: "message-circle"; text: torvis.tr("home.open_chat"); onClicked: page.openChat() }
                }
            }
        }
    }
}
