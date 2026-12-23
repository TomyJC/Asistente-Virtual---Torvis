import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 14
    AjusteTexto { key: "name"; label: torvis.tr("settings.name") }
    AjusteLista { key: "desktop.browser"; label: torvis.tr("settings.browser"); fila: ajustes.listas.navegador; libre: true }
    Nota { text: ajustes.listas.navegador_aviso }
    AjusteSiNo { visible: ajustes.flotantePosible; key: "desktop.flotante"; label: torvis.tr("settings.floating") }
    MasOpciones {
        AjusteTexto { key: "desktop.system"; label: torvis.tr("settings.system") }
        AjusteTexto { key: "desktop.apps"; label: torvis.tr("settings.apps") }
        Nota { text: torvis.tr("settings.apps_hint") }
        Boton { small: true; glyph: "sparkles"; text: torvis.tr("welcome.reopen"); onClicked: bienvenida.abrir() }
    }
}
