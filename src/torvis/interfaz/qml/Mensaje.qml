// Un mensaje: lo tuyo a la derecha y tan ancho como el texto; las respuestas,
// a todo el ancho, con formato, código con colores y botones de copiar.
import QtQuick
import QtQuick.Layouts

Item {
    id: message
    property var fila
    property bool copyable: true
    readonly property bool plain: fila.propio || fila.fallo
    implicitHeight: bubble.height

    component Texto: TextEdit {
        readOnly: true
        selectByMouse: true
        wrapMode: TextEdit.Wrap
        font.pixelSize: Tema.px(14)
        color: Tema.text
        selectionColor: Tema.accent
        selectedTextColor: Tema.backdrop
        Layout.fillWidth: true
    }

    // Lo que ocuparía el texto en una sola línea.
    Text { id: ruler; visible: false; text: message.fila.texto; textFormat: Text.PlainText; font.pixelSize: Tema.px(14) }

    Rectangle {
        id: bubble
        width: message.fila.propio ? Math.min(message.width, Math.max(90, ruler.implicitWidth + 28)) : message.width
        height: column.implicitHeight + 16
        anchors.right: parent.right
        radius: 12
        color: message.fila.propio ? Tema.surface : Tema.surfaceAccent
        border.width: message.fila.fallo ? 1 : 0
        border.color: Tema.error

        ColumnLayout {
            id: column
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 8; leftMargin: 12; rightMargin: 12 }
            spacing: 4
            RowLayout {
                spacing: 6
                Etiqueta {
                    text: message.fila.quien
                    size: 11
                    font.bold: true
                    color: message.fila.propio ? Tema.muted : Tema.accent
                    Layout.fillWidth: true
                }
                Copiar { visible: message.copyable && !message.plain; content: message.fila.texto; hint: torvis.tr("copy.message") }
            }
            Loader {
                active: message.plain
                visible: active
                Layout.fillWidth: true
                sourceComponent: Texto {
                    text: message.fila.texto
                    textFormat: TextEdit.PlainText
                    color: message.fila.fallo ? Tema.error : Tema.text
                }
            }
            Repeater {
                model: message.plain ? [] : conversacion.partes(message.fila.texto, Tema.dark)
                Loader {
                    required property var modelData
                    Layout.fillWidth: true
                    sourceComponent: modelData.codigo ? code : prose
                    Component { id: prose; Texto { text: modelData.html; textFormat: TextEdit.RichText } }
                    Component {
                        id: code
                        Rectangle {
                            implicitHeight: block.implicitHeight + 12
                            radius: 8
                            color: Tema.backdrop
                            ColumnLayout {
                                id: block
                                anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 6; leftMargin: 10; rightMargin: 10 }
                                spacing: 2
                                RowLayout {
                                    Etiqueta { text: modelData.lenguaje || torvis.tr("chat.code"); size: 11; color: Tema.muted; Layout.fillWidth: true }
                                    Copiar { visible: message.copyable; text: torvis.tr("copy.code"); content: modelData.texto; hint: torvis.tr("copy.code_hint") }
                                }
                                Texto { text: modelData.html; textFormat: TextEdit.RichText; wrapMode: TextEdit.WrapAnywhere; font.pixelSize: Tema.px(12) }
                            }
                        }
                    }
                }
            }
            Repeater {
                model: message.plain || !message.copyable ? [] : conversacion.cortos(message.fila.texto)
                Copiar {
                    required property string modelData
                    text: modelData.length > 48 ? modelData.slice(0, 47) + "…" : modelData
                    content: modelData
                    hint: torvis.tr("copy.inline_hint")
                }
            }
        }
    }
}
