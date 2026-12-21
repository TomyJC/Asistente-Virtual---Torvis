// La extensión del navegador: prepararla y los pasos para añadirla.
import QtQuick
import QtQuick.Layouts

Dialogo {
    id: page
    readonly property var d: integraciones.navegador
    readonly property bool steps: d.preparada && !d.conectada
    readonly property bool oneClick: d.firmada && d.firefox !== ""
    titulo: torvis.tr("browser.title")
    texto: torvis.tr("browser.description")
    onBack: integraciones.cerrar()

    Nota { visible: !page.d.preparada; text: torvis.tr("browser.safety") }
    Recuadro { visible: page.d.preparada; text: torvis.tr(page.d.conectada ? "browser.connected" : "browser.waiting") }
    ColumnLayout {
        visible: page.steps
        spacing: 6
        Etiqueta { text: "Chrome, Chromium, Brave, Edge, Vivaldi"; font.bold: true }
        Nota { text: torvis.tr("browser.chrome_steps") }
        RowLayout { Copiar { text: torvis.tr("browser.copy_folder"); content: page.d.carpeta; hint: page.d.carpeta } }
    }
    ColumnLayout {
        visible: page.steps || page.d.preparada && page.oneClick
        spacing: 6
        Etiqueta { text: "Firefox, Zen, LibreWolf"; font.bold: true }
        Nota {
            text: page.oneClick ? torvis.tr("browser.firefox_install").replace("{name}", page.d.firefox)
                                : torvis.tr(page.d.firmada ? "browser.firefox_open" : "browser.firefox_steps")
        }
        RowLayout {
            Copiar { visible: !page.oneClick; text: torvis.tr("browser.copy_file"); content: page.d.archivo; hint: page.d.archivo }
            Boton {
                visible: page.oneClick
                variant: "outline"
                glyph: "download"
                text: torvis.tr("browser.install").replace("{name}", page.d.firefox)
                enabled: !integraciones.ocupado
                onClicked: integraciones.instalarNavegador()
            }
        }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        Seguro {
            visible: page.d.preparada
            variant: "outline"
            label: torvis.tr("browser.remove")
            enabled: !integraciones.ocupado
            onConfirmed: integraciones.quitarNavegador()
        }
        Boton {
            variant: "primary"
            text: torvis.tr(page.d.preparada ? "browser.check" : "browser.prepare")
            enabled: !integraciones.ocupado
            onClicked: page.d.preparada ? ajustes.cargar() : integraciones.prepararNavegador()
        }
    }
}
