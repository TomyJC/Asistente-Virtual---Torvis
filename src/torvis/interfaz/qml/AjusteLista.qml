// Una lista; con libre, también un valor escrito a mano.
import QtQuick
import QtQuick.Layouts

Ajuste {
    id: row
    property var fila
    property bool libre: false
    property bool custom: false
    readonly property string mark: "\u0000libre"
    Lista {
        Accessible.name: row.label
        fila: row.libre ? { opciones: row.fila.opciones.concat([{ value: row.mark, label: torvis.tr("choice.custom") }]),
                            actual: row.custom ? row.fila.opciones.length : row.fila.actual } : row.fila
        onPicked: (value) => {
            row.custom = value === row.mark
            if (!row.custom) ajustes.cambiar(row.key, value)
        }
    }
    Loader {
        active: row.custom
        visible: active
        Layout.fillWidth: true
        sourceComponent: AjusteTexto { key: row.key; label: torvis.tr("choice.custom_value"); edited: false }
    }
}
