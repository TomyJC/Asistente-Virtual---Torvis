import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 14
    AjusteTexto { key: "name"; label: torvis.tr("settings.name") }
    AjusteLista { visible: !ajustes.windows; key: "desktop.browser"; label: torvis.tr("settings.browser"); fila: ajustes.listas.navegador; libre: true }
    Nota { visible: !ajustes.windows; text: ajustes.listas.navegador_aviso }
    AjusteLista { key: "desktop.letra"; label: torvis.tr("settings.text_size"); fila: ajustes.listas.letra }
    AjusteSiNo { visible: ajustes.flotantePosible; key: "desktop.flotante"; label: torvis.tr("settings.floating") }
    AjusteSiNo { visible: !ajustes.windows; key: "desktop.botones_web"; label: torvis.tr("settings.web_buttons"); note: torvis.tr("settings.web_buttons_hint") }
    Boton { small: true; glyph: "sparkles"; text: torvis.tr("welcome.reopen"); onClicked: bienvenida.abrir() }
}
