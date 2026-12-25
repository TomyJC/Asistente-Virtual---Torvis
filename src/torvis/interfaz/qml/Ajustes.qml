// Ajustes, como en el panel de Noctalia: las secciones a la izquierda, sus
// campos y, al pie, lo que falta por guardar.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GridLayout {
    id: page
    property string section: "personal"
    readonly property bool wide: width >= Tema.px(520)
    readonly property bool low: height < Tema.px(300)       // baja: el sitio, para los campos
    columns: wide ? 3 : 1
    columnSpacing: 18
    rowSpacing: 10

    readonly property var sections: ["personal", "voice", "listen", "shortcuts", "agent", "connectors", "privacy"]
    ColumnLayout {
        visible: page.wide
        spacing: 5
        Layout.alignment: Qt.AlignTop
        Layout.fillWidth: false
        Layout.preferredWidth: Tema.px(150)
        Repeater {
            model: page.sections
            Boton {
                required property string modelData
                Layout.fillWidth: true
                alignLeft: true
                text: torvis.tr("section." + modelData)
                selected: page.section === modelData
                onClicked: page.section = modelData
            }
        }
    }
    // En estrecho, una lista: siete botones se comían la mitad de la ventana.
    Lista {
        visible: !page.wide
        Accessible.name: torvis.tr("tab.settings")
        fila: ({ opciones: page.sections.map((name) => ({ value: name, label: torvis.tr("section." + name) })),
                 actual: page.sections.indexOf(page.section) })
        onPicked: (value) => page.section = value
    }
    Rectangle { visible: page.wide; Layout.fillHeight: true; implicitWidth: 1; color: Tema.outline }

    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 10
        Etiqueta { visible: page.wide; text: torvis.tr("section." + page.section); size: 18; font.bold: true }
        RowLayout {
            visible: !page.low
            Nota { text: page.section === "shortcuts" ? ajustes.listas.atajos_pista : torvis.tr(({ agent: "settings.apply_hint_agent", connectors: "integ.subtitle" })[page.section] || "settings.apply_hint") }
            Boton { small: true; glyph: "refresh"; hint: torvis.tr("discovery.refresh"); onClicked: ajustes.cargar() }
        }
        Nota { visible: !ajustes.lista; text: torvis.tr("settings.loading") }
        Flickable {
            id: scroller
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: fields.height + 4
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Loader {
                id: fields
                width: scroller.width - 14
                active: ajustes.lista
                source: ({ personal: "AjustesPersonal.qml", voice: "AjustesVoz.qml", listen: "AjustesEscucha.qml", shortcuts: "AjustesAtajos.qml",
                           agent: "AjustesAsistente.qml", connectors: "AjustesIntegraciones.qml",
                           privacy: "AjustesPrivacidad.qml" })[page.section]
                onLoaded: scroller.contentY = 0
            }
            Connections {
                target: fields.item
                ignoreUnknownSignals: true
                function onToTop() { scroller.contentY = 0 }
                function onVerNavegador() {
                    integraciones.abrir("navegador", "")
                    page.section = "connectors"
                }
            }
        }
        Etiqueta { visible: text !== ""; text: ajustes.fallo; color: Tema.error; Layout.fillWidth: true }
        RowLayout {
            visible: ajustes.reiniciar
            spacing: 8
            Nota { text: torvis.tr("settings.restart_hint") }
            Boton { small: true; variant: "outline"; text: torvis.tr("action.restart"); enabled: !ajustes.guardando; onClicked: ajustes.reiniciarTorvis() }
        }
        Nota { visible: ajustes.pendientes > 0; text: torvis.tr("settings.pending").replace("{count}", ajustes.pendientes) }
        RowLayout {
            visible: !page.low || ajustes.pendientes > 0
            spacing: 8
            Boton {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                text: torvis.tr("action.discard")
                enabled: !ajustes.guardando && ajustes.pendientes > 0
                onClicked: ajustes.descartar()
            }
            Boton {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                variant: "primary"
                glyph: "device-floppy"
                text: torvis.tr(ajustes.guardando ? "settings.saving" : "action.save")
                enabled: !ajustes.guardando && ajustes.pendientes > 0
                onClicked: ajustes.guardar()
            }
        }
    }
}
