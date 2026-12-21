// El diálogo abierto de una integración, si hay alguno.
import QtQuick

Loader {
    visible: active
    active: integraciones.vista !== ""
    source: ({ cuenta: "IntegracionCuenta.qml", navegador: "IntegracionNavegador.qml", moodle: "IntegracionMoodle.qml",
               elegir: "IntegracionElegir.qml", mcp: "IntegracionMcp.qml" })[integraciones.vista] || ""
}
