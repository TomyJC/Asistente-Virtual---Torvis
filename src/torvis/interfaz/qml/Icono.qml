import QtQuick

Text {
    property string name
    property int size: 16
    text: Tema.glyphs[name] || ""
    font.family: Tema.font.name
    font.pixelSize: Tema.px(size)
    color: Tema.text
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
}
