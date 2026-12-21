// La huella de voz: usarla, grabarla y lo exigente que es.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 14
    readonly property var huella: ajustes.listas.huella
    readonly property bool canRecord: torvis.canAsk && !torvis.paused

    RowLayout {
        visible: !page.huella.disponible
        Etiqueta { text: torvis.tr("settings.voiceprint"); Layout.fillWidth: true }
        Etiqueta { text: torvis.tr("settings.voiceprint_unavailable"); size: 12; color: Tema.muted }
    }
    ColumnLayout {
        visible: page.huella.disponible
        spacing: 14
        AjusteSiNo {
            key: "audio.voiceprint"
            label: torvis.tr("settings.voiceprint_use")
            hint: torvis.tr(page.huella.configurada ? "settings.voiceprint_ready" : "settings.voiceprint_none")
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Boton {
                small: true
                variant: "outline"
                glyph: "fingerprint"
                enabled: page.canRecord
                text: torvis.tr(page.huella.configurada ? "action.voiceprint_redo" : "action.voiceprint_setup")
                hint: torvis.tr("settings.voiceprint_how")
                onClicked: torvis.enroll(false)
            }
            Boton {
                visible: page.huella.configurada
                small: true
                glyph: "map-pin"
                enabled: page.canRecord
                text: torvis.tr("action.voiceprint_add")
                hint: torvis.tr("settings.voiceprint_positions")
                onClicked: torvis.enroll(true)
            }
        }
        AjusteLista {
            key: "audio.voiceprint_strictness"
            label: torvis.tr("settings.voiceprint_strictness")
            hint: torvis.tr("settings.voiceprint_strictness_hint")
            fila: ajustes.listas.exigencia
        }
    }
}
