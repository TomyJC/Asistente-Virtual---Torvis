import QtQuick
import QtQuick.Layouts

Text {
    property int size: 14
    font.pixelSize: Tema.px(size)
    color: Tema.text
    wrapMode: Text.Wrap
    textFormat: Text.PlainText      // lo que dice Torvis nunca se interpreta como HTML
}
