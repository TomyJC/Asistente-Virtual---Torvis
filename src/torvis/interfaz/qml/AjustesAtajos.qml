import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 14
    Repeater {
        model: ["ventana", "pausa", "callar", "equipo"]
        AjusteAtajo { required property string modelData; name: modelData; Layout.fillWidth: true }
    }
}
