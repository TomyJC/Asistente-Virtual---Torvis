// La ventana de Torvis: el panel de Noctalia (panel.luau) para cualquier
// escritorio. Todo texto visible pasa por torvis.tr().
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    width: 760
    height: 680
    minimumWidth: 380
    minimumHeight: 440
    title: "Torvis"
    color: Tema.backdrop
    // Listas y menús del estilo Fusion, con los mismos colores.
    palette {
        window: Tema.backdrop; windowText: Tema.text; base: Tema.surface; text: Tema.text
        button: Tema.surface; buttonText: Tema.text; highlight: Tema.accent; highlightedText: Tema.backdrop
        toolTipBase: Tema.surface; toolTipText: Tema.text; placeholderText: Tema.muted; mid: Tema.outline
    }

    property string tab: "home"
    readonly property var look: Tema.look(torvis.state)
    function open(name) { tab = name; if (name === "settings") ajustes.cargar(); if (name === "chat") conversacion.recargar() }

    // Cerrar la oculta: Torvis sigue escuchando.
    onClosing: (close) => { close.accepted = false; root.hide() }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        Etiqueta { text: torvis.tr("brand.name"); size: 24; font.bold: true; color: Tema.accent }

        RowLayout {
            visible: !bienvenida.abierta
            spacing: 4
            Repeater {
                model: [["home", "robot"], ["chat", "message-circle"], ["settings", "settings"]]
                Boton {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    small: true
                    glyph: modelData[1]
                    text: torvis.tr("tab." + modelData[0])
                    selected: root.tab === modelData[0]
                    onClicked: root.open(modelData[0])
                }
            }
        }
        Linea {}

        // La autorización sigue visible en cualquier pestaña.
        Tarjeta {
            visible: torvis.approval !== null && torvis.approval !== undefined
            border.color: Tema.error
            padding: 12
            Etiqueta { text: torvis.tr("approval.title"); font.bold: true; color: Tema.error }
            Etiqueta { text: torvis.approval ? torvis.tr("approval.tool").replace("{tool}", torvis.approval.tool) : ""; size: 12; color: Tema.muted }
            Etiqueta { text: torvis.approval ? torvis.approval.summary : ""; Layout.fillWidth: true }
            Operacion { text: torvis.approval ? torvis.approval.detail : "" }
            RowLayout {
                spacing: 8
                Boton { variant: "outline"; text: torvis.tr("approval.no"); Layout.fillWidth: true; Layout.preferredWidth: 1; onClicked: torvis.answer(false) }
                Boton { variant: "primary"; text: torvis.tr("approval.yes"); Layout.fillWidth: true; Layout.preferredWidth: 1; onClicked: torvis.answer(true) }
            }
        }

        Loader {
            active: bienvenida.abierta
            visible: active
            Layout.fillWidth: true
            Layout.fillHeight: true
            source: "Bienvenida.qml"
        }
        // Al terminarla, a Inicio.
        Connections { target: bienvenida; function onClosed() { root.open("home") } }

        StackLayout {
            visible: !bienvenida.abierta
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: ["home", "chat", "settings"].indexOf(root.tab)
            Inicio {
                onOpenChat: root.open("chat")
                onOpenPrivacy: { settings.section = "privacy"; root.open("settings") }
            }
            Chat {}
            Ajustes { id: settings }
        }

        Etiqueta {
            visible: torvis.error !== "" && (root.tab !== "chat" || bienvenida.abierta)
            text: torvis.error
            color: Tema.error
            maximumLineCount: 2
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        Etiqueta {
            id: notice
            visible: text !== ""
            size: 12
            color: Tema.muted
            Layout.fillWidth: true
            Timer { id: clearNotice; interval: 6000; onTriggered: notice.text = "" }
            Connections {
                target: torvis
                function onNotice(text) { notice.text = text; clearNotice.restart() }
            }
        }

        Linea {}
        RowLayout {
            spacing: 6
            // En Inicio el estado ya está bajo el robot: el pie no lo repite.
            id: footer
            readonly property bool shown: root.tab !== "home" || bienvenida.abierta
            Icono { visible: footer.shown; name: root.look.glyph; size: 15; color: root.look.color }
            Etiqueta { text: footer.shown ? torvis.tr("state." + torvis.state) : ""; size: 11; Layout.fillWidth: true }
            Boton { small: true; text: torvis.tr("service.restart"); enabled: torvis.connected && !torvis.approval; onClicked: ajustes.reiniciarTorvis() }
            Boton { small: true; text: torvis.tr("service.stop"); enabled: torvis.connected; onClicked: ajustes.detenerTorvis() }
        }
    }
}
