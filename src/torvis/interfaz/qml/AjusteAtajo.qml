// Un atajo: sus teclas dibujadas y «Cambiar», que espera la combinación que se pulse.
// Donde lo pone el usuario, también la línea para su configuración.
import QtQuick
import QtQuick.Layouts

Ajuste {
    id: row
    property string name
    readonly property var fila: ajustes.listas.atajos[name]
    readonly property bool recording: ajustes.atajo.id === name
    readonly property var shown: recording ? ajustes.atajo.teclas : fila.teclas
    key: `shortcuts.${name}`
    label: torvis.tr("shortcut." + name)

    RowLayout {
        visible: !ajustes.listas.atajos_solo_orden
        spacing: 6
        Rectangle {
            id: box
            Layout.fillWidth: true
            implicitHeight: Tema.px(40)
            radius: 10
            color: Tema.surface
            border.width: row.recording ? 2 : 1
            border.color: row.recording ? Tema.accent : Tema.outline
            focus: row.recording
            Accessible.role: Accessible.StaticText
            Accessible.name: row.label + ": " + (row.shown.join(" + ") || empty.text)

            // Todo lo que se pulse es el atajo, también Tab, Enter o Ctrl + algo.
            Keys.onShortcutOverride: (event) => event.accepted = row.recording
            Keys.onPressed: (event) => {
                if (!row.recording) return
                event.accepted = true
                if (event.isAutoRepeat) return
                if (event.key === Qt.Key_Escape) ajustes.dejarAtajo()
                else ajustes.teclaAtajo(event.key, event.modifiers, event.nativeScanCode)
            }
            // Se soltaron sin terminar la combinación: deja de enseñarlas.
            Keys.onReleased: (event) => {
                if (row.recording && !event.isAutoRepeat && row.shown.length > 0) ajustes.teclaAtajo(0, event.modifiers, 0)
            }
            onActiveFocusChanged: if (!activeFocus && row.recording) ajustes.dejarAtajo()
            Component.onDestruction: if (row.recording) ajustes.dejarAtajo()

            Row {
                anchors.verticalCenter: parent.verticalCenter
                x: 10
                spacing: 5
                Repeater {
                    model: row.shown
                    Rectangle {
                        id: cap
                        required property string modelData
                        width: Math.max(Tema.px(26), letter.implicitWidth + 14)
                        height: Tema.px(26)
                        radius: 6
                        color: Tema.selected
                        Etiqueta { id: letter; anchors.centerIn: parent; text: cap.modelData; size: 12; font.bold: true }
                    }
                }
            }
            Etiqueta {
                id: empty
                visible: row.shown.length === 0
                anchors.verticalCenter: parent.verticalCenter
                x: 12
                text: torvis.tr(row.recording ? "shortcuts.press" : "shortcuts.none")
                color: Tema.muted
            }
        }
        Boton {
            variant: "outline"
            text: torvis.tr(row.recording ? "shortcuts.cancel" : "shortcuts.change")
            focusPolicy: Qt.NoFocus
            enabled: !ajustes.guardando
            onClicked: {
                if (row.recording) { ajustes.dejarAtajo(); return }
                ajustes.grabarAtajo(row.name)
                box.forceActiveFocus()
            }
        }
        Boton {
            visible: !row.recording && !row.fila.serie
            glyph: "refresh"
            hint: torvis.tr("shortcuts.reset")
            onClicked: ajustes.restaurarAtajo(row.name)
        }
        Boton {
            visible: !row.recording && row.fila.teclas.length > 0
            glyph: "x"
            hint: torvis.tr("shortcuts.remove")
            onClicked: ajustes.quitarAtajo(row.name)
        }
    }
    Etiqueta {
        visible: row.recording && text !== ""
        text: row.recording ? ajustes.atajo.error : ""
        size: 12
        color: Tema.error
        Layout.fillWidth: true
    }
    RowLayout {
        visible: !!row.fila.linea && !row.recording
        spacing: 6
        Etiqueta {
            text: row.fila.linea || ""
            size: 11
            font.family: torvis.mono
            color: Tema.muted
            wrapMode: Text.WrapAnywhere
            Layout.fillWidth: true
        }
        Copiar { content: row.fila.linea || ""; hint: torvis.tr("shortcuts.copy"); Layout.alignment: Qt.AlignTop }
    }
}
