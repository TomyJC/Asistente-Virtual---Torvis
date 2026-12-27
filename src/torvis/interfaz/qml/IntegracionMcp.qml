// Añadir o gestionar un servidor MCP propio: lo mínimo a la vista y el resto
// plegado. Comprobar lista sus herramientas sin usarlas; Guardar lo sella.
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Dialogo {
    id: page
    readonly property var d: integraciones.mcp
    readonly property var form: d.form
    readonly property bool idle: !d.ocupado
    titulo: d.titulo
    texto: d.texto
    onBack: d.guardado ? integraciones.cerrar() : integraciones.abrir("elegir", "")

    component Dato: Ajuste {
        id: field
        property string name
        property string placeholder
        edited: false
        Campo {
            Layout.fillWidth: true
            enabled: page.idle
            placeholderText: field.placeholder
            Accessible.name: field.label
            text: page.form[field.name]
            onTextEdited: integraciones.editar(field.name, text)
        }
    }
    Loader {
        id: picker
        active: false
        sourceComponent: FileDialog {
            title: torvis.tr("mcp.browse_title")
            onAccepted: { integraciones.elegirPrograma(selectedFile); picker.active = false }
            onRejected: picker.active = false
        }
        onLoaded: item.open()
    }

    // --- remoto
    Dato { visible: page.form.remoto; name: "url"; label: torvis.tr("mcp.url"); placeholder: torvis.tr("mcp.url_hint") }
    Tarjeta {
        visible: page.form.oauth
        RowLayout {
            spacing: 12
            Icono {
                name: ({ espera: "loader-2", hecha: "check" })[page.d.sesion.estado] || "lock"
                color: page.d.sesion.estado === "falta" ? Tema.error : Tema.accent
            }
            ColumnLayout {
                spacing: 2
                Etiqueta { text: page.d.sesion.titulo || ""; font.bold: true; Layout.fillWidth: true }
                Nota { text: page.d.sesion.texto || "" }
            }
        }
    }
    RowLayout {
        visible: page.form.remoto && !page.form.oauth
        spacing: 10
        ColumnLayout {
            spacing: 2
            Etiqueta { text: torvis.tr("mcp.needs_key"); font.bold: true; Layout.fillWidth: true }
            Nota { text: torvis.tr("mcp.needs_key_hint") }
        }
        Interruptor {
            Accessible.name: torvis.tr("mcp.needs_key")
            enabled: page.idle
            checked: page.form.clave
            onClicked: { integraciones.editar("clave", !page.form.clave); checked = Qt.binding(() => page.form.clave) }
        }
    }

    // --- en este equipo
    RowLayout {
        visible: !page.form.remoto
        spacing: 10
        Icono { name: "file-code"; color: Tema.accent }
        ColumnLayout {
            spacing: 2
            Etiqueta { visible: text !== ""; text: page.d.programa; font.bold: true; Layout.fillWidth: true }
            Nota { text: page.d.programa ? page.form.comando : torvis.tr("mcp.pick_hint") }
        }
        Boton {
            variant: page.d.programa ? "outline" : "primary"
            glyph: "folder"
            text: torvis.tr(page.d.programa ? "mcp.change" : "mcp.pick")
            enabled: page.idle && !picker.active
            onClicked: picker.active = true
        }
    }
    Dato { name: "nombre"; label: torvis.tr("mcp.name"); placeholder: page.d.nombre_pista }
    MasOpciones {
        visible: !page.form.oauth
        Dato { visible: page.form.remoto; name: "cabeceras"; label: torvis.tr("mcp.headers"); placeholder: torvis.tr("mcp.headers_hint") }
        Dato { visible: !page.form.remoto; name: "comando"; label: torvis.tr("mcp.program"); placeholder: torvis.tr("mcp.program_hint") }
        Ajuste {
            visible: !page.form.remoto
            label: torvis.tr("mcp.args")
            edited: false
            TextArea {
                Layout.fillWidth: true
                enabled: page.idle
                text: page.form.args
                Accessible.name: torvis.tr("mcp.args")
                placeholderText: torvis.tr("mcp.args_hint")
                placeholderTextColor: Tema.muted
                color: Tema.text
                font.pixelSize: Tema.px(14)
                padding: 9
                // TextArea no distingue lo que teclea la persona de lo que llega de fuera.
                onTextChanged: if (activeFocus && text !== page.form.args) integraciones.editar("args", text)
                background: Rectangle { radius: 10; color: Tema.surface; border.width: 1; border.color: parent.activeFocus ? Tema.accent : Tema.outline }
            }
        }
        Dato { visible: !page.form.remoto; name: "variables"; label: torvis.tr("mcp.variables"); placeholder: torvis.tr("mcp.variables_hint") }
    }
    Recuadro { text: torvis.tr(page.form.oauth ? "mcp.login_warning" : page.form.remoto ? "mcp.remote_warning" : "mcp.warning") }
    Etiqueta { visible: text !== ""; text: page.d.motivo; color: Tema.error; Layout.fillWidth: true }
    Etiqueta { visible: text !== ""; text: page.d.error; color: Tema.error; Layout.fillWidth: true }
    Nota { visible: text !== ""; text: page.d.aviso }

    // Las claves de un servidor guardado: se pegan aquí, no se muestran y van al llavero.
    ColumnLayout {
        visible: page.d.secretos.length > 0
        Layout.fillWidth: true
        spacing: 8
        Etiqueta { text: torvis.tr("mcp.secrets"); font.bold: true }
        Nota { text: torvis.tr(page.form.remoto ? "mcp.secrets_hint_remote" : "mcp.secrets_hint") }
        Repeater {
            model: page.d.secretos
            ColumnLayout {
                id: secret
                required property var modelData
                Layout.fillWidth: true
                spacing: 4
                RowLayout {
                    spacing: 8
                    Etiqueta { text: secret.modelData.nombre; Layout.fillWidth: true }
                    Etiqueta {
                        text: torvis.tr(secret.modelData.falta ? "mcp.secret_missing" : "mcp.secret_set")
                        size: 12
                        color: secret.modelData.falta ? Tema.error : Tema.accent
                    }
                }
                RowLayout {
                    spacing: 8
                    Campo {
                        id: value
                        Layout.fillWidth: true
                        enabled: page.idle
                        echoMode: TextInput.Password
                        placeholderText: torvis.tr(secret.modelData.falta ? "mcp.secret_placeholder" : "mcp.secret_change")
                    }
                    Boton {
                        small: true
                        variant: "primary"
                        text: torvis.tr("voices.key_save")
                        enabled: page.idle && value.text.trim() !== ""
                        onClicked: { integraciones.guardarSecreto(secret.modelData.nombre, value.text); value.text = "" }
                    }
                }
            }
        }
    }

    ColumnLayout {
        visible: page.d.comprobado
        spacing: 8
        Etiqueta { text: torvis.tr("mcp.tools").replace("{count}", page.d.herramientas.length); font.bold: true }
        Repeater {
            model: page.d.herramientas
            RowLayout {
                id: tool
                required property var modelData
                spacing: 8
                ColumnLayout {
                    spacing: 1
                    Etiqueta { text: tool.modelData.nombre; Layout.fillWidth: true }
                    Nota { visible: text !== ""; text: tool.modelData.descripcion; maximumLineCount: 2; elide: Text.ElideRight }
                }
                Interruptor {
                    Accessible.name: tool.modelData.nombre
                    enabled: page.idle
                    checked: tool.modelData.activa
                    onClicked: integraciones.usarHerramienta(tool.modelData.nombre, checked)
                }
            }
        }
        Nota { text: torvis.tr("mcp.tools_hint") }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        Seguro { visible: page.d.guardado; variant: "outline"; label: torvis.tr("mcp.remove"); enabled: page.idle; onConfirmed: integraciones.eliminarMcp() }
        Boton {
            variant: "outline"
            text: torvis.tr(page.idle ? "mcp.check" : "mcp.checking")
            enabled: page.idle && page.d.listo
            onClicked: integraciones.comprobarMcp()
        }
        Boton {
            visible: page.form.oauth && page.d.guardado
            variant: "outline"
            text: torvis.tr(({ espera: "mcp.login_cancel", hecha: "mcp.login_again" })[page.d.sesion.estado] || "mcp.login_start")
            enabled: page.idle
            onClicked: page.d.sesion.estado === "espera" ? integraciones.cancelarSesion() : integraciones.iniciarSesion()
        }
        Boton {
            variant: "primary"
            text: torvis.tr(page.form.oauth && !page.d.guardado ? "mcp.save_login" : "mcp.save")
            enabled: page.idle && page.d.puede_guardar
            onClicked: integraciones.guardarMcp()
        }
    }
}
