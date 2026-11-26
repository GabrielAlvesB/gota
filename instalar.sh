#!/usr/bin/env bash
# Instala o Mosaico (peça Gota) para o usuário atual.
#   ./instalar.sh           instala e ativa no próximo login
#   ./instalar.sh --agora   instala e já troca as notificações do Plasma pela Gota
#   ./instalar.sh --remover desfaz tudo e devolve as notificações ao Plasma
set -euo pipefail
RAIZ="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
UNIDADE="$HOME/.config/systemd/user/mosaico-gota.service"
APPS="$HOME/.local/share/applications"

reiniciar_plasma() {
  if systemctl --user is-active --quiet plasma-plasmashell.service; then
    systemctl --user restart plasma-plasmashell.service
  fi
}

PORTAL_CONF="$HOME/.config/xdg-desktop-portal/kde-portals.conf"

# Apps Flatpak (Edge, Chrome, Discord flatpak…) notificam pelo portal, que no KDE vai
# direto para o plasmashell. O backend gtk repassa para org.freedesktop.Notifications.
redirecionar_portal() {
  [[ -f /usr/share/xdg-desktop-portal/kde-portals.conf ]] || return 0
  [[ -f /usr/share/xdg-desktop-portal/portals/gtk.portal ]] || { echo "⚠  instale xdg-desktop-portal-gtk para receber notificações de apps Flatpak"; return 0; }
  mkdir -p "$(dirname "$PORTAL_CONF")"
  sed 's/^org.freedesktop.impl.portal.Notification=.*/org.freedesktop.impl.portal.Notification=gtk/' \
    /usr/share/xdg-desktop-portal/kde-portals.conf > "$PORTAL_CONF"
  grep -q "impl.portal.Notification=gtk" "$PORTAL_CONF" || echo "org.freedesktop.impl.portal.Notification=gtk" >> "$PORTAL_CONF"
  echo "# gerado pelo Mosaico" >> "$PORTAL_CONF"
  systemctl --user restart xdg-desktop-portal.service 2>/dev/null || true
}

if [[ "${1:-}" == "--remover" ]]; then
  if grep -q "gerado pelo Mosaico" "$PORTAL_CONF" 2>/dev/null; then
    rm -f "$PORTAL_CONF"
    systemctl --user restart xdg-desktop-portal.service 2>/dev/null || true
  fi
  systemctl --user disable --now mosaico-gota.service 2>/dev/null || true
  rm -f "$UNIDADE" "$HOME/.local/bin/mosaico" "$APPS/mosaico-central.desktop" "$APPS/mosaico-silencio.desktop"
  if command -v kwriteconfig6 >/dev/null; then
    kwriteconfig6 --file kglobalshortcutsrc --group services --group mosaico-central.desktop --key _launch --delete
  fi
  systemctl --user daemon-reload
  reiniciar_plasma
  echo "Mosaico removido. As notificações voltaram para o Plasma."
  exit 0
fi

# 1) gtk4-layer-shell: é o que prende a ilha no topo, centralizada, acima das janelas
if [[ ! -f /usr/lib/libgtk4-layer-shell.so ]]; then
  echo "→ Instalando gtk4-layer-shell (vai pedir sua senha)…"
  sudo pacman -S --needed --noconfirm gtk4-layer-shell
fi

# 2) comando + serviço
mkdir -p "$HOME/.local/bin" "$(dirname "$UNIDADE")" "$APPS"
ln -sf "$RAIZ/bin/mosaico" "$HOME/.local/bin/mosaico"
cp "$RAIZ/systemd/mosaico-gota.service" "$UNIDADE"
systemctl --user daemon-reload
systemctl --user enable mosaico-gota.service >/dev/null

# 3) atalhos no menu de apps + Meta+N para a central
cat > "$APPS/mosaico-central.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Central de notificações
Comment=Histórico das notificações do Mosaico
Exec=$HOME/.local/bin/mosaico central
Icon=notifications
Categories=Utility;
X-KDE-Shortcuts=Meta+N
NoDisplay=false
EOF
cat > "$APPS/mosaico-silencio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Não perturbe (Mosaico)
Comment=Liga/desliga o modo não perturbe
Exec=$HOME/.local/bin/mosaico silencio
Icon=notifications-disabled
Categories=Utility;
EOF
if command -v kwriteconfig6 >/dev/null; then
  kwriteconfig6 --file kglobalshortcutsrc --group services --group mosaico-central.desktop \
    --key _launch "Meta+N"
fi

redirecionar_portal

echo "✓ comando 'mosaico' instalado em ~/.local/bin"
echo "✓ notificações de apps Flatpak (Edge etc.) redirecionadas para a Gota"
echo "✓ serviço mosaico-gota ativado (sobe antes do plasmashell no login)"
echo "✓ Central no menu de apps; atalho Meta+N vale a partir do próximo login"

if [[ "${1:-}" == "--agora" ]]; then
  # O plasmashell segura o nome D-Bus enquanto roda: paramos, a Gota pega, ele volta.
  systemctl --user stop plasma-plasmashell.service
  systemctl --user start mosaico-gota.service
  systemctl --user start plasma-plasmashell.service
  echo "✓ Gota no ar. Teste com: mosaico demo"
else
  echo "→ Vale a partir do próximo login. Para trocar já: ./instalar.sh --agora"
fi
