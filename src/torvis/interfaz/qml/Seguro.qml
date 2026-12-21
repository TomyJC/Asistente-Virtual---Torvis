// Un botón que pide confirmación en él mismo antes de quitar algo.
import QtQuick

Boton {
    id: control
    property string label
    property string question: torvis.tr("action.sure")
    property bool sure: false
    signal confirmed()
    text: sure ? question : label
    onClicked: { if (sure) confirmed(); sure = !sure }
    Timer { running: control.sure; interval: 4000; onTriggered: control.sure = false }
}
