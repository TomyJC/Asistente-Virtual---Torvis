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
    onVistaChanged: if (vista.titulo !== title) { title = vista.titulo || ""; toTop() }
    property string title: ""

    component Cabecera: RowLayout {
        property bool back: true
        default property alias actions: extra.data
        spacing: 6
        Boton { visible: parent.back; small: true; glyph: "arrow-left"; hint: torvis.tr("integ.back"); onClicked: ajustes.volver() }
        Etiqueta { text: page.vista.titulo || ""; size: 16; font.bold: true; Layout.fillWidth: true }
        RowLayout { id: extra; spacing: 6 }
        Boton { small: true; glyph: "x"; hint: torvis.tr("integ.close"); onClicked: ajustes.cerrar() }
    }
    component Plan: RowLayout {
        spacing: 8
        Etiqueta { text: torvis.tr("engine.plan"); Layout.fillWidth: true }
        Boton { small: true; variant: "outline"; text: torvis.tr("engine.usage"); onClicked: ajustes.verUso() }
    }
    component Quitar: Seguro {
        property string provider
        small: true
        label: torvis.tr("engine.disconnect")
        question: torvis.tr("engine.disconnect_sure")
        onConfirmed: ajustes.desconectar(provider)
    }

    // --- elegir modelo
    ColumnLayout {
        visible: page.vista.vista === "modelos"
        spacing: 8
        Cabecera {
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
                            onClicked: slot.modelData.tipo === "mas" ? ajustes.verMas(slot.modelData.proveedor, slot.modelData.hasta)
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

    // --- conectar un servicio
    ColumnLayout {
        visible: page.vista.vista === "conectar"
        spacing: 12
        Cabecera {}
        Nota { visible: text !== ""; text: page.vista.nota || "" }
        Repeater {
            model: page.vista.vista === "conectar" ? page.vista.filas : []
            GridLayout {
                id: service
                required property var modelData
                // En una ventana estrecha, los botones pasan debajo.
                readonly property bool wide: page.width >= 420
                columns: wide ? 4 : 3
                columnSpacing: 8
                rowSpacing: 4
                ColumnLayout {
                    spacing: 2
                    Layout.columnSpan: service.wide ? 1 : 3
                    Etiqueta { text: service.modelData.nombre; font.bold: true; Layout.fillWidth: true }
                    Nota { text: service.modelData.pista }
                }
                Etiqueta { visible: service.modelData.conectado; text: torvis.tr("voices.connected"); size: 12; color: Tema.accent }
                Boton {
                    visible: service.modelData.boton !== ""
                    small: true
                    variant: service.modelData.conectado ? "ghost" : "outline"
                    text: service.modelData.boton
                    onClicked: ajustes.conectar(service.modelData.id)
                }
                Quitar { visible: service.modelData.quitar; provider: service.modelData.id }
            }
        }
    }

    // --- esperando al navegador o a la terminal
    ColumnLayout {
        visible: page.vista.vista === "espera"
        spacing: 12
        Cabecera {}
        Recuadro { text: page.vista.texto || "" }
        TextEdit {
            visible: text !== ""
            text: page.vista.codigo || ""
            readOnly: true
            selectByMouse: true
            font { pixelSize: 22; bold: true }
            color: Tema.text
            selectionColor: Tema.accent
        }
        Nota { visible: text !== ""; text: page.vista.direccion || "" }
        Repeater {
            model: page.vista.notas || []
            Nota { required property string modelData; text: modelData }
        }
    }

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
        ColumnLayout {
            visible: !page.ia.claude
            spacing: 14
            AjusteSiNo { key: "motor.permisos"; label: torvis.tr("engine.automatic"); on: "automatico"; off: "normal" }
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
                    Nota { text: torvis.tr(page.ia.tavily ? "engine.search_on" : "engine.search_off") }
                }
                Quitar { visible: page.ia.tavily; provider: "tavily" }
                Boton { visible: !page.ia.tavily; small: true; variant: "outline"; text: torvis.tr("integ.connect"); onClicked: ajustes.conectar("tavily") }
            }
            MasOpciones {
                visible: page.ia.local
                AjusteTexto { key: "motor.contexto"; label: torvis.tr("engine.context") }
                Nota { text: torvis.tr("engine.context_hint") }
                AjusteTexto { key: "motor.ollama"; label: torvis.tr("engine.address"); placeholder: "http://127.0.0.1:11434" }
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
        AjusteLista { key: "admin.terminal"; label: torvis.tr("settings.admin_terminal"); fila: ajustes.listas.terminal }
        Nota { text: torvis.tr("settings.admin_hint") }
    }
}
