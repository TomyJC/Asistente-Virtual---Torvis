// Moodle: sus ajustes van al borrador, como los de las demás secciones.
import QtQuick
import QtQuick.Layouts

Dialogo {
    titulo: torvis.tr("settings.moodle")
    texto: torvis.tr("settings.moodle_hint")
    onBack: integraciones.cerrar()
    AjusteTexto { key: "moodle.url"; label: torvis.tr("settings.moodle_url") }
    // El inicio de sesión abre su propia ventana del navegador; aquí no pasa ninguna clave.
    Tarjeta {
        RowLayout {
            spacing: 12
            Icono {
                name: ({ espera: "refresh", hecha: "check" })[integraciones.moodle.estado] || "lock"
                color: Tema.accent
            }
            ColumnLayout {
                spacing: 2
                Etiqueta { text: integraciones.moodle.texto; Layout.fillWidth: true }
                Etiqueta {
                    visible: text !== ""
                    text: integraciones.moodle.error
                    color: Tema.error
                    Layout.fillWidth: true
                }
            }
        }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        Boton {
            visible: integraciones.moodle.estado !== "sin_url" && integraciones.moodle.estado !== "espera"
            variant: integraciones.moodle.conectada ? "outline" : "primary"
            text: integraciones.moodle.boton
            enabled: !integraciones.ocupado
            onClicked: integraciones.iniciarMoodle()
        }
        Seguro {
            visible: integraciones.moodle.conectada && integraciones.moodle.estado !== "espera"
            variant: "outline"
            label: torvis.tr("integ.moodle_logout")
            enabled: !integraciones.ocupado
            onConfirmed: integraciones.cerrarMoodle()
        }
    }
    MasOpciones {
        AjusteTexto { key: "moodle.folder"; label: torvis.tr("settings.moodle_folder") }
        AjusteSiNo { key: "moodle.auto"; label: torvis.tr("settings.moodle_auto"); note: torvis.tr("settings.moodle_auto_hint") }
        AjusteSiNo { key: "moodle.unzip"; label: torvis.tr("settings.moodle_unzip"); note: torvis.tr("settings.moodle_unzip_hint") }
    }
    Nota { visible: !bienvenida.abierta; text: torvis.tr("integ.moodle_save") }
}
