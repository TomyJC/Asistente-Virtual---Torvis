import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 14

    Nota { text: torvis.tr("shortcuts.hint") }
    AjusteLista { key: "shortcuts.ventana"; label: torvis.tr("shortcut.ventana"); fila: ajustes.listas.atajos.letras.ventana }
    AjusteLista { key: "shortcuts.pausa"; label: torvis.tr("shortcut.pausa"); fila: ajustes.listas.atajos.letras.pausa }
    AjusteLista { key: "shortcuts.callar"; label: torvis.tr("shortcut.callar"); fila: ajustes.listas.atajos.letras.callar }
    AjusteLista { key: "shortcuts.equipo"; label: torvis.tr("shortcut.equipo"); fila: ajustes.listas.atajos.letras.equipo }
    Nota { visible: ajustes.listas.atajos.windows; text: torvis.tr("shortcuts.windows_hint") }
}
