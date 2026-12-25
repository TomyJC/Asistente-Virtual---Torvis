import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 14

    AjusteLista { key: "audio.device"; label: torvis.tr("window.microphone"); fila: ajustes.listas.microfono; libre: true }
    Nota { visible: text !== ""; text: ajustes.listas.microfono_aviso }

    // La sensibilidad, en la misma escala que el medidor: la marca del umbral
    // queda justo encima del deslizador.
    AjusteBarra {
        id: sensitivity
        readonly property bool live: torvis.connected && !torvis.paused && torvis.threshold > 0
        readonly property real level: meter.decibels(torvis.rms)
        readonly property bool loud: level >= position / 100
        key: "audio.threshold"
        label: torvis.tr("listen.sensitivity")
        hint: torvis.tr("listen.sensitivity_hint")
        from: 5
        to: 80
        toPosition: (value) => meter.decibels(Number(value) || 0.008) * 100
        toValue: (position) => Math.pow(10, (position / 100 * 60 - 60) / 20).toFixed(4)
        shown: () => live ? torvis.tr(loud ? "listen.hearing_you" : "listen.quiet") : ""
        shownColor: loud ? Tema.accent : Tema.muted
        Medidor {
            id: meter
            visible: sensitivity.live
            bare: true
            // El deslizador va de 5 a 80, y el medidor, de 0 a 100: se dibuja el mismo tramo.
            from: 0.05
            to: 0.8
            mark: sensitivity.position / 100
            Layout.fillWidth: true
        }
    }
    Linea {}
    AjusteBarra {
        key: "audio.silence"
        label: torvis.tr("settings.silence")
        hint: torvis.tr("listen.silence_hint")
        from: 3
        to: 50
        toPosition: (value) => (Number(value) || 1) * 10
        toValue: (position) => String(position / 10)
        shown: (position) => (position / 10).toLocaleString(Qt.locale(), "f", 1) + " s"
    }
    AjusteBarra {
        key: "audio.conversation"
        label: torvis.tr("settings.conversation")
        hint: torvis.tr("listen.conversation_hint")
        to: 60
        shown: (position) => position === 0 ? torvis.tr("listen.off") : position + " s"
    }
    Linea {}
    AjusteSiNo { key: "audio.interrupt"; label: torvis.tr("settings.interrupt"); hint: torvis.tr("settings.interrupt_hint") }
    AjusteSiNo { key: "audio.vad"; label: torvis.tr("settings.vad"); hint: torvis.tr("settings.vad_hint") }
    AjusteSiNo { visible: !ajustes.windows; key: "audio.echo_cancel"; label: torvis.tr("settings.echo"); hint: torvis.tr("settings.echo_hint") }
    AjusteSiNo { key: "audio.duck"; label: torvis.tr("settings.duck"); hint: torvis.tr("settings.duck_hint") }
    AjusteSiNo { key: "audio.escuchar_equipo"; label: torvis.tr("settings.hear"); hint: torvis.tr("settings.hear_hint") }
    Linea {}
    Huella { Layout.fillWidth: true }
    MasOpciones {
        AjusteLista { key: "whisper.model"; label: torvis.tr("settings.whisper_model"); fila: ajustes.listas.transcripcion; libre: true }
        AjusteLista { key: "whisper.device"; label: torvis.tr("settings.whisper"); fila: ajustes.listas.dispositivo }
    }
}
