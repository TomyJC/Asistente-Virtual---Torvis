// Conectar un servicio de IA y la espera mientras se entra en él. Lo usan
// Asistente y la bienvenida.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    readonly property var vista: ajustes.iaVista
    visible: vista.vista === "conectar" || vista.vista === "espera"

    // --- conectar un servicio
    ColumnLayout {
        visible: page.vista.vista === "conectar"
        spacing: 12
        IaCabecera {}
        Nota { visible: text !== ""; text: page.vista.nota || "" }
        Repeater {
            model: page.vista.vista === "conectar" ? page.vista.filas : []
            GridLayout {
                id: service
                required property var modelData
                // En una ventana estrecha, los botones pasan debajo.
                readonly property bool wide: page.width >= Tema.px(420)
                columns: wide ? 4 : 3
                columnSpacing: 8
                rowSpacing: 4
                ColumnLayout {
                    spacing: 2
                    Layout.columnSpan: service.wide ? 1 : 3
                    Etiqueta { text: service.modelData.nombre; font.bold: true; Layout.fillWidth: true }
                    Nota { text: service.modelData.pista }
                }
                Etiqueta { visible: service.modelData.conectado; text: torvis.tr("voices.connected"); size: 12; color: Tema.accent }
                Boton {
                    visible: service.modelData.boton !== ""
                    small: true
                    variant: service.modelData.conectado ? "ghost" : "outline"
                    text: service.modelData.boton
                    onClicked: ajustes.conectar(service.modelData.id)
                }
                IaQuitar { visible: service.modelData.quitar; provider: service.modelData.id }
            }
        }
    }

    // --- esperando al navegador o a la terminal
    ColumnLayout {
        visible: page.vista.vista === "espera"
        spacing: 12
        IaCabecera {}
        Recuadro { text: page.vista.texto || "" }
        TextEdit {
            visible: text !== ""
            text: page.vista.codigo || ""
            readOnly: true
            selectByMouse: true
            font { pixelSize: Tema.px(22); bold: true }
            color: Tema.text
            selectionColor: Tema.accent
        }
        Flow {
            visible: !!page.vista.direccion
            Layout.fillWidth: true
            spacing: 8
            Copiar { variant: "outline"; text: page.vista.codigo || ""; content: page.vista.codigo || "" }
            Copiar { text: page.vista.direccion || ""; content: page.vista.direccion || "" }
        }
        Repeater {
            model: page.vista.notas || []
            Nota { required property string modelData; text: modelData }
        }
        Nota { visible: page.vista.cuenta === true; text: torvis.tr("window.browser_trouble") }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Boton { visible: page.vista.cuenta === true; variant: "outline"; text: torvis.tr("integ.retry"); enabled: page.vista.empezado === true; onClicked: ajustes.reintentar() }
            Boton { text: torvis.tr("engine.key_cancel"); onClicked: ajustes.volver() }
        }
    }
}
