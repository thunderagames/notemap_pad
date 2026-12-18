#!/usr/bin/env bash
# setup_udev.sh — permisos para el gamepad virtual de notemap_pad.
#
# RetroArch (driver udev) necesita poder LEER /dev/input/eventN del pad virtual.
# Esto requiere (una sola vez):
#   1. Añadir tu usuario al grupo 'input'
#   2. Una regla udev que dé acceso al dispositivo "NotemapPad" en caliente
#
# Uso (pedirá tu contraseña de sudo):
#   bash setup_udev.sh
set -euo pipefail

PAD_NAME="NotemapPad"

echo "== [1/3] Añadiendo $(whoami) al grupo 'input' ..."
if groups | tr ' ' '\n' | grep -qx "input"; then
    echo "   ya estás en el grupo 'input'"
else
    sudo usermod -aG input "$(whoami)"
    echo "   añadido. (re-login o 'newgrp input' para activarlo)"
fi

echo "== [2/3] Instalando regla udev para '$PAD_NAME' ..."
RULE="/etc/udev/rules.d/99-notemap-pad.rules"
echo "KERNEL==\"event*\", SUBSYSTEM==\"input\", ATTRS{name}==\"$PAD_NAME\", MODE=\"0660\", GROUP=\"input\", TAG+=\"uaccess\"" | sudo tee "$RULE" >/dev/null
sudo udevadm control --reload-rules
echo "   regla instalada y recargada."

echo "== [3/3] Instalando autoconfig de RetroArch ..."
AUTOCONF_DIR="$HOME/.config/retroarch/autoconfig/udev"
mkdir -p "$AUTOCONF_DIR"
cp -f "$(dirname "$0")/NotemapPad.cfg" "$AUTOCONF_DIR/NotemapPad.cfg"
echo "   autoconfig → $AUTOCONF_DIR/NotemapPad.cfg"

echo ""
echo "Listo. Reinicia la sesión (o ejecuta 'newgrp input') para que surta"
echo "efecto el grupo; luego arranca:  bash $(dirname "$0")/run_pad.sh"
