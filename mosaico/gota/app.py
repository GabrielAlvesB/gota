"""Ponto de entrada da Gota."""

import signal

from gi.repository import Gio, GLib

from . import config

# Gtk/Adw só são importados dentro de rodar(), DEPOIS de reservar o nome no D-Bus:
# importar o GTK já o inicializa, e no login isso trava esperando os portais.

APP_ID = "dev.mosaico.Gota"
CAMINHO_APP = "/dev/mosaico/Gota"


def rodar(previa=False, substituir=False) -> int:
    servidor = None
    if not previa:
        # Primeiro de tudo: reservar o nome no D-Bus (milissegundos, sem GTK/portais).
        # O plasmashell espera por isso no login; nada pode travar antes desta linha.
        from .servidor import Servidor
        servidor = Servidor(substituir=substituir)
        if not servidor.dono:
            return 0   # outro servidor manda; sair limpo (sem laço de reinícios)

    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw

    flags = Gio.ApplicationFlags.NON_UNIQUE if previa else Gio.ApplicationFlags.DEFAULT_FLAGS
    app = Adw.Application(application_id=APP_ID, flags=flags)

    def ativar(app):
        if getattr(app, "_gota", None):
            return
        from .central import Central
        from .historico import Historico
        from .ilha import Gota
        from .tema import Tema

        cfg = config.carregar()
        historico = Historico(persistir=not previa)
        tema = Tema(historico)
        gota = Gota(app, cfg, historico, tema)
        central = Central(app, cfg, historico, gota)
        gota.ao_abrir_central = central.abrir
        app._gota, app._central, app._tema = gota, central, tema
        app.hold()  # as janelas ficam escondidas quando não há nada para mostrar

        # `mosaico central` e `mosaico silencio` chegam aqui por D-Bus (org.gtk.Actions)
        for nome, funcao in (("central", central.alternar), ("nao-perturbe", gota.alternar_nao_perturbe)):
            acao = Gio.SimpleAction.new(nome, None)
            acao.connect("activate", lambda *_a, f=funcao: f())
            app.add_action(acao)

        # `mosaico tema [escuro|claro|sistema]` — sem valor, alterna
        acao_tema = Gio.SimpleAction.new("tema", GLib.VariantType.new("s"))
        acao_tema.connect("activate", lambda _a, v: tema.definir(v.get_string()) if v.get_string() else tema.proximo())
        app.add_action(acao_tema)

        if previa:
            from .demo import agendar_previa
            gota.ao_fechar = lambda i, m: print(f"[prévia] fechada #{i} (motivo {m})")
            gota.ao_acionar = lambda i, c: print(f"[prévia] ação '{c}' em #{i}")
            agendar_previa(gota)
        else:
            servidor.conectar(gota, ao_perder_nome=app.quit)

    app.connect("activate", ativar)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: app.quit() or False)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: app.quit() or False)
    return app.run(None)


def acionar_remoto(acao: str, parametro: str | None = None) -> bool:
    """Dispara uma ação na Gota que já está rodando (leve: não carrega GTK)."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(APP_ID, CAMINHO_APP, "org.gtk.Actions", "Activate",
                      GLib.Variant("(sava{sv})", (acao, [] if parametro is None else [GLib.Variant("s", parametro)], {})),
                      None, Gio.DBusCallFlags.NONE, 2000, None)
        return True
    except GLib.Error as e:
        print(f"A Gota não está rodando ({e.message}).\nInicie com: mosaico gota")
        return False
