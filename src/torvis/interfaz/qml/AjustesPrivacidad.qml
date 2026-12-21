import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 14
    AjusteSiNo { key: "history.enabled"; label: torvis.tr("settings.history"); note: torvis.tr("settings.history_hint") }
    Nota { text: torvis.tr("settings.privacy_hint") }
    Tarjeta {
        padding: 12
        border.width: 0
        Etiqueta { text: torvis.tr("settings.memory"); font.bold: true }
        Nota { text: torvis.tr("settings.memory_hint") }
    }
}
