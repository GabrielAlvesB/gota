"""Modelo de notificação: identidade do app, imagem, cor e atalhos inteligentes."""

import colorsys
import html
import math
import re
import time
from dataclasses import dataclass, field

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from .marcas import Identidade, Visual, identificar, separar_origem  # noqa: E402

BAIXA, NORMAL, CRITICA = 0, 1, 2

ACENTO_PADRAO = {
    BAIXA: (0.56, 0.62, 0.74),
    NORMAL: (0.62, 0.50, 1.00),
    CRITICA: (1.00, 0.27, 0.23),
}


@dataclass
class Notificacao:
    id: int
    app: str = ""
    resumo: str = ""
    corpo: str = ""
    acoes: list = field(default_factory=list)   # [(chave, rótulo), ...]
    urgencia: int = NORMAL
    timeout: int = -1         # ms; -1 = padrão do servidor, 0 = não expira
    valor: int | None = None  # barra de progresso (0–100)
    residente: bool = False
    transitoria: bool = False
    identidade: Identidade | None = None
    textura: Gdk.Texture | None = None    # imagem enviada pelo app (avatar, capa…)
    acento: tuple = ACENTO_PADRAO[NORMAL]
    codigo: str | None = None   # código de verificação detectado
    link: str | None = None     # primeiro link do texto
    interna: bool = False       # gerada pela própria Gota
    criada: float = field(default_factory=time.monotonic)
    quando: float = field(default_factory=time.time)

    @property
    def acao_padrao(self):
        return next((c for c, _ in self.acoes if c == "default"), None)

    @property
    def acoes_visiveis(self):
        # "settings" é o botão que Chrome/Edge põem em toda notificação de site
        # (só abre as configurações do navegador) — não ajuda, então some.
        return [(c, r) for c, r in self.acoes if c not in ("default", "settings")]

    @property
    def chave_app(self):
        return self.identidade.chave if self.identidade else self.app.lower()


# ---------------------------------------------------------------- texto

def limpar_markup(texto: str) -> str:
    """Deixa o corpo seguro para Pango (a especificação permite b, i, u, a, img)."""
    texto = re.sub(r"<img[^>]*>", "", texto or "")
    texto = re.sub(r"<br\s*/?>", "\n", texto, flags=re.I)
    try:
        Pango.parse_markup(texto, -1, "\0")
        return texto
    except GLib.Error:
        return GLib.markup_escape_text(texto)


def texto_puro(texto: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", texto or "")).strip()


_PALAVRAS_CODIGO = re.compile(
    r"\b(?:c[óo]digos?|codes?|otp|pin|token|senha|password|2fa|login)\b"
    r"|\b(?:verifica|autentica|confirma|seguran)", re.I)
_CODIGO = re.compile(r"(?<![\d.,R$€-])\b([A-Z]-)?(\d{3}[ -]\d{3}|\d{4,8})\b(?![.,-]\d)")
# Telefones: "+55 48 8408-8661", "(48) 98408-8661", "48 98408-8661"
_TELEFONE = re.compile(r"\+\d[\d\s().-]{7,}\d|\(?\b\d{2}\)?\s?9?\d{4}-\d{4}\b")
_LINK = re.compile(r"https?://[^\s<>\"']+")


def extrair_codigo(texto: str) -> str | None:
    if not _PALAVRAS_CODIGO.search(texto):
        return None
    texto = _TELEFONE.sub(" ", texto)
    for m in _CODIGO.finditer(texto):
        bruto = m.group(2)
        if re.fullmatch(r"(19|20)\d{2}", bruto):  # parece ano
            continue
        return re.sub(r"[ -]", "", bruto)
    return None


def extrair_link(corpo_bruto: str) -> str | None:
    m = re.search(r'href="(https?://[^"]+)"', corpo_bruto or "") or _LINK.search(texto_puro(corpo_bruto))
    return m.group(1) if m and m.groups() else (m.group(0) if m else None)


# ---------------------------------------------------------------- imagens

def _pixbuf_de_image_data(variante: GLib.Variant) -> GdkPixbuf.Pixbuf | None:
    try:
        largura, altura, stride, alfa, bps, _canais, _ = variante.unpack()
        dados = variante.get_child_value(6).get_data_as_bytes()
        return GdkPixbuf.Pixbuf.new_from_bytes(
            dados, GdkPixbuf.Colorspace.RGB, alfa, bps, largura, altura, stride)
    except Exception as e:
        print(f"[gota] image-data inválido: {e}")
        return None


def _pixbuf_de_arquivo(caminho: str) -> GdkPixbuf.Pixbuf | None:
    if caminho.startswith("file://"):
        caminho = Gio.File.new_for_uri(caminho).get_path() or ""
    try:
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(caminho, 128, 128, True)
    except GLib.Error:
        return None


def _pixbuf_de_gicon(gicon: Gio.Icon, tamanho=32) -> GdkPixbuf.Pixbuf | None:
    try:
        if isinstance(gicon, Gio.FileIcon):
            caminho = gicon.get_file().get_path()
        else:
            tema = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            pint = tema.lookup_by_gicon(gicon, tamanho, 1, Gtk.TextDirection.NONE, 0)
            arquivo = pint.get_file()
            caminho = arquivo.get_path() if arquivo else None
        if not caminho:
            return None
        return GdkPixbuf.Pixbuf.new_from_file_at_size(caminho, tamanho, tamanho)
    except GLib.Error:
        return None


def cor_dominante(pixbuf: GdkPixbuf.Pixbuf | None):
    """Média de matiz ponderada por saturação — a 'alma' colorida da imagem."""
    if pixbuf is None:
        return None
    pb = pixbuf.scale_simple(24, 24, GdkPixbuf.InterpType.BILINEAR)
    if pb is None:
        return None
    px = pb.get_pixels()
    n, stride, alfa = pb.get_n_channels(), pb.get_rowstride(), pb.get_has_alpha()
    sx = sy = peso_total = 0.0
    for y in range(pb.get_height()):
        for x in range(pb.get_width()):
            i = y * stride + x * n
            r, g, b = px[i] / 255, px[i + 1] / 255, px[i + 2] / 255
            a = px[i + 3] / 255 if alfa else 1.0
            h, s, v = colorsys.rgb_to_hsv(r, g, b)
            peso = s * v * a
            sx += math.cos(h * 2 * math.pi) * peso
            sy += math.sin(h * 2 * math.pi) * peso
            peso_total += peso
    if peso_total < 18:
        return None
    matiz = (math.atan2(sy, sx) / (2 * math.pi)) % 1.0
    return colorsys.hsv_to_rgb(matiz, 0.62, 1.0)


def hex_para_rgb(cor: str):
    cor = cor.lstrip("#")
    return tuple(int(cor[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _textura(pixbuf: GdkPixbuf.Pixbuf) -> Gdk.Texture:
    # Recorte quadrado central: avatares e capas ficam sempre proporcionais.
    w, h = pixbuf.get_width(), pixbuf.get_height()
    lado = min(w, h)
    pixbuf = pixbuf.new_subpixbuf((w - lado) // 2, (h - lado) // 2, lado, lado)
    pixbuf = pixbuf.scale_simple(96, 96, GdkPixbuf.InterpType.BILINEAR) or pixbuf
    formato = Gdk.MemoryFormat.R8G8B8A8 if pixbuf.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
    return Gdk.MemoryTexture.new(pixbuf.get_width(), pixbuf.get_height(), formato,
                                 pixbuf.read_pixel_bytes(), pixbuf.get_rowstride())


# ---------------------------------------------------------------- montagem

def preparar(n: Notificacao, app_icon: str, hints: dict, hints_brutos: GLib.Variant | None):
    """Descobre quem mandou, qual imagem mostrar, a cor e os atalhos úteis."""
    host, n.corpo = separar_origem(n.corpo)
    # No KDE o Chromium manda o site aqui em vez de no corpo
    origem = hints.get("x-kde-origin-name") or ""
    if not host and origem:
        host = re.sub(r"^\w+://", "", origem).split("/")[0].split(":")[0].lower() or None
    if hints.get("x-kde-display-appname"):
        n.app = hints["x-kde-display-appname"]
    n.identidade = identificar(n.app, hints.get("desktop-entry", ""), app_icon, host)
    n.app = n.identidade.nome
    n.transitoria = bool(hints.get("transient", False))

    # Imagem: image-data > image-path > app_icon como arquivo (Electron manda o avatar assim)
    pixbuf = None
    if hints_brutos is not None:
        for chave in ("image-data", "image_data", "icon_data"):
            v = hints_brutos.lookup_value(chave, None)
            if v is not None and (pixbuf := _pixbuf_de_image_data(v)):
                break
    if pixbuf is None:
        caminho = hints.get("image-path") or hints.get("image_path") or ""
        if caminho.startswith(("/", "file://")):
            pixbuf = _pixbuf_de_arquivo(caminho)
    if pixbuf is None and app_icon.startswith(("/", "file://")):
        img = _pixbuf_de_arquivo(app_icon)
        if n.identidade.visual.letra:   # app desconhecido: o arquivo é o ícone dele
            n.identidade.visual = Visual(Gio.FileIcon.new(
                Gio.File.new_for_path(app_icon.removeprefix("file://"))))
        else:
            pixbuf = img
    if pixbuf is not None:
        n.textura = _textura(pixbuf)

    if n.urgencia == CRITICA:
        n.acento = ACENTO_PADRAO[CRITICA]
    elif n.identidade.cor:
        n.acento = hex_para_rgb(n.identidade.cor)
    else:
        v = n.identidade.visual
        fonte = (_pixbuf_de_gicon(v.gicon) if v.gicon and not v.glifo else None) or pixbuf
        n.acento = cor_dominante(fonte) or ACENTO_PADRAO.get(n.urgencia, ACENTO_PADRAO[NORMAL])

    texto = f"{n.resumo}\n{texto_puro(n.corpo)}"
    n.codigo = extrair_codigo(texto)
    n.link = extrair_link(n.corpo)
    return n
