// Ajustes imprescindibles para usar Torvis sin Noctalia. Cada elección se
// guarda al momento; lo que necesita reiniciar lo dice abajo.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: page
    contentWidth: availableWidth

    SystemPalette { id: sys; colorGroup: SystemPalette.Active }

    component Fila: ColumnLayout {
        id: row
        property string name
        property string label
        readonly property var data_: ajustes.filas[name]
        Layout.fillWidth: true
        spacing: 4
        Label { text: row.label; Layout.fillWidth: true; elide: Text.ElideRight }
        ComboBox {
            id: box
            Layout.fillWidth: true
            wheelEnabled: false     // girar la rueda al pasar por encima no cambia nada
            textRole: "label"
            model: row.data_.opciones
            enabled: count > 0
            currentIndex: row.data_.actual
            displayText: count > 0 ? currentText : ajustes.cargando ? "…" : "—"
            onActivated: (index) => ajustes.elegir(row.name, index)
            // Elegir rompe el enlace de currentIndex: se rehace con cada cambio.
            Connections {
                target: ajustes
                function onChanged() { box.currentIndex = Qt.binding(() => row.data_.actual) }
            }
        }
    }

    ColumnLayout {
        width: page.availableWidth
        spacing: 16

        Fila { name: "servicio"; label: torvis.tr("window.ai") }
        Fila { name: "modelo"; label: torvis.tr("voices.model") }
        Label {
            visible: !ajustes.cargando && ajustes.filas.servicio.opciones.length === 0
            text: torvis.tr("window.ai_none")
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Fila { name: "microfono"; label: torvis.tr("window.microphone") }
        Fila { name: "transcripcion"; label: torvis.tr("settings.whisper_model") }
        Fila { name: "voz"; label: torvis.tr("voices.voice") }

        RowLayout {
            visible: ajustes.reiniciar
            Layout.fillWidth: true
            spacing: 8
            Label {
                text: torvis.tr("settings.restart_hint")
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            Button {
                text: torvis.tr("action.restart")
                onClicked: ajustes.reiniciarTorvis()
            }
        }
    }
}
