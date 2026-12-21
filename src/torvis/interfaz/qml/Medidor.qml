// Nivel del micrófono, de -60 a 0 dB. La marca es el umbral de voz.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: meter
    spacing: 5
    function decibels(rms) { return rms > 0 ? Math.max(0, Math.min(1, (20 * Math.log10(rms) + 60) / 60)) : 0 }
    readonly property real level: decibels(torvis.rms)
    readonly property real mark: decibels(torvis.threshold)
    readonly property bool present: torvis.microphone !== ""
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered
    ToolTip.delay: 600
    ToolTip.text: (present ? torvis.tr("mic.device").replace("{name}", torvis.microphone) + "\n" : "") + torvis.tr("mic.tooltip")
    RowLayout {
        spacing: 6
        Icono { name: meter.present ? "microphone" : "microphone-off"; size: 13; color: meter.present ? Tema.muted : Tema.error }
        Etiqueta {
            text: torvis.tr(meter.present ? "mic.label" : "mic.none")
            size: 11
            color: meter.present ? Tema.muted : Tema.error
            Layout.fillWidth: true
        }
    }
    Rectangle {
        id: track
        Layout.fillWidth: true
        implicitHeight: 6
        radius: 3
        color: Tema.surface
        Rectangle {
            height: parent.height
            radius: 3
            width: parent.width * meter.level
            color: meter.mark > 0 && meter.level >= meter.mark ? Tema.accent : Tema.muted
            Behavior on width { NumberAnimation { duration: 90 } }
        }
        Rectangle { visible: meter.mark > 0; x: parent.width * meter.mark; width: 2; height: parent.height; color: Tema.text }
    }
}
