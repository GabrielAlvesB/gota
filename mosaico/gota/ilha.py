"""A ilha: janela no topo, morph com mola, cartão da notificação e fila."""

import colorsys
import math
import time
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402
except (ValueError, ImportError):
    LayerShell = None

from . import util, visual  # noqa: E402
from .marcas import Identidade, Visual  # noqa: E402
from .notificacao import CRITICA, Notificacao, limpar_markup, texto_puro  # noqa: E402

# Motivos de fechamento (especificação freedesktop)
EXPIRADA, DISPENSADA, FECHADA_PELO_APP = 1, 2, 3

PILULA = (38.0, 10.0)   # tamanho da gota antes de nascer / depois de sumir
ALTURA_MAX_CORPO = 260  # px do corpo expandido; passou disso, rola
SOMBRA = 46             # espaço lateral para o brilho não ser cortado
ALTURA_JANELA = 360
SILENCIO_SEG = 3600


def _clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def iniciar_camada(win, nome, ancoras=("top",), teclado=False) -> bool:
    """Prende a janela como camada do Wayland (topo da tela, acima das janelas)."""
    if not (LayerShell and LayerShell.is_supported()):
        return False
    LayerShell.init_for_window(win)
    LayerShell.set_namespace(win, nome)
    LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
    bordas = {"top": LayerShell.Edge.TOP, "bottom": LayerShell.Edge.BOTTOM,
              "left": LayerShell.Edge.LEFT, "right": LayerShell.Edge.RIGHT}
    for a in ancoras:
        LayerShell.set_anchor(win, bordas[a], True)
    LayerShell.set_keyboard_mode(
        win, LayerShell.KeyboardMode.EXCLUSIVE if teclado else LayerShell.KeyboardMode.NONE)
    LayerShell.set_exclusive_zone(win, -1 if len(ancoras) == 4 else 0)
    return True


# ======================================================================
#  Ilha: um widget cujo tamanho é animado, recortando o conteúdo
# ======================================================================

class Ilha(Gtk.Widget):
    __gtype_name__ = "MosaicoIlha"

    def __init__(self, largura_conteudo: int, usar_natural=False):
        super().__init__()
        self.w, self.h = PILULA
        self.largura_conteudo = largura_conteudo
        self.usar_natural = usar_natural
        self.add_css_class("ilha")
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.START)

        self.pilha = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE,
            transition_duration=230,
            hhomogeneous=False,
            vhomogeneous=False,
        )
        self.pilha.set_parent(self)

    def altura_natural(self, widget: Gtk.Widget) -> int:
        # Na largura fixa, o mínimo é a altura real; o "natural" do GtkBox supõe
        # filhos mais estreitos e sobra espaço. Listas roláveis usam o natural.
        minimo, natural, _, _ = widget.measure(Gtk.Orientation.VERTICAL, self.largura_conteudo)
        return natural if self.usar_natural else minimo

    def do_measure(self, orientation, for_size):
        v = self.w if orientation == Gtk.Orientation.HORIZONTAL else self.h
        v = max(1, int(round(v)))
        return v, v, -1, -1

    def do_size_allocate(self, width, height, baseline):
        cw = self.largura_conteudo
        ch = max(height, self.altura_natural(self.pilha))
        ponto = Graphene.Point()
        ponto.init((width - cw) / 2, 0)
        self.pilha.allocate(cw, ch, -1, Gsk.Transform().translate(ponto))

    def do_dispose(self):
        if self.pilha is not None:
            self.pilha.unparent()
            self.pilha = None


class Mola:
    """Anima uma Ilha entre tamanhos com uma mola (o efeito "gota")."""

    AMORTECIMENTO = {"abrir": 0.62, "trocar": 0.80, "fechar": 0.90}

    def __init__(self, ilha: Ilha, ao_passo=None):
        self.ilha = ilha
        self.ao_passo = ao_passo or (lambda: None)
        self.animacao = None
        self.fase = None

    def ir(self, alvo_w, alvo_h, fase, ao_fim=None):
        if self.animacao is not None:
            self.animacao.pause()
        self.fase = fase
        ilha = self.ilha
        de_w, de_h = ilha.w, ilha.h
        opac_ilha, opac_pilha = ilha.get_opacity(), ilha.pilha.get_opacity()

        def passo(p):
            ilha.w = max(8.0, de_w + (alvo_w - de_w) * p)
            ilha.h = max(6.0, de_h + (alvo_h - de_h) * p)
            if fase == "abrir":
                ilha.set_opacity(max(opac_ilha, _clamp(p * 3)))
                ilha.pilha.set_opacity(_clamp((p - 0.35) / 0.45))
            elif fase == "fechar":
                ilha.pilha.set_opacity(min(opac_pilha, _clamp(1 - p * 2.6)))
                ilha.set_opacity(min(opac_ilha, _clamp(1 - (p - 0.45) / 0.55)))
            else:
                ilha.set_opacity(1)
                ilha.pilha.set_opacity(1)
            ilha.queue_resize()
            self.ao_passo()

        mola = Adw.SpringParams.new(self.AMORTECIMENTO[fase], 1.0, 260.0)
        anim = Adw.SpringAnimation.new(ilha, 0.0, 1.0, mola, Adw.CallbackAnimationTarget.new(passo))

        def fim(*_):
            self.animacao = None
            self.fase = None
            if ao_fim:
                ao_fim()

        anim.connect("done", fim)
        self.animacao = anim
        anim.play()


# ======================================================================
#  Cartão: o conteúdo de uma notificação
# ======================================================================

def botao(rotulo, icone=None, classes=("acao",)):
    b = Gtk.Button()
    if icone:
        b.set_child(Adw.ButtonContent(icon_name=icone, label=rotulo, can_shrink=True))
    else:
        b.set_label(rotulo)
        b.get_child().set_ellipsize(Pango.EllipsizeMode.END)
    for c in classes:
        b.add_css_class(c)
    return b


class Cartao(Gtk.Box):
    def __init__(self, gota: "Gota", n: Notificacao):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.gota = gota
        self.n = n
        self.fracao = 1.0  # tempo restante (1 → 0), desenhado no mosaico
        self.add_css_class("cartao")

        topo = Gtk.Box(spacing=12)
        self.append(topo)

        self.moldura_avatar = Gtk.Box(valign=Gtk.Align.START)
        topo.append(self.moldura_avatar)

        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        topo.append(textos)

        cab = Gtk.Box(spacing=5)
        textos.append(cab)
        self.lbl_app = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=22)
        self.lbl_app.add_css_class("app")
        cab.append(self.lbl_app)
        ponto = Gtk.Label(label="•")
        ponto.add_css_class("ponto")
        cab.append(ponto)
        self.lbl_tempo = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)
        self.lbl_tempo.add_css_class("tempo")
        cab.append(self.lbl_tempo)
        cab.append(Gtk.Box(hexpand=True))

        # "Ver mais" fica no cabeçalho para não ocupar uma linha a mais
        self.btn_mais = Gtk.Button(label="Ver mais", valign=Gtk.Align.CENTER, visible=False)
        self.btn_mais.add_css_class("mais")
        self.btn_mais.connect("clicked", lambda *_: self._alternar_expandido())
        cab.append(self.btn_mais)

        self.btn_fila = Gtk.Button(visible=False, valign=Gtk.Align.CENTER,
                                   tooltip_text="Ver todas na central")
        self.btn_fila.add_css_class("fila")
        self.btn_fila.connect("clicked", lambda *_: gota.abrir_central())
        cab.append(self.btn_fila)

        self.btn_silenciar = Gtk.Button(icon_name="notifications-disabled-symbolic",
                                        valign=Gtk.Align.CENTER, tooltip_text="Silenciar este app por 1 hora")
        self.btn_silenciar.add_css_class("fechar")
        self.btn_silenciar.connect("clicked", lambda *_: gota.silenciar(self.n))
        cab.append(self.btn_silenciar)

        self.btn_fechar = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER,
                                     tooltip_text="Dispensar")
        self.btn_fechar.add_css_class("fechar")
        self.btn_fechar.connect("clicked", lambda *_: gota.fechar(self.n.id, DISPENSADA))
        cab.append(self.btn_fechar)

        self.lbl_titulo = self._rotulo("titulo", 2)
        textos.append(self.lbl_titulo)
        self.lbl_corpo = self._rotulo("corpo", gota.cfg.max_linhas)
        self.lbl_corpo.set_use_markup(True)
        # Corpo expandido rola dentro da ilha em vez de crescer sem limite.
        self.rolagem_corpo = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True, child=self.lbl_corpo)
        textos.append(self.rolagem_corpo)
        self.expandido = False

        self.progresso = Gtk.ProgressBar(visible=False, margin_top=2)
        self.progresso.add_css_class("progresso")
        self.append(self.progresso)

        self.acoes = Gtk.Box(spacing=8, homogeneous=True, visible=False)
        self.append(self.acoes)

        self.mosaico = Gtk.DrawingArea(content_height=4, margin_top=1)
        self.mosaico.set_draw_func(self._desenhar_mosaico)
        self.append(self.mosaico)

        self.atualizar(n)
        self.mostrar_controles(False)

    @staticmethod
    def _rotulo(classe, linhas):
        lbl = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                        lines=linhas, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
        lbl.add_css_class(classe)
        return lbl

    # ------------------------------------------------------------------
    def atualizar(self, n: Notificacao):
        """Atualiza no lugar (ex.: barra de progresso que muda a cada segundo)."""
        mudou_visual = (self.moldura_avatar.get_first_child() is None
                        or n.textura is not self.n.textura or n.identidade is not self.n.identidade)
        self.n = n
        self.lbl_app.set_markup(
            f'<span foreground="#{visual._hex(self.gota.tema.cor_texto(n.acento))}">'
            f'{GLib.markup_escape_text(n.app or "Notificação")}</span>')
        tempo = _tempo_relativo(n.criada)
        if n.identidade and n.identidade.via:
            tempo += f" · via {n.identidade.via}"
        self.lbl_tempo.set_label(tempo)

        self.lbl_titulo.set_label(" ".join(n.resumo.split()))
        self.lbl_titulo.set_visible(bool(n.resumo))
        self._preencher_corpo()
        self.rolagem_corpo.set_visible(bool(n.corpo.strip()))

        self.progresso.set_visible(n.valor is not None)
        if n.valor is not None:
            self.progresso.set_fraction(_clamp(n.valor / 100))

        if mudou_visual:
            while (f := self.moldura_avatar.get_first_child()) is not None:
                self.moldura_avatar.remove(f)
            self.moldura_avatar.append(visual.avatar(n.identidade, n.textura, 44, n.acento))
        self._montar_acoes(n)
        self.mosaico.queue_draw()

    def _preencher_corpo(self):
        cfg = self.gota.cfg
        curto, cortado = resumir(texto_puro(limpar_markup(self.n.corpo)), cfg.max_caracteres, cfg.max_linhas)
        self.btn_mais.set_visible(cortado)
        if self.expandido and cortado:
            self.lbl_corpo.set_lines(-1)
            self.lbl_corpo.set_markup(limpar_markup(self.n.corpo))
        elif cortado:
            self.lbl_corpo.set_lines(cfg.max_linhas)
            self.lbl_corpo.set_markup(GLib.markup_escape_text(curto))
        else:
            self.lbl_corpo.set_lines(cfg.max_linhas)
            self.lbl_corpo.set_markup(limpar_markup(self.n.corpo))

    def _alternar_expandido(self):
        self.expandido = not self.expandido
        self.btn_mais.set_label("Ver menos" if self.expandido else "Ver mais")
        largura = self.lbl_corpo.get_width()
        self._preencher_corpo()
        if self.expandido:
            _, natural, _, _ = self.lbl_corpo.measure(Gtk.Orientation.VERTICAL, max(1, largura))
            self.rolagem_corpo.set_max_content_height(ALTURA_MAX_CORPO)
            self.rolagem_corpo.set_min_content_height(min(natural, ALTURA_MAX_CORPO))
            self.rolagem_corpo.set_vscrollbar_policy(Gtk.PolicyType.AUTOMATIC)
        else:
            self.rolagem_corpo.set_vscrollbar_policy(Gtk.PolicyType.NEVER)
            self.rolagem_corpo.set_min_content_height(-1)
            self.rolagem_corpo.get_vadjustment().set_value(0)
        self.gota.redimensionar()

    def _montar_acoes(self, n):
        while (f := self.acoes.get_first_child()) is not None:
            self.acoes.remove(f)
        botoes = []
        # Atalhos inteligentes primeiro: são o que você mais quer clicar.
        if n.codigo:
            b = botao(f"Copiar {n.codigo}", "edit-copy-symbolic")
            b.connect("clicked", self._copiar_codigo)
            botoes.append(b)
        if n.link and len(botoes) < 3:
            b = botao("Abrir link", "external-link-symbolic")
            b.connect("clicked", lambda *_: (util.abrir(self.n.link), self.gota.fechar(self.n.id, DISPENSADA)))
            botoes.append(b)
        for chave, rotulo in n.acoes_visiveis[: 3 - len(botoes)]:
            b = botao(rotulo or chave)
            b.connect("clicked", lambda _b, c=chave: self.gota.acionar(self.n.id, c))
            botoes.append(b)
        for i, b in enumerate(botoes):
            if i == 0:
                b.add_css_class("primaria")
            self.acoes.append(b)
        self.acoes.set_visible(bool(botoes))

    def _copiar_codigo(self, b):
        util.copiar(self.n.codigo)
        b.set_child(Adw.ButtonContent(icon_name="object-select-symbolic", label="Copiado!"))
        id_ = self.n.id
        GLib.timeout_add(900, lambda: self.gota.fechar(id_, DISPENSADA) and False)

    def definir_fila(self, quantidade: int):
        self.btn_fila.set_label(f"+{quantidade}")
        self.btn_fila.set_visible(quantidade > 0)

    def mostrar_controles(self, visivel: bool):
        self.btn_fechar.set_opacity(1 if visivel else 0)
        self.btn_silenciar.set_opacity(1 if visivel else 0)
        self.btn_silenciar.set_visible(not self.n.interna)

    # ------------------------------------------------------------------
    def _desenhar_mosaico(self, _area, cr, largura, altura):
        """O timer: ladrilhos que se apagam da direita para a esquerda."""
        lado, vao = 9, 3
        qtd = max(1, int((largura + vao) // (lado + vao)))
        total = qtd * lado + (qtd - 1) * vao
        x0 = (largura - total) / 2
        sem_tempo = self.gota.duracao(self.n) == 0
        frac = 1.0 if sem_tempo else self.fracao

        h, s, v = colorsys.rgb_to_hsv(*self.n.acento)
        for i in range(qtd):
            t = i / max(1, qtd - 1)
            r, g, b = colorsys.hsv_to_rgb((h + 0.13 * t) % 1.0, s, v)
            cheio = _clamp(frac * qtd - i)
            alfa = 0.35 if sem_tempo else 0.10 + 0.80 * cheio
            cr.set_source_rgba(r, g, b, alfa)
            _retangulo_arredondado(cr, x0 + i * (lado + vao), 0, lado, altura, 2)
            cr.fill()


# ======================================================================
#  Gota: janela + fila + animações
# ======================================================================

class Gota:
    def __init__(self, app: Gtk.Application, cfg, historico, tema, ao_fechar=None, ao_acionar=None):
        self.cfg = cfg
        self.historico = historico
        self.tema = tema
        self.ao_fechar = ao_fechar or (lambda id_, motivo: None)
        self.ao_acionar = ao_acionar or (lambda id_, chave: None)
        self.ao_abrir_central = lambda: None
        self.central_aberta = lambda: False

        self.atual: Notificacao | None = None
        self.cartao: Cartao | None = None
        self.fila: list[Notificacao] = []
        self.silenciados: dict[str, float] = {}
        self._internas: dict[int, dict] = {}
        self._proximo_interno = 2_000_000_000
        self._timer = 0
        self._decorrido = 0.0
        self._ultimo_tick = 0.0
        self._mouse_dentro = False
        self._vista: int | None = None   # id da notificação que o mouse já visitou
        self._timer_saida = 0

        self.largura_janela = cfg.largura + 2 * SOMBRA
        self._carregar_css()
        self._criar_janela(app)
        tema.registrar(self.win)
        tema.ouvintes.append(self._tema_mudou)

    # ------------------------------------------------------------ janela
    def _carregar_css(self):
        display = Gdk.Display.get_default()
        base = Gtk.CssProvider()
        base.load_from_path(str(Path(__file__).with_name("estilo.css")))
        Gtk.StyleContext.add_provider_for_display(display, base, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self._css_acento = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(display, self._css_acento,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    def _criar_janela(self, app):
        self.win = Gtk.ApplicationWindow(application=app, title="Mosaico Gota",
                                         decorated=False, resizable=False)
        self.win.add_css_class("mosaico-gota")

        self.camada = iniciar_camada(self.win, "mosaico-gota")
        if self.camada:
            LayerShell.set_margin(self.win, LayerShell.Edge.TOP, 0)
        else:
            print("[gota] gtk4-layer-shell indisponível — a ilha não vai ficar presa no topo.\n"
                  "       Instale com: sudo pacman -S gtk4-layer-shell")

        raiz = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        raiz.set_size_request(self.largura_janela, ALTURA_JANELA)
        self.win.set_child(raiz)

        self.ilha = Ilha(self.cfg.largura)
        self.ilha.set_margin_top(self.cfg.margem_topo)
        self.ilha.set_opacity(0)
        raiz.append(self.ilha)
        self.mola = Mola(self.ilha, self._atualizar_regiao)

        movimento = Gtk.EventControllerMotion()
        movimento.connect("enter", lambda *_: self._mouse(True))
        movimento.connect("leave", lambda *_: self._mouse(False))
        self.ilha.add_controller(movimento)

        clique = Gtk.GestureClick(button=0)
        clique.connect("released", self._clique)
        self.ilha.add_controller(clique)

        arrastar = Gtk.GestureDrag()
        arrastar.connect("drag-end", self._arrastou)
        self.ilha.add_controller(arrastar)

        rolar = Gtk.EventControllerScroll(
            flags=Gtk.EventControllerScrollFlags.VERTICAL | Gtk.EventControllerScrollFlags.DISCRETE)
        rolar.connect("scroll", self._rolou)
        self.ilha.add_controller(rolar)

        self.win.connect("map", lambda *_: GLib.idle_add(self._atualizar_regiao))

    def _atualizar_regiao(self):
        """Só a ilha recebe cliques; o resto da janela é transparente ao mouse."""
        superficie = self.win.get_surface()
        if superficie is None:
            return False
        largura = self.win.get_width() or self.largura_janela
        w, h = int(self.ilha.w) + 2, int(self.ilha.h) + 2
        x, y = int((largura - w) / 2), self.cfg.margem_topo
        superficie.set_input_region(cairo.Region(cairo.RectangleInt(x, y, w, h)))
        return False

    # ------------------------------------------------------------ entrada
    def receber(self, n: Notificacao):
        """Porta de entrada: registra no histórico e decide se aparece na tela."""
        self.historico.adicionar(n)
        if self.central_aberta() and n.urgencia < CRITICA:
            return
        if n.urgencia < CRITICA and not n.interna:
            ate = self.silenciados.get(n.chave_app, 0)
            if ate > time.time():
                return
            if self.historico.nao_perturbe:
                return
        self.adicionar(n)

    def interna(self, titulo, corpo="", icone="notifications-symbolic",
                acoes=(), cor="#8e7dff", timeout=3500):
        """Mostra um aviso da própria Gota. acoes = [(rótulo, função), ...]"""
        id_ = self._proximo_interno
        self._proximo_interno += 1
        ident = Identidade("Mosaico", cor, Visual(glifo=True, gicon=_gicon(icone)), chave="mosaico")
        from .notificacao import hex_para_rgb
        n = Notificacao(id=id_, app="Mosaico", resumo=titulo, corpo=GLib.markup_escape_text(corpo),
                        acoes=[(f"i{i}", r) for i, (r, _) in enumerate(acoes)], timeout=timeout,
                        identidade=ident, acento=hex_para_rgb(cor), interna=True)
        self._internas[id_] = {f"i{i}": f for i, (_, f) in enumerate(acoes)}
        if not self.central_aberta():   # a central já mostra o estado
            self.adicionar(n)

    # ------------------------------------------------------------ recursos úteis
    def silenciar(self, n: Notificacao):
        chave, nome = n.chave_app, n.app
        self.silenciados[chave] = time.time() + SILENCIO_SEG
        for q in [q for q in self.fila if q.chave_app == chave]:
            self.fechar(q.id, DISPENSADA)
        self.fechar(n.id, DISPENSADA)

        def desfazer():
            self.silenciados.pop(chave, None)

        self.interna(f"{nome} silenciado por 1 hora",
                     "As notificações continuam guardadas na central.",
                     icone="notifications-disabled-symbolic",
                     acoes=[("Desfazer", desfazer)])

    def alternar_nao_perturbe(self):
        ativo = not self.historico.nao_perturbe
        self.historico.definir_nao_perturbe(ativo)
        if ativo:
            self.interna("Não perturbe ativado",
                         "Só alertas críticos aparecem. O resto fica na central (Meta+N).",
                         icone="notifications-disabled-symbolic", cor="#6e6e80")
        else:
            self.interna("Não perturbe desativado", icone="notifications-symbolic")

    def _tema_mudou(self):
        if self.cartao is not None:          # recolore o nome do app no cartão visível
            self.cartao.atualizar(self.cartao.n)

    def abrir_central(self):
        self.ao_abrir_central()

    # ------------------------------------------------------------ fila
    def adicionar(self, n: Notificacao):
        if self.atual and self.atual.id == n.id:
            n.criada = self.atual.criada
            self.atual = n
            self.cartao.atualizar(n)
            self._aplicar_acento(n)
            self.mola.ir(self.cfg.largura, self.ilha.altura_natural(self.cartao), "trocar")
            self._iniciar_timer()
            return
        for i, q in enumerate(self.fila):
            if q.id == n.id:
                self.fila[i] = n
                return
        if self.atual is None:
            self._mostrar(n)
        elif (n.urgencia == CRITICA and self.atual.urgencia < CRITICA) or n.interna:
            self.fila.insert(0, self.atual)   # crítica e avisos da Gota furam a fila
            self._mostrar(n)
        else:
            self.fila.append(n)
            self.cartao.definir_fila(len(self.fila))

    def fechar(self, id_: int, motivo: int) -> bool:
        if self.atual and self.atual.id == id_:
            n, self.atual = self.atual, None
            self._parar_timer()
            self._avisar_fechada(n, motivo)
            if self.fila:
                self._mostrar(self.fila.pop(0))
            else:
                self._recolher()
            return True
        for q in self.fila:
            if q.id == id_:
                self.fila.remove(q)
                self._avisar_fechada(q, motivo)
                if self.cartao:
                    self.cartao.definir_fila(len(self.fila))
                return True
        return False

    def _avisar_fechada(self, n, motivo):
        if n.interna:
            self._internas.pop(n.id, None)
        else:
            self.ao_fechar(n.id, motivo)

    def fechar_todas(self):
        for q in self.fila:
            self._avisar_fechada(q, DISPENSADA)
        self.fila.clear()
        if self.atual:
            self.fechar(self.atual.id, DISPENSADA)

    def acionar(self, id_: int, chave: str):
        n = self.atual
        if not n or n.id != id_:
            return
        if n.interna:
            funcao = self._internas.get(id_, {}).get(chave)
            if funcao:
                funcao()
        else:
            self.ao_acionar(id_, chave)
        if not n.residente:
            self.fechar(id_, DISPENSADA)

    # ------------------------------------------------------------ exibição
    def _mostrar(self, n: Notificacao):
        self.atual = n
        anterior = self.cartao
        self.cartao = Cartao(self, n)
        self.cartao.definir_fila(len(self.fila))
        self.cartao.mostrar_controles(self._mouse_dentro)
        self.ilha.pilha.add_child(self.cartao)
        self.ilha.pilha.set_visible_child(self.cartao)
        if anterior is not None:
            GLib.timeout_add(self.ilha.pilha.get_transition_duration() + 40,
                             self._remover_cartao, anterior)

        self._aplicar_acento(n)
        self._cancelar_saida()
        self._vista = n.id if self._mouse_dentro else None
        alvo_h = self.ilha.altura_natural(self.cartao)

        if not self.win.get_visible() or self.mola.fase == "fechar":
            if not self.win.get_visible():
                self.ilha.w, self.ilha.h = PILULA
                self.win.present()
            self.mola.ir(self.cfg.largura, alvo_h, "abrir")
        else:
            self.mola.ir(self.cfg.largura, alvo_h, "trocar")
        self._iniciar_timer()

    def redimensionar(self):
        if self.cartao:
            self.mola.ir(self.cfg.largura, self.ilha.altura_natural(self.cartao), "trocar")

    def _remover_cartao(self, cartao):
        if cartao is not self.cartao and cartao.get_parent() is self.ilha.pilha:
            self.ilha.pilha.remove(cartao)
        return False

    def _recolher(self):
        self.mola.ir(*PILULA, "fechar", ao_fim=self._recolheu)

    def _recolheu(self):
        if self.atual is None:
            self.win.set_visible(False)
            while (filho := self.ilha.pilha.get_first_child()) is not None:
                self.ilha.pilha.remove(filho)
            self.cartao = None

    def _aplicar_acento(self, n: Notificacao):
        cor = "#" + visual._hex(n.acento)
        self._css_acento.load_from_string(
            f".ilha.notif {{ border-color: alpha({cor}, 0.40);"
            f" box-shadow: 0 12px 36px alpha({cor}, 0.26), 0 3px 10px rgba(0,0,0,0.5); }}"
            f" .ilha progressbar.progresso > trough > progress {{ background-color: {cor}; }}")
        self.ilha.add_css_class("notif")
        if n.urgencia == CRITICA:
            self.ilha.add_css_class("critica")
        else:
            self.ilha.remove_css_class("critica")

    # ------------------------------------------------------------ tempo
    def duracao(self, n: Notificacao) -> int:
        if n.urgencia == CRITICA or n.timeout == 0:
            return 0
        if n.timeout > 0:
            return max(2000, n.timeout)
        extra = 45 * len(n.resumo + n.corpo)  # textos longos ficam mais tempo
        if n.codigo:
            extra += 8000                      # dá tempo de copiar o código
        return min(self.cfg.tempo_maximo + (8000 if n.codigo else 0), self.cfg.tempo_padrao + extra)

    def _iniciar_timer(self):
        self._parar_timer()
        self._decorrido = 0.0
        self._ultimo_tick = time.monotonic()
        if self.cartao:
            self.cartao.fracao = 1.0
        if self.atual and self.duracao(self.atual) > 0:
            self._timer = GLib.timeout_add(33, self._tick)

    def _parar_timer(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _tick(self):
        agora = time.monotonic()
        dt, self._ultimo_tick = (agora - self._ultimo_tick) * 1000, agora
        n = self.atual
        if n is None or self.cartao is None:
            self._timer = 0
            return False
        if not (self._mouse_dentro and self.cfg.pausar_no_mouse):
            self._decorrido += dt
        duracao = self.duracao(n)
        self.cartao.fracao = _clamp(1 - self._decorrido / duracao)
        self.cartao.mosaico.queue_draw()
        if self._decorrido >= duracao:
            self._timer = 0
            self.fechar(n.id, EXPIRADA)
            return False
        return True

    # ------------------------------------------------------------ interação
    def _mouse(self, dentro):
        self._mouse_dentro = dentro
        if self.cartao:
            self.cartao.mostrar_controles(dentro)
        if dentro:
            self._cancelar_saida()
            if self.atual:
                self._vista = self.atual.id
        elif (self.cfg.fechar_ao_sair and self.atual and self._vista == self.atual.id
              and self.duracao(self.atual) > 0):   # críticas/fixas não fecham sozinhas
            # pequena folga: se o mouse voltar logo, não fecha
            self._timer_saida = GLib.timeout_add(350, self._saiu, self.atual.id)

    def _saiu(self, id_):
        self._timer_saida = 0
        if not self._mouse_dentro:
            self.fechar(id_, DISPENSADA)
        return False

    def _cancelar_saida(self):
        if self._timer_saida:
            GLib.source_remove(self._timer_saida)
            self._timer_saida = 0

    def _clique(self, gesto, _n, x, y):
        if self.atual is None:
            return
        alvo = self.ilha.pick(x, y, Gtk.PickFlags.DEFAULT)
        while alvo is not None and alvo is not self.ilha:
            if isinstance(alvo, Gtk.Button):
                return  # botões cuidam de si
            alvo = alvo.get_parent()
        botao_mouse = gesto.get_current_button()
        if botao_mouse == 3:
            self.fechar_todas()                  # direito: limpa tudo
        elif botao_mouse == 2:
            self.fechar(self.atual.id, DISPENSADA)
        elif self.atual.acao_padrao:
            self.acionar(self.atual.id, "default")  # esquerdo: abre o app
        elif self.atual.link:
            util.abrir(self.atual.link)
            self.fechar(self.atual.id, DISPENSADA)
        else:
            self.fechar(self.atual.id, DISPENSADA)

    def _arrastou(self, _gesto, _dx, dy):
        if dy < -18 and self.atual:              # arrastar pra cima dispensa
            self.fechar(self.atual.id, DISPENSADA)

    def _rolou(self, _ctrl, _dx, dy):
        if not self.fila or self.atual is None:  # rolar navega pela fila
            return False
        if dy > 0:
            self.fila.append(self.atual)
            self._mostrar(self.fila.pop(0))
        else:
            self.fila.insert(0, self.atual)
            self._mostrar(self.fila.pop())
        return True


# ======================================================================
#  utilitários
# ======================================================================

def resumir(texto: str, max_caracteres: int, max_linhas: int) -> tuple[str, bool]:
    """Prévia curta do corpo: junta parágrafos e corta em palavra. → (texto, cortado)"""
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    junto = " ".join(" ".join(linhas).split())
    cortado = len(junto) > max_caracteres or len(linhas) > max_linhas
    if len(junto) > max_caracteres:
        junto = junto[:max_caracteres].rsplit(" ", 1)[0].rstrip(" ,.;:-") or junto[:max_caracteres]
    if cortado:
        junto += "…"
    return junto, cortado


def _gicon(nome):
    from gi.repository import Gio
    return Gio.ThemedIcon.new(nome)


def _tempo_relativo(criada: float) -> str:
    seg = time.monotonic() - criada
    if seg < 60:
        return "agora"
    if seg < 3600:
        return f"há {int(seg // 60)} min"
    return f"há {int(seg // 3600)} h"


def _retangulo_arredondado(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()
