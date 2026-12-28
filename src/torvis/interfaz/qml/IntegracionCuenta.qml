// Conectar o gestionar una cuenta. El inicio de sesión va en el navegador.
import QtQuick
import QtQuick.Layouts

Dialogo {
    id: page
    readonly property var d: integraciones.cuenta
    readonly property bool choosing: d.paso === "conectar" || d.paso === "gestionar"
    titulo: d.titulo
    texto: d.texto
    onBack: integraciones.cerrar()

    Tarjeta {
        visible: page.d.paso === "gestionar"
        RowLayout {
            spacing: 12
            Logo { name: page.d.logo; size: 20 }
            Etiqueta { text: page.d.cuenta; font.bold: true; Layout.fillWidth: true }
        }
    }
    RowLayout {
        visible: page.d.paso === "gestionar"
        Etiqueta { text: torvis.tr("integ.use"); Layout.fillWidth: true }
        Interruptor {
            Accessible.name: torvis.tr("integ.use")
            enabled: !integraciones.ocupado
            checked: page.d.usar
            onClicked: { integraciones.usarCuenta(!page.d.usar); checked = Qt.binding(() => page.d.usar) }
        }
    }
    // Spotify: la app del usuario se crea en su panel y sus datos se pegan aquí.
    ColumnLayout {
        visible: page.d.app
        Layout.fillWidth: true
        spacing: 8
        Repeater {
            model: page.d.pasos
            RowLayout {
                id: step
                required property string modelData
                required property int index
                spacing: 10
                Etiqueta { text: (step.index + 1) + "."; color: Tema.accent; font.bold: true; Layout.alignment: Qt.AlignTop }
                Nota { text: step.modelData; Layout.fillWidth: true }
            }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Boton {
                small: true
                variant: "outline"
                glyph: "world"
                text: torvis.tr("integ.spotify_open")
                onClicked: integraciones.abrirPanelSpotify()
            }
            Copiar { variant: "outline"; text: page.d.redireccion; content: page.d.redireccion; hint: torvis.tr("integ.spotify_copy_uri") }
        }
        Campo {
            id: clientId
            Layout.fillWidth: true
            enabled: !integraciones.ocupado
            placeholderText: "Client ID"
        }
        Campo {
            id: clientSecret
            Layout.fillWidth: true
            enabled: !integraciones.ocupado
            echoMode: TextInput.Password
            placeholderText: "Client Secret"
        }
    }
    Orden { visible: page.d.orden !== ""; text: page.d.orden }
    Repeater {
        model: page.d.filas
        RowLayout {
            id: cap
            required property var modelData
            spacing: 10
            Icono { name: "check"; size: 16; color: Tema.accent; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                spacing: 2
                Etiqueta { text: cap.modelData.nombre; font.bold: true; Layout.fillWidth: true }
                Nota { text: cap.modelData.pista }
            }
        }
    }
    Ajuste {
        visible: page.d.niveles.opciones.length > 0
        label: torvis.tr("catalog.level")
        edited: false
        Lista { fila: page.d.niveles; onPicked: (value) => integraciones.elegirNivel(value); Accessible.name: torvis.tr("catalog.level") }
    }
    Recuadro { visible: text !== ""; text: page.d.aviso }
    Etiqueta { visible: text !== ""; text: page.d.error; color: Tema.error; Layout.fillWidth: true }
    Etiqueta { visible: text !== ""; text: page.d.falta; color: Tema.error; Layout.fillWidth: true }
    Nota { visible: text !== ""; text: page.d.nota }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        Seguro {
            visible: page.d.paso === "gestionar"
            variant: "outline"
            label: torvis.tr("catalog.disconnect")
            enabled: !integraciones.ocupado
            onConfirmed: integraciones.desconectarCuenta()
        }
        Boton {
            visible: page.d.boton !== "" || page.d.cambia
            variant: "primary"
            text: page.d.cambia ? torvis.tr("catalog.reconnect") : page.d.boton
            enabled: !integraciones.ocupado && page.d.falta === ""
                     && (!page.d.app || clientId.text.trim() !== "" && clientSecret.text.trim() !== "")
            onClicked: {
                if (page.d.app) {
                    integraciones.conectarSpotify(clientId.text, clientSecret.text)
                    clientSecret.text = ""
                } else {
                    integraciones.conectarCuenta()
                }
            }
        }
        Boton {
            visible: !page.choosing
            variant: "outline"
            text: torvis.tr(page.d.paso === "hecho" ? "integ.done" : "integ.close")
            onClicked: integraciones.cerrar()
        }
    }
}
