#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Steban Martínez Gutiérrez (Sunshide.com)
# SPDX-License-Identifier: GPL-2.0-or-later
# Desinstala NitroSense para Linux.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Ejecuta con sudo: sudo ./uninstall.sh" >&2; exit 1; }

if [[ -n "${SUDO_USER:-}" ]]; then
    sudo_user_home="$(getent passwd "$SUDO_USER" | cut -d: -f6)"
    rm -f "$sudo_user_home/.config/systemd/user/default.target.wants/nitrosense-lights.service"
    systemctl --user --machine="$SUDO_USER@.host" disable --now nitrosense-lights.service 2>/dev/null || true
fi
systemctl stop nitrosense-restore.service 2>/dev/null || true
modprobe -r nitrosense 2>/dev/null || true
dkms remove -m nitrosense --all 2>/dev/null || true
rm -rf /usr/src/nitrosense-* /usr/share/nitrosense /usr/libexec/nitrosense
rm -f /usr/bin/nitrosense /usr/bin/nitrosense-ctl \
      /usr/share/applications/io.github.nitrosense.Linux.desktop \
      /usr/share/icons/hicolor/scalable/apps/io.github.nitrosense.Linux.svg \
      /etc/udev/rules.d/70-nitrosense.rules \
      /etc/systemd/system/nitrosense-restore.service \
      /usr/lib/systemd/system-sleep/nitrosense \
      /usr/lib/systemd/user/nitrosense-lights.service \
      /etc/modules-load.d/nitrosense.conf
systemctl daemon-reload
udevadm control --reload

if [[ "${1:-}" == "--purge" ]]; then
    rm -rf /var/lib/nitrosense
    groupdel nitrosense 2>/dev/null
fi
echo "NitroSense desinstalado. (Usa --purge para borrar también los ajustes y el grupo.)"
