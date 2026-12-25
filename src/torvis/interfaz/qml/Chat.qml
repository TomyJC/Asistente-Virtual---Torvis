// Conversación: lo de ahora arriba y, debajo, el historial por días con lo
// último primero, como en el panel de Noctalia.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    readonly property bool low: height < Tema.px(300)
    spacing: 8
    RowLayout {
        Etiqueta { text: torvis.tr("tab.chat"); size: 18; font.bold: true; Layout.fillWidth: true }
        Boton {
            variant: "outline"
            glyph: "plus"
            text: torvis.tr(torvis.resetPending ? "chat.reset_pending" : "chat.new")
            hint: torvis.tr("chat.new_hint")
            enabled: torvis.canAsk && !torvis.paused
            onClicked: torvis.newConversation()
        }
    }
    Linea { visible: !page.low }
    Campo {
        Layout.fillWidth: true
        placeholderText: torvis.tr("history.search")
        onTextChanged: { conversacion.buscar(text); list.goTop() }
    }
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 6
        boundsBehavior: Flickable.StopAtBounds
        model: conversacion.historial
        ScrollBar.vertical: ScrollBar { id: bar }
        readonly property int inner: width - 12
        // Arriba está lo de ahora: la vista se queda ahí mientras crece, salvo
        // que se haya bajado a leer el historial.
        property bool onTop: true
        function goTop() { onTop = true; Qt.callLater(stay) }
        function stay() { if (onTop) positionViewAtBeginning() }
        onContentYChanged: if (moving || bar.pressed) onTop = atYBeginning
        onCountChanged: Qt.callLater(stay)
        onHeightChanged: Qt.callLater(stay)
        header: ColumnLayout {
            width: list.inner
            spacing: 6
            onHeightChanged: Qt.callLater(list.stay)
            Etiqueta { visible: conversacion.ahora.length > 0; text: torvis.tr("chat.current"); font.bold: true }
            Repeater {
                model: conversacion.ahora
                Mensaje { required property var modelData; fila: modelData; Layout.fillWidth: true; copyable: !torvis.busy }
            }
            RowLayout {
                Etiqueta { text: torvis.tr("history.title"); font.bold: true; Layout.fillWidth: true }
                Boton { small: true; glyph: "refresh"; hint: torvis.tr("action.refresh"); onClicked: conversacion.recargar() }
            }
            Etiqueta { visible: text !== ""; text: conversacion.aviso; size: 12; color: Tema.muted; Layout.fillWidth: true }
        }
        delegate: Loader {
            id: row
            required property var fila
            width: list.inner
            sourceComponent: fila.tipo === "dia" ? day : entry
            Component { id: day; Etiqueta { text: row.fila.texto; size: 12; color: Tema.muted } }
            Component { id: entry; Mensaje { fila: row.fila } }
        }
        footer: Item {
            width: list.inner
            height: more.visible ? more.height + 6 : 0
            Boton {
                id: more
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
                visible: conversacion.ocultas > 0
                glyph: "chevron-down"
                text: torvis.tr("history.more").replace("{count}", conversacion.ocultas)
                onClicked: conversacion.mostrarMas()
            }
        }
    }
    RowLayout {
        spacing: 8
        Campo {
            id: input
            Layout.fillWidth: true
            // Se puede ir escribiendo mientras Torvis trabaja; enviar, al terminar.
            enabled: torvis.connected
            placeholderText: torvis.tr("chat.ask")
            onAccepted: send()
            function send() { if (torvis.ask(text)) { text = ""; list.goTop() } }
        }
        Boton {
            variant: "primary"
            glyph: "send"
            hint: torvis.tr("chat.send")
            enabled: torvis.canAsk && input.text.trim() !== ""
            onClicked: input.send()
        }
        Connections {
            target: torvis
            // Rechazada: el texto vuelve, para no perderlo.
            function onAskFailed(text) { if (input.text === "") input.text = text }
        }
    }
    Etiqueta {
        visible: !page.low || !torvis.connected
        size: 12
        color: Tema.muted
        text: torvis.tr(!torvis.connected ? "chat.ask_offline" : torvis.canAsk ? "chat.ask_hint" : "chat.ask_busy")
        Layout.fillWidth: true
    }
}
