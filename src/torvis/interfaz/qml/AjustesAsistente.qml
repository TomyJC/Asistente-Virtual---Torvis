// Asistente: la IA en uso y, en su sitio, el selector de modelos o la
// conexión de un servicio mientras están abiertos.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 14
    readonly property var ia: ajustes.ia
    readonly property var vista: ajustes.iaVista
    signal toTop()
    signal verNavegador()       // Integraciones → Navegador
    onVistaChanged: if (vista.titulo !== title) { title = vista.titulo || ""; toTop() }
    property string title: ""

    component Plan: RowLayout {
        spacing: 8
        Etiqueta { text: torvis.tr("engine.plan"); Layout.fillWidth: true }
        Boton { small: true; variant: "outline"; text: torvis.tr("engine.usage"); onClicked: ajustes.verUso() }
    }
    // --- elegir modelo
    ColumnLayout {
        visible: page.vista.vista === "modelos"
        spacing: 8
        IaCabecera {
            back: false
            Boton { small: true; glyph: "refresh"; hint: torvis.tr("engine.reload"); onClicked: ajustes.recargarModelos() }
            Boton { small: true; variant: "outline"; glyph: "plus"; text: torvis.tr("engine.connect"); onClicked: ajustes.verConectar() }
        }
        Campo {
            id: search
            Layout.fillWidth: true
            placeholderText: torvis.tr("engine.search")
            onTextEdited: ajustes.buscarModelo(text)
            onVisibleChanged: text = ""
        }
        Plan { visible: page.vista.plan === true }
        Repeater {
            model: page.vista.vista === "modelos" ? page.vista.filas : []
            Loader {
                id: slot
                required property var modelData
                Layout.fillWidth: true
                sourceComponent: ({ titulo: heading, nota: plain, error: failure, modelo: entry, copiar: command })[modelData.tipo] || action
                Component { id: heading; Etiqueta { text: slot.modelData.texto; size: 12; font.bold: true; color: Tema.accent; topPadding: 6 } }
                Component { id: plain; Etiqueta { text: slot.modelData.texto; size: 12; color: Tema.muted } }
                Component { id: failure; Etiqueta { text: slot.modelData.texto; size: 12; color: Tema.error } }
                Component { id: command; RowLayout { Copiar { text: slot.modelData.texto; content: slot.modelData.texto; hint: torvis.tr("voices.copy_command") } } }
                Component {
                    id: action
                    RowLayout {
                        Boton {
                            small: true
                            glyph: slot.modelData.tipo === "mas" ? "chevron-down" : ""
                            text: slot.modelData.texto
                            onClicked: slot.modelData.tipo === "preparar" ? ajustes.conectar("ollama")
                                     : slot.modelData.tipo === "mas" ? ajustes.verMas(slot.modelData.proveedor, slot.modelData.hasta)
                                     : ajustes.elegirModelo(slot.modelData.proveedor, slot.modelData.valor)
                        }
                    }
                }
                Component {
                    id: entry
                    RowLayout {
                        spacing: 6
                        Boton {
                            Layout.fillWidth: true
                            small: true
                            alignLeft: true
                            glyph: slot.modelData.usado ? "check" : ""
                            text: slot.modelData.texto
                            hint: slot.modelData.valor
                            onClicked: ajustes.elegirModelo(slot.modelData.proveedor, slot.modelData.valor)
                        }
                        Etiqueta { text: slot.modelData.detalle; size: 12; color: slot.modelData.gratis ? Tema.accent : Tema.muted }
                        Boton {
                            visible: slot.modelData.favoritable
                            small: true
                            glyph: slot.modelData.favorito ? "star-filled" : "star"
                            hint: torvis.tr(slot.modelData.favorito ? "engine.unfavorite" : "engine.favorite")
                            onClicked: ajustes.favorito(slot.modelData.proveedor + "/" + slot.modelData.valor)
                        }
                    }
                }
            }
        }
    }

    IaConectar { Layout.fillWidth: true }
    IaClave { Layout.fillWidth: true }

    // --- la IA en uso y lo demás de Asistente
    ColumnLayout {
        visible: page.vista.vista === ""
        spacing: 14
        Ajuste {
            label: torvis.tr("engine.title")
            hint: torvis.tr("engine.hint")
            edited: page.ia.editada
            RowLayout {
                spacing: 10
                ColumnLayout {
                    spacing: 2
                    Etiqueta { text: page.ia.modelo; size: 15; font.bold: true; Layout.fillWidth: true }
                    Nota { text: page.ia.servicio }
                }
                Boton { variant: "outline"; text: torvis.tr("engine.change"); enabled: ajustes.lista; onClicked: ajustes.verModelos() }
            }
        }
        Nota { visible: page.ia.cambiando; text: torvis.tr("engine.changing") }
        AjusteSiNo {
            key: "motor.permisos"
            label: torvis.tr("engine.never_ask")
            on: "sin_preguntar"
            off: page.ia.claude ? "normal" : "automatico"
            note: page.ia.claude && page.ia.sin_preguntar ? page.ia.permisos : ""
        }
        ColumnLayout {
            visible: !page.ia.claude
            spacing: 14
            AjusteSiNo { visible: !page.ia.sin_preguntar; key: "motor.permisos"; label: torvis.tr("engine.automatic"); on: "automatico"; off: "normal" }
            Plan { visible: page.ia.chatgpt }
            Recuadro { visible: !page.ia.local; text: page.ia.nube }
            Nota { text: (page.ia.local ? torvis.tr("engine.local_hint") + " " : "") + page.ia.permisos }
            Nota { visible: page.ia.busca_sola; text: torvis.tr("engine.search_native") }
            RowLayout {
                visible: !page.ia.busca_sola
                spacing: 8
                ColumnLayout {
                    spacing: 2
                    Etiqueta { text: torvis.tr("engine.search_title"); font.bold: true; Layout.fillWidth: true }
                    Nota { text: page.ia.buscador }
                }
                IaQuitar { visible: page.ia.tavily; provider: "tavily" }
                Boton { visible: page.ia.falta_buscador; small: true; variant: "outline"; text: torvis.tr("integ.connect"); onClicked: page.verNavegador() }
            }
            MasOpciones {
                visible: page.ia.local || !page.ia.busca_sola && !page.ia.tavily
                RowLayout {
                    visible: !page.ia.busca_sola && !page.ia.tavily
                    spacing: 8
                    Nota { text: torvis.tr("engine.search_tavily") }
                    Boton { small: true; variant: "outline"; text: torvis.tr("integ.connect"); onClicked: ajustes.conectar("tavily") }
                }
                AjusteTexto { visible: page.ia.local; key: "motor.contexto"; label: torvis.tr("engine.context") }
                Nota { visible: page.ia.local; text: torvis.tr("engine.context_hint") }
                AjusteTexto { visible: page.ia.local; key: "motor.ollama"; label: torvis.tr("engine.address"); placeholder: "http://127.0.0.1:11434" }
            }
        }
        Linea {}
        AjusteTexto { key: "workdir"; label: torvis.tr("settings.workdir") }
        AjusteTexto { key: "timeout"; label: torvis.tr("settings.timeout") }
        Etiqueta { text: torvis.tr("settings.screen"); font.bold: true }
        Nota { visible: !integraciones.pantallaDisponible; text: torvis.tr("settings.screen_unavailable") }
        AjusteSiNo { visible: integraciones.pantallaDisponible; key: "pantalla.vision"; label: torvis.tr("settings.screen_vision"); note: torvis.tr("settings.screen_vision_hint") }
        AjusteSiNo { visible: integraciones.pantallaDisponible; key: "pantalla.control"; label: torvis.tr("settings.screen_control"); note: torvis.tr("settings.screen_control_hint") }
        Etiqueta { text: torvis.tr("settings.briefing"); font.bold: true }
        AjusteSiNo { key: "resumen.activado"; label: torvis.tr("settings.briefing_on") }
        AjusteSiNo { key: "resumen.correo"; label: torvis.tr("settings.briefing_mail"); note: torvis.tr("settings.briefing_hint") }
        Etiqueta { text: torvis.tr("settings.admin"); font.bold: true }
        AjusteLista { visible: !ajustes.windows; key: "admin.terminal"; label: torvis.tr("settings.admin_terminal"); fila: ajustes.listas.terminal }
        Nota { text: torvis.tr(ajustes.windows ? "settings.admin_hint_windows" : "settings.admin_hint") }
    }
}
