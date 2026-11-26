"""Central: o histórico de notificações, agrupado por app, descendo do topo."""

import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import util, visual  # noqa: E402
from .ilha import PILULA, Ilha, Mola, botao, iniciar_camada  # noqa: E402
from .marcas import Identidade, Visual  # noqa: E402

LARGURA = 420
POR_GRUPO = 3


def _identidade(r) -> Identidade:
    gicon = None
    if r.icone:
        try:
            gicon = Gio.Icon.new_for_string(r.icone)
        except GLib.Error:
            gicon = None
    return Identidade(r.app, r.cor, Visual(gicon, r.glifo, (r.app or "?")[:1].upper()), r.marca)


def _quando(ts: float) -> str:
    seg = time.time() - ts
    if seg < 60:
        return "agora"
    if seg < 3600:
        return f"{int(seg // 60)} min"
    if seg < 86400:
        return f"{int(seg // 3600)} h"
    return time.strftime("%d/%m", time.localtime(ts))


class Central:
    def __init__(self, app, cfg, historico, gota):
        self.cfg = cfg
        self.historico = historico
        self.gota = gota
        self.expandidos: set[str] = set()
        self.aberta = False

        self.win = Gtk.ApplicationWindow(application=app, title="Mosaico Central", decorated=False)
        self.win.add_css_class("mosaico-gota")
        gota.tema.registrar(self.win)
        self.camada = iniciar_camada(self.win, "mosaico-central",
                                     ancoras=("top", "bottom", "left", "right"), teclado=True)
        if not self.camada:
            self.win.set_default_size(LARGURA + 60, 640)

        raiz = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.win.set_child(raiz)
        self.raiz = raiz

        self.painel = Ilha(LARGURA, usar_natural=True)
        self.painel.set_margin_top(cfg.margem_topo)
        self.painel.add_css_class("painel-central")
        self.painel.set_opacity(0)
        raiz.append(self.painel)
        self.mola = Mola(self.painel)

        self.conteudo = self._montar_conteudo()
        self.painel.pilha.add_child(self.conteudo)

        fora = Gtk.GestureClick()
        fora.connect("released", self._clique_fora)
        raiz.add_controller(fora)

        teclas = Gtk.EventControllerKey()
        teclas.connect("key-pressed", self._tecla)
        self.win.add_controller(teclas)

        historico.ouvintes.append(self._historico_mudou)
        gota.central_aberta = lambda: self.aberta

    # ------------------------------------------------------------ estrutura
    def _montar_conteudo(self):
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        caixa.add_css_class("central")

        cab = Gtk.Box(spacing=8)
        caixa.append(cab)
        titulos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        cab.append(titulos)
        t = Gtk.Label(label="Central", xalign=0)
        t.add_css_class("central-titulo")
        titulos.append(t)
        self.lbl_resumo = Gtk.Label(xalign=0)
        self.lbl_resumo.add_css_class("tempo")
        titulos.append(self.lbl_resumo)

        self.btn_np = Gtk.ToggleButton(valign=Gtk.Align.CENTER, tooltip_text="Não perturbe")
        self.btn_np.set_child(Adw.ButtonContent(icon_name="notifications-disabled-symbolic",
                                                label="Não perturbe"))
        self.btn_np.add_css_class("chip")
        self._np_handler = self.btn_np.connect("toggled", lambda *_: self.gota.alternar_nao_perturbe())
        cab.append(self.btn_np)

        self.btn_tema = Gtk.Button(valign=Gtk.Align.CENTER)
        self.btn_tema.add_css_class("chip")
        self.btn_tema.connect("clicked", lambda *_: self.gota.tema.proximo())
        cab.append(self.btn_tema)
        self._atualizar_btn_tema()
        self.gota.tema.ouvintes.append(self._atualizar_btn_tema)

        self.btn_limpar = Gtk.Button(icon_name="edit-clear-all-symbolic", valign=Gtk.Align.CENTER,
                                     tooltip_text="Limpar tudo")
        self.btn_limpar.add_css_class("chip")
        self.btn_limpar.connect("clicked", lambda *_: self.historico.limpar())
        cab.append(self.btn_limpar)

        self.rolagem = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True, max_content_height=520)
        self.lista = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.rolagem.set_child(self.lista)
        caixa.append(self.rolagem)
        return caixa

    def _atualizar_btn_tema(self):
        from .tema import ICONES, NOMES
        escolha = self.gota.tema.escolha
        self.btn_tema.set_child(Adw.ButtonContent(icon_name=ICONES[escolha], label=NOMES[escolha]))
        self.btn_tema.set_tooltip_text(f"Tema: {NOMES[escolha]} (clique para trocar)")

    def _reconstruir(self):
        while (f := self.lista.get_first_child()) is not None:
            self.lista.remove(f)

        total = len(self.historico.registros)
        grupos = self.historico.agrupado()
        self.lbl_resumo.set_label(
            "Nada por aqui" if total == 0 else
            f"{total} notificaç{'ão' if total == 1 else 'ões'} · {len(grupos)} app{'s' * (len(grupos) != 1)}")
        self.btn_limpar.set_sensitive(total > 0)
        with self.btn_np.handler_block(self._np_handler):
            self.btn_np.set_active(self.historico.nao_perturbe)

        if not grupos:
            vazio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=18, margin_bottom=22)
            vazio.add_css_class("vazio")
            icone = Gtk.Image(icon_name="weather-clear-night-symbolic", pixel_size=36)
            vazio.append(icone)
            vazio.append(Gtk.Label(label="Tudo em dia"))
            self.lista.append(vazio)
            return

        for chave, regs in grupos:
            self.lista.append(self._grupo(chave, regs))

    def _grupo(self, chave, regs):
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        caixa.add_css_class("grupo")

        cab = Gtk.Box(spacing=9)
        caixa.append(cab)
        ident = _identidade(regs[0])
        cab.append(visual.icone_app(ident, 24))
        nome = Gtk.Label(label=regs[0].app, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        nome.add_css_class("grupo-nome")
        cab.append(nome)
        if len(regs) > 1:
            qtd = Gtk.Label(label=str(len(regs)))
            qtd.add_css_class("fila")
            cab.append(qtd)
        cab.append(Gtk.Box(hexpand=True))
        limpar = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=f"Limpar {regs[0].app}")
        limpar.add_css_class("fechar")
        limpar.connect("clicked", lambda *_: self.historico.limpar_app(chave))
        cab.append(limpar)

        expandido = chave in self.expandidos
        visiveis = regs if expandido else regs[:POR_GRUPO]
        for r in visiveis:
            caixa.append(self._item(r))

        if len(regs) > POR_GRUPO:
            mais = Gtk.Button(label="Mostrar menos" if expandido else f"Mostrar mais {len(regs) - POR_GRUPO}")
            mais.add_css_class("link-mais")
            mais.connect("clicked", lambda *_: self._alternar_grupo(chave))
            caixa.append(mais)
        return caixa

    def _item(self, r):
        item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        item.add_css_class("item")

        linha = Gtk.Box(spacing=8)
        item.append(linha)
        titulo = Gtk.Label(label=r.resumo or r.app, xalign=0, hexpand=True,
                           ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
        titulo.add_css_class("item-titulo")
        linha.append(titulo)
        quando = Gtk.Label(label=_quando(r.quando))
        quando.add_css_class("tempo")
        linha.append(quando)
        remover = Gtk.Button(icon_name="window-close-symbolic", tooltip_text="Remover")
        remover.add_css_class("fechar")
        remover.add_css_class("discreto")
        remover.connect("clicked", lambda *_: self.historico.remover(r))
        linha.append(remover)

        if r.corpo:
            corpo = Gtk.Label(label=r.corpo, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                              lines=2, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
            corpo.add_css_class("corpo")
            item.append(corpo)

        if r.codigo or r.link:
            chips = Gtk.Box(spacing=6, margin_top=4)
            if r.codigo:
                b = botao(f"Copiar {r.codigo}", "edit-copy-symbolic", ("chip",))
                b.connect("clicked", self._copiar, r.codigo)
                chips.append(b)
            if r.link:
                b = botao("Abrir link", "external-link-symbolic", ("chip",))
                b.connect("clicked", lambda *_: (util.abrir(r.link), self.fechar()))
                chips.append(b)
            item.append(chips)
        return item

    def _copiar(self, b, codigo):
        util.copiar(codigo)
        b.set_child(Adw.ButtonContent(icon_name="object-select-symbolic", label="Copiado!"))

    def _alternar_grupo(self, chave):
        self.expandidos.symmetric_difference_update({chave})
        self._historico_mudou()

    # ------------------------------------------------------------ abrir/fechar
    def alternar(self):
        self.fechar() if self.aberta else self.abrir()

    def abrir(self):
        if self.aberta:
            return
        self.aberta = True
        self.gota.fechar_todas()   # já estão na lista; a ilha não deve cobrir a central
        self.expandidos.clear()
        self._reconstruir()
        if not self.win.get_visible():
            self.painel.w, self.painel.h = PILULA
            self.win.present()
        self.mola.ir(LARGURA, self._altura(), "abrir")

    def fechar(self):
        if not self.aberta:
            return
        self.aberta = False
        self.mola.ir(*PILULA, "fechar", ao_fim=self._fechou)

    def _fechou(self):
        if not self.aberta:
            self.win.set_visible(False)

    def _altura(self):
        return self.painel.altura_natural(self.conteudo)

    def _historico_mudou(self):
        if self.aberta:
            self._reconstruir()
            self.mola.ir(LARGURA, self._altura(), "trocar")

    # ------------------------------------------------------------ eventos
    def _clique_fora(self, gesto, _n, x, y):
        alvo = self.raiz.pick(x, y, Gtk.PickFlags.DEFAULT)
        while alvo is not None:
            if alvo is self.painel:
                return
            alvo = alvo.get_parent()
        self.fechar()

    def _tecla(self, _ctrl, tecla, _codigo, _estado):
        if tecla == Gdk.KEY_Escape:
            self.fechar()
            return True
        return False
