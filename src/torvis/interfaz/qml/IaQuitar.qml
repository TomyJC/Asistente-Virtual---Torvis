import QtQuick

Seguro {
    property string provider
    small: true
    label: torvis.tr("engine.disconnect")
    question: torvis.tr("engine.disconnect_sure")
    onConfirmed: ajustes.desconectar(provider)
}
