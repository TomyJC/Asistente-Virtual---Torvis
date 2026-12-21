import QtQuick
import QtQuick.Layouts

Ajuste {
    id: row
    property string placeholder
    function plain(value) {
        return value === undefined || value === null ? "" : Array.isArray(value) ? value.join(", ") : String(value)
    }
    Campo {
        id: field
        Layout.fillWidth: true
        placeholderText: row.placeholder
        Accessible.name: row.label
        text: row.plain(ajustes.valores[row.key])
        onTextEdited: ajustes.cambiar(row.key, text)
    }
}
