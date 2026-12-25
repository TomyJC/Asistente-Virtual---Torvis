// Un ajuste numérico: su valor a la derecha y un deslizador. toPosition pasa
// del valor guardado al del deslizador y toValue, al revés.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: row
    property string key
    property string label
    property string hint
    property int from: 0
    property int to: 100
    property var toPosition: (value) => Number(value)
    property var toValue: (position) => String(position)
    property var shown: (position) => String(position)
    property color shownColor: Tema.accent
    readonly property int position: Math.max(from, Math.min(to, Math.round(toPosition(ajustes.valores[key])) || 0))
    default property alias extra: middle.data
    Layout.fillWidth: true
    spacing: 4
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && !slider.pressed && hint !== ""
    ToolTip.delay: 600
    ToolTip.text: hint
    RowLayout {
        Etiqueta { text: row.label + (row.key in ajustes.borrador ? torvis.tr("settings.modified") : ""); Layout.fillWidth: true }
        Etiqueta { text: row.shown(row.position); size: 13; color: row.shownColor }
    }
    ColumnLayout { id: middle; visible: children.length > 0; Layout.fillWidth: true }
    Slider {
        id: slider
        Layout.fillWidth: true
        Accessible.name: row.label
        Accessible.description: row.hint
        from: row.from
        to: row.to
        stepSize: 1
        value: row.position
        onMoved: ajustes.cambiar(row.key, row.toValue(Math.round(value)))
        background: Rectangle {
            x: slider.leftPadding
            y: slider.topPadding + slider.availableHeight / 2 - 2
            width: slider.availableWidth
            height: 4
            radius: 2
            color: Tema.outline
            Rectangle { width: slider.visualPosition * parent.width; height: 4; radius: 2; color: Tema.accent }
        }
        handle: Rectangle {
            x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
            y: slider.topPadding + slider.availableHeight / 2 - height / 2
            implicitWidth: 16
            implicitHeight: 16
            radius: 8
            color: Tema.accent
            border.width: slider.visualFocus || slider.pressed ? 3 : 0
            border.color: slider.visualFocus ? Tema.text : Tema.primary
        }
    }
}
