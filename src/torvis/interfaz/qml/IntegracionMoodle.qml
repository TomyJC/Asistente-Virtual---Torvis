// Moodle: sus ajustes van al borrador, como los de las demás secciones.
import QtQuick
import QtQuick.Layouts

Dialogo {
    titulo: torvis.tr("settings.moodle")
    texto: torvis.tr("settings.moodle_hint")
    onBack: integraciones.cerrar()
    AjusteTexto { key: "moodle.url"; label: torvis.tr("settings.moodle_url") }
    // La sesión se abre en la dirección guardada: sin ella, no hay dónde entrar.
    readonly property bool saved: !!ajustes.valores["moodle.url"] && !("moodle.url" in ajustes.borrador)
    Nota { text: torvis.tr(saved ? "settings.moodle_login_hint" : "window.moodle_save_first") }
    Orden { text: "torvis md login"; ready: parent.parent.saved }
    MasOpciones {
        AjusteTexto { key: "moodle.folder"; label: torvis.tr("settings.moodle_folder") }
        AjusteSiNo { key: "moodle.auto"; label: torvis.tr("settings.moodle_auto"); note: torvis.tr("settings.moodle_auto_hint") }
        AjusteSiNo { key: "moodle.unzip"; label: torvis.tr("settings.moodle_unzip"); note: torvis.tr("settings.moodle_unzip_hint") }
    }
    Nota { visible: !bienvenida.abierta; text: torvis.tr("integ.moodle_save") }
}
