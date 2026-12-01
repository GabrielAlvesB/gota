"""Peças visuais compartilhadas entre a ilha e a central: avatar, selo, cores."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk  # noqa: E402

from .marcas import Identidade  # noqa: E402

_provedor = None
_cores: set[str] = set()


def classe_cor(cor_hex: str) -> str:
    """Classe CSS com fundo na cor dada (criada sob demanda)."""
    global _provedor
    cor = cor_hex.lower().lstrip("#")
    if cor not in _cores:
        _cores.add(cor)
        if _provedor is None:
            _provedor = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), _provedor, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        _provedor.load_from_string("".join(
            f".fundo-{c} {{ background-color: #{c}; }}" for c in sorted(_cores)))
    return f"fundo-{cor}"


def _hex(rgb):
    return "%02x%02x%02x" % tuple(int(max(0, min(1, c)) * 255) for c in rgb)


def icone_app(ident: Identidade | None, tamanho: int, acento=(0.6, 0.5, 1.0)) -> Gtk.Widget:
    """O ícone do app no estilo certo: colorido, glifo branco sobre a cor da marca, ou letra."""
    caixa = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.CENTER, hexpand=False, vexpand=False)
    caixa.set_size_request(tamanho, tamanho)
    caixa.set_overflow(Gtk.Overflow.HIDDEN)
    caixa.add_css_class("icone-app")
    cor = (ident.cor if ident and ident.cor else None) or "#" + _hex(acento)
    v = ident.visual if ident else None

    if v and v.gicon is not None and not v.glifo:
        caixa.add_css_class("colorido")
        img = Gtk.Image(gicon=v.gicon, pixel_size=int(tamanho * 0.78), hexpand=True, halign=Gtk.Align.CENTER)
        caixa.append(img)
    elif v and v.gicon is not None:
        caixa.add_css_class("glifo")
        caixa.add_css_class(classe_cor(cor))
        img = Gtk.Image(gicon=v.gicon, pixel_size=int(tamanho * 0.56), hexpand=True, halign=Gtk.Align.CENTER)
        caixa.append(img)
    else:
        caixa.add_css_class("letra")
        caixa.add_css_class(classe_cor(cor))
        lbl = Gtk.Label(label=(v.letra if v and v.letra else "•"), hexpand=True)
        attrs = f'<span size="{int(tamanho * 0.5)}pt" weight="heavy">'
        lbl.set_markup(f"{attrs}{lbl.get_label()}</span>")
        caixa.append(lbl)
    return caixa


class FotoQuadrada(Gtk.Widget):
    """Foto em tamanho fixo, cortada para preencher (Gtk.Picture pede o tamanho original)."""
    __gtype_name__ = "MosaicoFotoQuadrada"

    def __init__(self, textura: Gdk.Texture, tamanho: int):
        super().__init__()
        self.textura = textura
        self.tamanho = tamanho

    def do_measure(self, orientation, for_size):
        return self.tamanho, self.tamanho, -1, -1

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        tw, th = self.textura.get_width(), self.textura.get_height()
        if not (w and h and tw and th):
            return
        escala = max(w / tw, h / th)
        dw, dh = tw * escala, th * escala
        snapshot.push_clip(Graphene.Rect().init(0, 0, w, h))
        snapshot.append_scaled_texture(self.textura, Gsk.ScalingFilter.TRILINEAR,
                                       Graphene.Rect().init((w - dw) / 2, (h - dh) / 2, dw, dh))
        snapshot.pop()


def avatar(ident: Identidade | None, textura: Gdk.Texture | None, tamanho: int, acento) -> Gtk.Widget:
    """Foto (se houver) com o ícone do app como selo; senão, o ícone do app grande."""
    if textura is None:
        w = icone_app(ident, tamanho, acento)
        w.add_css_class("avatar")
        return w

    sobre = Gtk.Overlay(halign=Gtk.Align.START, valign=Gtk.Align.START, hexpand=False)
    foto_caixa = Gtk.Box(margin_end=5, margin_bottom=5, hexpand=False, vexpand=False)  # espaço p/ o selo
    foto_caixa.set_size_request(tamanho, tamanho)
    foto_caixa.set_overflow(Gtk.Overflow.HIDDEN)
    foto_caixa.add_css_class("avatar")
    foto_caixa.add_css_class("foto")
    foto = FotoQuadrada(textura, tamanho)
    foto_caixa.append(foto)
    sobre.set_child(foto_caixa)
    if ident is not None:
        selo = icone_app(ident, max(16, tamanho // 2 - 2), acento)
        selo.add_css_class("selo")
        selo.set_halign(Gtk.Align.END)
        selo.set_valign(Gtk.Align.END)
        sobre.add_overlay(selo)
    return sobre
