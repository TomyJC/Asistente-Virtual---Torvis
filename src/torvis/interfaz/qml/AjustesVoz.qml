import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 14
    readonly property var voz: ajustes.listas.voz
    readonly property bool azure: voz.servicio === "azure"
    function percent(value) { return parseInt(value) || 0 }
    function signed(n) { return (n > 0 ? "+" : "") + n + "%" }

    Ajuste {
        label: torvis.tr("voices.voice")
        edited: page.voz.editada
        hint: page.voz.pista
        RowLayout {
            spacing: 10
            Lista { fila: page.voz.lista; onPicked: (value) => ajustes.elegirVoz(value); Accessible.name: torvis.tr("voices.voice") }
            Boton {
                variant: "outline"
                glyph: "volume"
                text: torvis.tr(ajustes.probando ? "voice.testing" : "voice.test")
                hint: torvis.tr("voice.test_hint")
                enabled: !ajustes.probando && !torvis.busy && ajustes.lista
                onClicked: ajustes.probarVoz()
            }
        }
    }
    Nota { visible: text !== ""; text: ajustes.muestra }
    Ajuste {
        visible: page.voz.pago
        label: torvis.tr("voices.backup")
        hint: torvis.tr("voices.backup_hint")
        edited: false
        Lista { fila: page.voz.respaldo; onPicked: (value) => ajustes.cambiar("voice.piper_model", value.slice(6)); Accessible.name: torvis.tr("voices.backup") }
    }
    RowLayout {
        visible: page.voz.error !== ""
        Etiqueta { text: page.voz.error; size: 12; color: Tema.error; Layout.fillWidth: true }
        Boton { small: true; text: torvis.tr("voices.retry"); onClicked: ajustes.reintentarElevenlabs() }
    }
    AjusteBarra {
        visible: page.azure
        key: "azure.rate"; label: torvis.tr("settings.rate_label"); from: -99; to: 99
        toPosition: page.percent; toValue: page.signed; shown: page.signed
    }
    AjusteBarra {
        visible: page.azure
        key: "azure.pitch"; label: torvis.tr("settings.pitch_label"); from: -99; to: 99
        toPosition: page.percent; toValue: page.signed; shown: page.signed
    }
    Linea {}
    MasOpciones {
        visible: page.voz.faltan.length > 0
        text: torvis.tr("voices.more_free")
        Repeater {
            model: page.voz.faltan
            RowLayout {
                id: voice
                required property var modelData
                spacing: 10
                Etiqueta { text: voice.modelData.nombre; Layout.fillWidth: true }
                Etiqueta {
                    size: 12
                    color: Tema.muted
                    text: torvis.tr(voice.modelData.alta ? "voices.quality_high" : "voices.quality_medium") + " · "
                          + torvis.tr("voices.size").replace("{mb}", voice.modelData.mb)
                }
                Etiqueta {
                    visible: voice.modelData.bajando
                    size: 12
                    color: Tema.accent
                    text: torvis.tr("voices.downloading").replace("{percent}", voice.modelData.porcentaje)
                }
                Boton {
                    visible: !voice.modelData.bajando
                    small: true
                    variant: "outline"
                    glyph: "download"
                    text: torvis.tr(voice.modelData.error ? "voices.retry" : "voices.download")
                    hint: voice.modelData.error
                    onClicked: ajustes.descargarVoz(voice.modelData.id)
                }
            }
        }
    }
    MasOpciones {
        text: torvis.tr("voices.add_paid")
        // La clave se pega aquí: no se muestra al escribirla y va al llavero, como la de la IA.
        Repeater {
            model: [["azure", "Azure", "azure_key_set", "voices.azure_hint"],
                    ["elevenlabs", "ElevenLabs", "elevenlabs_key_set", "voices.elevenlabs_hint"]]
            ColumnLayout {
                id: service
                required property var modelData
                readonly property bool ready: ajustes.valores[modelData[2]] === true
                readonly property bool azure: modelData[0] === "azure"
                property bool open: false
                Layout.fillWidth: true
                spacing: 6
                RowLayout {
                    spacing: 8
                    ColumnLayout {
                        spacing: 2
                        Etiqueta { text: service.modelData[1]; Layout.fillWidth: true }
                        Nota { text: torvis.tr(service.modelData[3]) }
                    }
                    Etiqueta { visible: service.ready; text: torvis.tr("voices.connected"); size: 12; color: Tema.accent }
                    Boton {
                        visible: !service.open
                        small: true
                        variant: service.ready ? "ghost" : "outline"
                        text: torvis.tr(service.ready ? "voices.change_key" : "voices.add_key")
                        onClicked: { region.text = ajustes.valores["azure.region"] || ""; service.open = true }
                    }
                }
                RowLayout {
                    visible: service.open
                    spacing: 8
                    Campo {
                        id: key
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        placeholderText: torvis.tr("engine.key_placeholder")
                    }
                    Campo {
                        id: region
                        visible: service.azure
                        Layout.preferredWidth: 160
                        placeholderText: torvis.tr("voices.region_placeholder")
                    }
                    Boton { small: true; variant: "ghost"; text: torvis.tr("engine.key_cancel"); onClicked: { key.text = ""; service.open = false } }
                    Boton {
                        small: true
                        variant: "primary"
                        enabled: key.text.trim() !== "" && (!service.azure || region.text.trim() !== "")
                        text: torvis.tr("voices.key_save")
                        onClicked: {
                            ajustes.guardarClaveVoz(service.modelData[0], key.text, region.text)
                            key.text = ""
                            service.open = false
                        }
                    }
                }
            }
        }
        Nota { text: torvis.tr("voices.add_paid_hint_window") }
    }
    MasOpciones {
        visible: page.voz.pago
        AjusteTexto { visible: page.azure; key: "azure.region"; label: torvis.tr("settings.region") }
        AjusteTexto { visible: page.azure; key: "azure.language"; label: torvis.tr("settings.language") }
        AjusteLista { visible: !page.azure; key: "elevenlabs.model"; label: torvis.tr("voices.model"); fila: ajustes.listas.eleven_modelo }
    }
}
