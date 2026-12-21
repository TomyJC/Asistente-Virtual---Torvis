// La ventana de Torvis. Colores de la paleta del sistema (claro u oscuro),
// nunca fijos. Todo texto visible pasa por torvis.tr().
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    width: 420
    height: 640
    minimumWidth: 340
    minimumHeight: 420
    title: "Torvis"
    color: sys.window

    SystemPalette { id: sys; colorGroup: SystemPalette.Active }

    readonly property bool active: ["hearing", "thinking", "speaking", "approval", "enrolling"].indexOf(torvis.state) >= 0
    readonly property int gap: 12
    property bool settings: false

    // Cerrar la oculta: Torvis sigue escuchando.
    onClosing: (close) => { close.accepted = false; root.hide() }

    header: ToolBar {
        // Fusion pinta la barra con otros roles: se fijan los de la ventana.
        palette.window: sys.window
        palette.windowText: sys.windowText
        palette.buttonText: sys.windowText
        palette.button: sys.button
        background: Rectangle { color: sys.window }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: root.gap
            anchors.rightMargin: 4
            spacing: 8

            Rectangle {
                id: dot
                width: 10; height: 10; radius: 5
                color: root.active ? sys.highlight : sys.mid
                Behavior on color { ColorAnimation { duration: 200 } }
                SequentialAnimation on opacity {
                    running: root.active
                    loops: Animation.Infinite
                    alwaysRunToEnd: true
                    NumberAnimation { to: 0.35; duration: 700; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutSine }
                }
            }
            Label {
                text: torvis.tr("state." + torvis.state)
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            ToolButton {
                visible: root.settings
                text: torvis.tr("window.back")
                onClicked: root.settings = false
            }
            ToolButton {
                text: torvis.tr("action.interrupt")
                visible: torvis.busy
                onClicked: torvis.interrupt()
                ToolTip.visible: hovered
                ToolTip.text: torvis.tr("action.interrupt_hint")
            }
            ToolButton {
                text: torvis.tr(torvis.paused ? "action.resume" : "action.pause")
                visible: !root.settings
                enabled: torvis.connected
                onClicked: torvis.togglePause()
            }
            ToolButton {
                text: "⋯"
                visible: !root.settings
                onClicked: more.open()
                Menu {
                    id: more
                    y: parent.height
                    MenuItem {
                        text: torvis.tr("chat.new")
                        enabled: torvis.canAsk && !torvis.paused
                        onTriggered: torvis.newConversation()
                    }
                    MenuItem {
                        text: torvis.tr("tab.settings")
                        onTriggered: { root.settings = true; ajustes.cargar() }
                    }
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.gap
        spacing: root.gap

        // Autorización pendiente: lo primero que se ve.
        Frame {
            visible: torvis.approval !== null && torvis.approval !== undefined
            Layout.fillWidth: true
            background: Rectangle {
                color: sys.base
                border.color: sys.highlight
                border.width: 1
                radius: 6
            }
            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                Label {
                    text: torvis.tr("approval.title")
                    font.weight: Font.DemiBold
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                }
                Label {
                    text: torvis.approval ? torvis.approval.summary : ""
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                }
                Label {
                    text: torvis.approval ? torvis.tr("approval.tool").replace("{tool}", torvis.approval.tool) : ""
                    color: sys.placeholderText
                    font.pointSize: Math.max(7, Qt.application.font.pointSize - 1)
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    Item { Layout.fillWidth: true }
                    Button { text: torvis.tr("approval.no"); onClicked: torvis.answer(false) }
                    Button { text: torvis.tr("approval.yes"); highlighted: true; onClicked: torvis.answer(true) }
                }
                Label {
                    text: torvis.tr("approval.hint")
                    color: sys.placeholderText
                    font.pointSize: Math.max(7, Qt.application.font.pointSize - 1)
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
        }

        Ajustes {
            visible: root.settings
            Layout.fillWidth: true
            Layout.fillHeight: true
        }

        ListView {
            id: list
            visible: !root.settings
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 18
            model: torvis.turns
            ScrollBar.vertical: ScrollBar {}

            delegate: ColumnLayout {
                width: ListView.view.width
                spacing: 4
                Label {
                    visible: modelData.orden !== ""
                    text: torvis.tr("chat.you")
                    color: sys.placeholderText
                    font.pointSize: Math.max(7, Qt.application.font.pointSize - 1)
                }
                Label {
                    visible: modelData.orden !== ""
                    text: modelData.orden
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.bottomMargin: 6
                }
                TextEdit {
                    visible: modelData.respuesta !== ""
                    text: modelData.respuesta
                    readOnly: true
                    selectByMouse: true
                    wrapMode: Text.Wrap
                    color: sys.windowText
                    selectionColor: sys.highlight
                    selectedTextColor: sys.highlightedText
                    font: Qt.application.font
                    Layout.fillWidth: true
                }
                Label {
                    visible: modelData.error !== ""
                    text: torvis.tr("chat.error") + ": " + modelData.error
                    font.italic: true
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }

            Label {
                anchors.centerIn: parent
                width: parent.width * 0.8
                visible: list.count === 0
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: sys.placeholderText
                text: torvis.connected ? torvis.tr("history.empty") : torvis.tr("chat.ask_offline")
            }

            onCountChanged: Qt.callLater(positionViewAtEnd)
            Connections {
                target: torvis
                function onChanged() { Qt.callLater(list.positionViewAtEnd) }
            }
        }

        Label {
            id: notice
            visible: text !== ""
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: sys.placeholderText
            Timer { id: clearNotice; interval: 6000; onTriggered: notice.text = "" }
            Connections {
                target: torvis
                function onNotice(text) { notice.text = text; clearNotice.restart() }
            }
        }

        RowLayout {
            visible: !root.settings
            Layout.fillWidth: true
            spacing: 8
            TextField {
                id: input
                Layout.fillWidth: true
                enabled: torvis.canAsk
                placeholderText: torvis.canAsk ? torvis.tr("chat.ask")
                               : torvis.connected ? torvis.tr("chat.ask_busy") : torvis.tr("chat.ask_offline")
                onAccepted: send()
                function send() { if (torvis.ask(text)) text = "" }
            }
            Button {
                text: torvis.tr("chat.send")
                enabled: torvis.canAsk && input.text.trim() !== ""
                onClicked: input.send()
            }
        }
    }
}
