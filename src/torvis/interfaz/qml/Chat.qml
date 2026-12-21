// La conversación de esta sesión y el campo para escribir.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 8
    RowLayout {
        Etiqueta { text: torvis.tr("tab.chat"); size: 18; font.bold: true; Layout.fillWidth: true }
        Boton {
            variant: "outline"
            glyph: "plus"
            text: torvis.tr("chat.new")
            hint: torvis.tr("chat.new_hint")
            enabled: torvis.canAsk && !torvis.paused
            onClicked: torvis.newConversation()
        }
    }
    Linea {}
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 12
        model: torvis.turns
        ScrollBar.vertical: ScrollBar {}
        delegate: ColumnLayout {
            id: turn
            required property var modelData
            width: ListView.view.width
            spacing: 6
            Tarjeta {
                visible: turn.modelData.orden !== ""
                color: Tema.surfaceAccent
                padding: 10
                gap: 4
                Etiqueta { text: torvis.tr("chat.you"); size: 11; color: Tema.accent }
                Etiqueta { text: turn.modelData.orden; Layout.fillWidth: true }
            }
            Tarjeta {
                visible: turn.modelData.respuesta !== ""
                padding: 10
                gap: 4
                Etiqueta { text: "Torvis"; size: 11; color: Tema.accent }
                TextEdit {
                    text: turn.modelData.respuesta
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    font.pixelSize: 14
                    color: Tema.text
                    selectionColor: Tema.accent
                    selectedTextColor: Tema.backdrop
                    Layout.fillWidth: true
                }
            }
            Etiqueta {
                visible: turn.modelData.error !== ""
                text: torvis.tr("chat.error") + ": " + turn.modelData.error
                color: Tema.error
                Layout.fillWidth: true
            }
        }
        Etiqueta {
            anchors.centerIn: parent
            width: parent.width * 0.8
            visible: list.count === 0
            horizontalAlignment: Text.AlignHCenter
            color: Tema.muted
            text: torvis.connected ? torvis.tr("history.empty") : torvis.tr("chat.ask_offline")
        }
        Connections {
            target: torvis
            function onChanged() { Qt.callLater(list.positionViewAtEnd) }
        }
    }
    RowLayout {
        spacing: 8
        TextField {
            id: input
            Layout.fillWidth: true
            enabled: torvis.canAsk
            color: Tema.text
            placeholderTextColor: Tema.muted
            font.pixelSize: 14
            padding: 10
            background: Rectangle { radius: 10; color: Tema.surface; border.width: 1; border.color: input.activeFocus ? Tema.accent : Tema.outline }
            placeholderText: torvis.canAsk ? torvis.tr("chat.ask")
                           : torvis.connected ? torvis.tr("chat.ask_busy") : torvis.tr("chat.ask_offline")
            onAccepted: send()
            function send() { if (torvis.ask(text)) text = "" }
        }
        Boton {
            variant: "primary"
            glyph: "send"
            text: torvis.tr("chat.send")
            enabled: torvis.canAsk && input.text.trim() !== ""
            onClicked: input.send()
        }
    }
}
