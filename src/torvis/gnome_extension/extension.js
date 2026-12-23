// Las ventanas, los monitores y los diálogos de GNOME Shell para Torvis
// (pantalla_gnome.py). GNOME no tiene otra forma de saberlo desde fuera.
//
// No da capturas, teclado ni ratón: van por el portal, con permiso del usuario.
// Cualquier programa de la sesión puede llamar aquí, así que no debe ofrecer
// más que lo que ya da «niri msg» o un script de KWin.
//
// Con la pantalla bloqueada GNOME apaga las extensiones; Torvis, sin
// respuesta, no mira ni toca nada.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {getInputSourceManager} from 'resource:///org/gnome/shell/ui/status/keyboard.js';

const RUTA = '/org/torvis/Escritorio';
const INTERFAZ = `<node><interface name="org.torvis.Escritorio">
  <method name="Estado"><arg type="s" direction="out"/></method>
  <method name="Ventana">
    <arg type="s" direction="in" name="accion"/><arg type="s" direction="in" name="id"/>
    <arg type="s" direction="in" name="dato"/><arg type="b" direction="out"/>
  </method>
</interface></node>`;

const NORMALES = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG,
    Meta.WindowType.UTILITY];

function ventanas() {
    const todas = global.get_window_actors().map(actor => actor.meta_window).filter(w => w);
    return global.display.sort_windows_by_stacking(todas);   // de abajo arriba
}

// El nombre del conector («DP-1»), o un número si esta versión no lo dice.
function nombres() {
    const lista = Main.layoutManager.monitors.map((_, i) => `Monitor ${i + 1}`);
    try {
        for (const logico of global.backend.get_monitor_manager().get_logical_monitors())
            lista[logico.get_number()] = logico.get_monitors()[0].get_connector();
    } catch {
        // Se quedan los números.
    }
    return lista;
}

function pideClave(actor) {
    return actor instanceof St.PasswordEntry || actor.get_children().some(pideClave);
}

// Los diálogos de GNOME no son ventanas: la contraseña de administrador, la del
// llavero o la de una red se piden aquí.
function dialogos() {
    return Main.layoutManager.modalDialogGroup.get_children().filter(d => d.visible).map(d => {
        const nombre = d.constructor.name;
        const clase = pideClave(d) ? ' password' : nombre === 'AccessDialog' ? ' auth' : '';
        return nombre + clase;
    });
}

function rect(r) {
    return [r.x, r.y, r.width, r.height].map(Math.round);
}

function estado() {
    const monitores = nombres();
    const activo = String(global.workspace_manager.get_active_workspace_index());
    // En la vista de actividades, un menú o un diálogo de GNOME, lo tecleado no
    // va a ninguna ventana aunque una conserve el foco.
    const enfocada = Main.modalCount === 0 ? global.display.focus_window : null;
    const [x, y, teclas] = global.get_pointer();
    const fuente = getInputSourceManager().currentSource;
    const opciones = new Gio.Settings({schema_id: 'org.gnome.desktop.input-sources'}).get_strv('xkb-options');
    return {
        ventanas: ventanas().map(w => ({
            id: String(w.get_id()),
            app: w.get_sandboxed_app_id() ?? w.get_gtk_application_id() ?? w.get_wm_class() ?? '',
            clase: w.get_wm_class() ?? '',
            nombre: w.get_wm_class_instance() ?? '',
            titulo: w.get_title() ?? '',
            activa: w === enfocada,
            pid: w.get_pid(),
            oculta: w.minimized,
            especial: w.skip_taskbar || !NORMALES.includes(w.get_window_type()),
            bloqueo: false,
            escritorios: w.is_on_all_workspaces() ? [] : [String(w.get_workspace()?.index() ?? activo)],
            monitor: monitores[w.get_monitor()] ?? null,
            rect: rect(w.get_frame_rect()),
        })),
        escritorios: Array.from({length: global.workspace_manager.n_workspaces}, (_, i) => ({
            id: String(i), nombre: Meta.prefs_get_workspace_name(i),
        })),
        monitores: Main.layoutManager.monitors.map((m, i) => ({
            nombre: monitores[i], rect: rect(m), escala: m.geometryScale ?? 1, escritorio: activo,
        })),
        monitor: monitores[global.display.get_current_monitor()] ?? null,
        puntero: [Math.round(x), Math.round(y)],
        mayusculas: (teclas & Clutter.ModifierType.LOCK_MASK) !== 0,
        teclado: {distribucion: fuente?.xkbId ?? '', opciones: opciones.join(',')},
        dialogos: dialogos(),
        vista: Main.overview.visible,
        bloqueada: Main.sessionMode.isLocked,
    };
}

const ACCIONES = {
    enfocar: w => Main.activateWindow(w),
    a_escritorio: (w, dato) => w.change_workspace_by_index(Number(dato) - 1, false),
    a_monitor: (w, dato) => w.move_to_monitor(nombres().indexOf(dato)),
    pantalla_completa: w => w.is_fullscreen() ? w.unmake_fullscreen() : w.make_fullscreen(),
    // Desde GNOME 49, maximize() ya no recibe en qué sentido.
    maximizar: w => w.set_maximize_flags ? w.maximize() : w.maximize(Meta.MaximizeFlags.BOTH),
};

export default class Torvis extends Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(INTERFAZ, this);
        this._dbus.export(Gio.DBus.session, RUTA);
    }

    disable() {
        this._dbus?.unexport();
        this._dbus = null;
    }

    Estado() {
        return JSON.stringify(estado());
    }

    Ventana(accion, id, dato) {
        if (accion === 'ir_escritorio') {
            const destino = global.workspace_manager.get_workspace_by_index(Number(dato) - 1);
            destino?.activate(global.get_current_time());
            return Boolean(destino);
        }
        const ventana = ventanas().find(w => String(w.get_id()) === id);
        if (!ventana || !Object.hasOwn(ACCIONES, accion))
            return false;
        ACCIONES[accion](ventana, dato);
        return true;
    }
}
