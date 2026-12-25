// Nivel del micrófono, de -60 a 0 dB. La marca es el umbral de voz.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: meter
    spacing: 5
    function decibels(rms) { return rms > 0 ? Math.max(0, Math.min(1, (20 * Math.log10(rms) + 60) / 60)) : 0 }
    readonly property real level: decibels(torvis.rms)
    property real mark: decibels(torvis.threshold)
    property bool bare: false       // solo la barra, sin el nombre del micrófono
    property color back: Tema.surface       // el fondo de la barra; en una tarjeta, otro para que se vea
    property real from: 0           // el tramo de la escala que se dibuja
    property real to: 1
    function place(value) { return Math.max(0, Math.min(1, (value - from) / (to - from))) }
    // Al arrancar todavía no lo ha abierto: no es que falte.
    readonly property bool present: torvis.microphone !== "" || torvis.state === "starting"
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && !bare
    ToolTip.delay: 600
    ToolTip.text: (torvis.microphone !== "" ? torvis.tr("mic.device").replace("{name}", torvis.microphone) + "\n" : "") + torvis.tr("mic.tooltip")
    RowLayout {
        visible: !meter.bare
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
        color: meter.back
        Rectangle {
            height: parent.height
            radius: 3
            width: parent.width * meter.place(meter.level)
            color: meter.mark > 0 && meter.level >= meter.mark ? Tema.accent : Tema.muted
            Behavior on width { NumberAnimation { duration: 90 } }
        }
        Rectangle { visible: meter.mark > 0; x: (parent.width - width) * meter.place(meter.mark); width: 2; height: parent.height; color: Tema.text }
    }
}
