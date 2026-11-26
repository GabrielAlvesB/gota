"""Notificações de exemplo, imitando o formato que cada app manda de verdade.

Usadas por `mosaico demo` (via D-Bus) e `mosaico gota --previa` (direto na ilha).
"""

import time

from gi.repository import Gio, GLib

# (app_name, app_icon, título, corpo, ações, hints, atraso em s)
EXEMPLOS = [
    # Discord (Electron): app "discord" + desktop-entry
    ("discord", "", "Lucas • #geral",
     "alguém aí pra jogar hoje? 🎮",
     ["default", "Abrir"], {"desktop-entry": "discord"}, 0.0),
    # WhatsApp Web no Firefox: o site vem na 1ª linha do corpo
    ("Firefox", "firefox", "Mãe",
     "web.whatsapp.com\n\nJá chegou em casa? Me avisa 💚",
     ["default", "Abrir"], {"desktop-entry": "firefox"}, 2.4),
    # Código de verificação: ganha o botão "Copiar"
    ("Banco", "", "Código de verificação",
     "Seu código de acesso é 482913. Não compartilhe com ninguém.",
     [], {}, 4.6),
    # Progresso ao vivo
    ("Atualizações", "system-software-update", "Baixando pacotes",
     "linux-cachyos · mesa · plasma-workspace", [], {"value": 35}, 7.0),
    # Link no texto
    ("Telegram", "", "Bia",
     "olha isso: https://kde.org/announcements/", ["default", "Abrir"], {}, 9.2),
    # Crítica: fura a fila
    ("Bateria", "battery-caution", "Bateria em 8%",
     "Conecte o carregador para não perder seu trabalho.", ["default", "Ok"],
     {"urgency": 2}, 11.4),
]


def _hints(extras: dict) -> dict:
    tipos = {"value": "i", "urgency": "y", "resident": "b", "transient": "b"}
    return {k: GLib.Variant(tipos.get(k, "s"), v) for k, v in extras.items()}


def enviar_demo():
    """Envia os exemplos para o servidor de notificações ativo (qualquer um)."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    inicio = time.monotonic()
    for app, icone, titulo, corpo, acoes, extras, atraso in EXEMPLOS:
        espera = atraso - (time.monotonic() - inicio)
        if espera > 0:
            time.sleep(espera)
        params = GLib.Variant("(susssasa{sv}i)",
                              (app, 0, icone, titulo, corpo, acoes, _hints(extras), -1))
        r = bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                          "org.freedesktop.Notifications", "Notify", params,
                          GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 3000, None)
        print(f"enviada #{r.unpack()[0]}: {app} — {titulo}")


def agendar_previa(gota):
    """Modo prévia: injeta as notificações direto na Gota, sem D-Bus."""
    from .notificacao import NORMAL, Notificacao, preparar

    def criar(i, ex):
        app, icone, titulo, corpo, acoes, extras, _ = ex
        n = Notificacao(id=i, app=app, resumo=titulo, corpo=corpo,
                        acoes=list(zip(acoes[0::2], acoes[1::2])),
                        urgencia=extras.get("urgency", NORMAL), valor=extras.get("value"))
        preparar(n, icone, extras, None)
        gota.receber(n)
        if n.valor is not None:
            _animar_progresso(gota, n)
        return False

    for i, ex in enumerate(EXEMPLOS, start=1):
        GLib.timeout_add(int(600 + ex[6] * 1000), criar, i, ex)


def _animar_progresso(gota, n):
    """Simula um download: reenvia a mesma notificação (replaces_id) com valor maior."""
    from dataclasses import replace

    def passo():
        atual = gota.atual
        if atual is None or atual.id != n.id or (atual.valor or 0) >= 100:
            return False
        nova = replace(atual, valor=min(100, atual.valor + 7))
        if nova.valor >= 100:
            nova = replace(nova, resumo="Atualização concluída", corpo="Tudo pronto. Reinicie quando puder.")
        gota.adicionar(nova)
        return nova.valor < 100

    GLib.timeout_add(350, passo)
