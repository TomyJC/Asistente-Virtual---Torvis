// Moodle: sus ajustes van al borrador, como los de las demás secciones.
import QtQuick
import QtQuick.Layouts

Dialogo {
    titulo: torvis.tr("settings.moodle")
    texto: torvis.tr("settings.moodle_hint")
    onBack: integraciones.cerrar()
    AjusteTexto { key: "moodle.url"; label: torvis.tr("settings.moodle_url") }
    Nota { text: torvis.tr("settings.moodle_login_hint") }
    RowLayout { Copiar { text: "torvis md login"; content: text; hint: torvis.tr("voices.copy_command") } }
    MasOpciones {
        AjusteTexto { key: "moodle.folder"; label: torvis.tr("settings.moodle_folder") }
        AjusteSiNo { key: "moodle.auto"; label: torvis.tr("settings.moodle_auto"); note: torvis.tr("settings.moodle_auto_hint") }
        AjusteSiNo { key: "moodle.unzip"; label: torvis.tr("settings.moodle_unzip"); note: torvis.tr("settings.moodle_unzip_hint") }
    }
    Nota { visible: !bienvenida.abierta; text: torvis.tr("integ.moodle_save") }
}
