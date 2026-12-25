// La ventana de Torvis: el panel de Noctalia (panel.luau) para cualquier
// escritorio. Todo texto visible pasa por torvis.tr().
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    width: 760
    height: 680
    minimumWidth: 340
    minimumHeight: 360
    title: "Torvis"
    color: Tema.backdrop
    // Listas y menús del estilo Fusion, con los mismos colores.
    palette {
        window: Tema.backdrop; windowText: Tema.text; base: Tema.surface; text: Tema.text
        button: Tema.surface; buttonText: Tema.text; highlight: Tema.accent; highlightedText: Tema.backdrop
        toolTipBase: Tema.surface; toolTipText: Tema.text; placeholderText: Tema.muted; mid: Tema.outline
    }

    Binding { target: Tema; property: "escala"; value: ajustes.letra }

    // Al moverse con Tab, lo enfocado se ve: si queda fuera de una página que se desplaza, se desplaza.
    // Con el ratón no: la página se movería bajo el clic.
    onActiveFocusItemChanged: Qt.callLater(reveal)
    function reveal() {
        const item = activeFocusItem
        if (!item || item.focusReason !== Qt.TabFocusReason && item.focusReason !== Qt.BacktabFocusReason) return
        let view = item.parent
        while (view && !(view instanceof Flickable)) view = view.parent
        if (!view || view.contentHeight <= view.height) return
        // Con sitio encima para el nombre del campo.
        const place = item.mapToItem(view.contentItem, 0, 0).y, top = place - Tema.px(34), bottom = place + item.height + 12
        const last = view.originY + view.contentHeight - view.height
        if (top < view.contentY || bottom - top > view.height) view.contentY = Math.max(view.originY, Math.min(last, top))
        else if (bottom > view.contentY + view.height) view.contentY = Math.min(last, bottom - view.height)
    }
    // Al volver de la terminal o del navegador, lo que cambió ya se ve sin pulsar «actualizar».
    onActiveChanged: if (active && (bienvenida.abierta || tab === "settings")) ajustes.alVolver()

    property string tab: "home"
    readonly property var look: Tema.look(torvis.state)
    // La operación exacta y, si su resumen no cupo, también el resumen entero.
    function exact(label) {
        if (!torvis.approval) return ""
        return [label.truncated ? torvis.approval.summary : "", torvis.approval.detail].filter((part) => part).join("\n\n")
    }
    function open(name) { tab = name; if (name === "settings") ajustes.cargar(); if (name === "chat") conversacion.recargar() }

    // Cerrar la oculta: Torvis sigue escuchando.
    onClosing: (close) => { close.accepted = false; root.hide(); torvis.cerrada() }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        Etiqueta { visible: root.height >= Tema.px(520); text: torvis.tr("brand.name"); size: 24; font.bold: true; color: Tema.accent }

        RowLayout {
            visible: !bienvenida.abierta
            spacing: 4
            Repeater {
                model: [["home", "robot"], ["chat", "message-circle"], ["settings", "settings"]]
                Boton {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: root.width >= Tema.px(480) ? 1 : implicitWidth
                    small: true
                    glyph: root.width >= Tema.px(360) ? modelData[1] : ""      // sin sitio, antes el nombre que el dibujo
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
            Accessible.role: Accessible.AlertMessage
            Accessible.name: torvis.tr("approval.title") + (torvis.approval ? ": " + torvis.approval.summary : "")
            border.color: Tema.error
            padding: 12
            Etiqueta { text: torvis.tr("approval.title"); font.bold: true; color: Tema.error }
            Etiqueta { text: torvis.approval ? torvis.tr("approval.tool").replace("{tool}", torvis.approval.tool) : ""; size: 12; color: Tema.muted }
            // Lo largo se recorta aquí y se lee entero debajo, donde se desplaza: los botones no se van nunca.
            Etiqueta { id: summary; text: torvis.approval ? torvis.approval.summary : ""; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true }
            Operacion { most: Math.max(64, Math.min(160, root.height / 4)); text: root.exact(summary) }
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
            Layout.minimumHeight: 0
            clip: true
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
            size: 13
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
            Layout.fillWidth: true
            // Un texto largo necesita más tiempo para leerse.
            Timer { id: clearNotice; interval: Math.max(6000, notice.text.length * 90); onTriggered: notice.text = "" }
            Connections {
                target: torvis
                function onNotice(text) { notice.text = text; clearNotice.restart() }
            }
        }

        // En una ventana baja, el sitio es para la página o para los botones de una pregunta.
        Linea { visible: footer.visible }
        RowLayout {
            visible: root.height >= Tema.px(torvis.approval ? 480 : 370)
            spacing: 6
            // En Inicio el estado ya está bajo el robot: el pie no lo repite.
            id: footer
            readonly property bool shown: root.tab !== "home" || bienvenida.abierta
            Icono { visible: footer.shown; name: root.look.glyph; size: 15; color: root.look.color }
            Etiqueta { text: footer.shown ? torvis.tr("state." + torvis.state) : ""; size: 11; Layout.fillWidth: true }
            Boton { small: true; text: torvis.tr("service.restart"); enabled: torvis.connected && !torvis.approval; onClicked: ajustes.reiniciarTorvis() }
            // Dos toques: apagado, Torvis ya no se puede volver a encender desde aquí.
            Seguro { small: true; label: torvis.tr("service.stop"); question: torvis.tr("window.stop_sure"); enabled: torvis.connected; onConfirmed: ajustes.detenerTorvis() }
        }
    }
}
