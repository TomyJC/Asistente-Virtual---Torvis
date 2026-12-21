# Lo que se lee al instalar, actualizar o quitar el paquete.
post_install() {
    echo "Para terminar, escribe «torvis» en una terminal, con tu usuario y sin sudo."
}
post_upgrade() {
    echo "Torvis se pondrá al día la próxima vez que arranque. Para hacerlo ya:"
    echo "  systemctl --user restart torvis"
}
post_remove() {
    echo "Torvis ya no arrancará. Tus ajustes y datos siguen en ~/.config/torvis, ~/.local/share/torvis"
    echo "y ~/.local/state/torvis."
}
