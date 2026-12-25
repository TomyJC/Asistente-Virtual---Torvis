// El aviso flotante: qué hace Torvis, sin abrir la ventana ni quitar el foco. En Noctalia
// esto lo enseña la barra; aquí sale solo cuando hay algo que ver, y se va.
import QtQuick
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: pill
    title: "Torvis"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    width: Tema.px(420)
    height: card.height + 12

    readonly property var look: Tema.look(torvis.state)
    readonly property bool asks: torvis.approval !== null && torvis.approval !== undefined
    readonly property bool working: torvis.state === "thinking" || torvis.state === "speaking"
    // «Te escucho» solo cuando espera la orden: con cada ruido del micrófono sería un estorbo.
    readonly property bool wanted: flotante.puede && ajustes.flotante && torvis.connected && !flotante.tapado
                                   && (asks || working || torvis.conversation)
    property string note
    property bool fresh: false      // la pregunta acaba de salir: un clic que ya iba en camino no la contesta

    function refresh() {
        if (wanted || note !== "") { away.stop(); if (!visible) flotante.colocar(pill); visible = true }
        else away.restart()
    }
    onWantedChanged: refresh()
    onHeightChanged: if (visible) flotante.colocar(pill)
    onAsksChanged: { fresh = asks; if (asks) ready.restart() }
    Timer { id: ready; interval: 700; onTriggered: pill.fresh = false }
    // La respuesta se queda un momento para terminar de leerla.
    Timer { id: away; interval: 2500; onTriggered: pill.visible = false }
    Timer { id: noted; interval: 4000; onTriggered: { pill.note = ""; pill.refresh() } }
    Connections {
        target: flotante
        function onAviso(text) { pill.note = text; noted.restart(); pill.refresh() }
    }

    Rectangle {
        id: card
        x: 6; y: 6
        width: pill.width - 12
        height: body.implicitHeight + 24
        radius: 18
        color: Tema.backdrop
        border.width: 1
        border.color: pill.asks ? Tema.error : pill.working || torvis.conversation ? Tema.accent : Tema.outline

        MouseArea { anchors.fill: parent; onClicked: flotante.abrir() }

        ColumnLayout {
            id: body
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
            spacing: 8
            RowLayout {
                spacing: 10
                Robot { state_: torvis.state; implicitWidth: 34; implicitHeight: 34 }
                ColumnLayout {
                    spacing: 1
                    Etiqueta {
                        text: pill.asks ? torvis.tr("approval.title") : torvis.conversation && torvis.state === "hearing"
                              ? torvis.tr(torvis.wake ? "home.hint.wake" : "home.hint.conversation")
                              : torvis.tr("state." + torvis.state)
                        size: 12
                        font.bold: true
                        color: pill.look.color
                        maximumLineCount: 1
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    Etiqueta {
                        id: summary
                        visible: text !== ""
                        text: pill.asks ? torvis.approval.summary : pill.note !== "" ? pill.note : flotante.texto
                        size: 13
                        maximumLineCount: pill.asks ? 4 : 3
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }
                Boton {
                    visible: pill.working && !pill.asks
                    small: true
                    glyph: "player-stop"
                    hint: torvis.tr("action.interrupt")
                    onClicked: torvis.interrupt()
                }
            }
            Operacion {
                visible: pill.asks && text !== ""
                text: !pill.asks ? "" : [summary.truncated ? torvis.approval.summary : "", torvis.approval.detail].filter((part) => part).join("\n\n")
            }
            RowLayout {
                visible: pill.asks
                spacing: 8
                Boton { small: true; variant: "outline"; text: torvis.tr("approval.no"); enabled: !pill.fresh; Layout.fillWidth: true; Layout.preferredWidth: 1; onClicked: torvis.answer(false) }
                Boton { small: true; variant: "primary"; text: torvis.tr("approval.yes"); enabled: !pill.fresh; Layout.fillWidth: true; Layout.preferredWidth: 1; onClicked: torvis.answer(true) }
            }
        }
    }
}
