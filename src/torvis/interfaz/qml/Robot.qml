// El robot con la secuencia de su estado (robot/robot.json).
import QtQuick

Item {
    id: robot
    property string state_: "offline"
    readonly property var loop: (torvis.robot[state_] || torvis.robot.listening).loop
    property int frame: 0
    onLoopChanged: { frame = 0; timer.restart() }
    Repeater {
        // Todos cargados de antemano: cambiar de fotograma no parpadea.
        model: torvis.frames
        Image {
            required property string modelData
            anchors.fill: parent
            source: torvis.robotDir + "/cuerpo/torvis-" + modelData + ".png"
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            visible: robot.loop[robot.frame % robot.loop.length][0] === modelData
        }
    }
    Timer {
        id: timer
        readonly property int ms: robot.loop[robot.frame % robot.loop.length][1]
        interval: Math.max(1, ms)
        running: ms > 0 && robot.visible
        onTriggered: { robot.frame = (robot.frame + 1) % robot.loop.length; restart() }
    }
}
