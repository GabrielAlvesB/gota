"""Quem mandou a notificação? Identifica o app (ou o site, no navegador)
e escolhe o melhor ícone e a cor da marca."""

import os
import re
from dataclasses import dataclass
from functools import lru_cache

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402


@dataclass(frozen=True)
class Marca:
    id: str
    nome: str
    cor: str                 # hex da marca
    sites: tuple = ()        # domínios (notificações vindas do navegador)
    nomes: tuple = ()        # trechos do nome do app / desktop-entry
    icones: tuple = ()       # nomes de ícone para procurar nos temas


MARCAS = (
    Marca("whatsapp", "WhatsApp", "#25D366", ("whatsapp.com", "whatsapp.net"),
          ("whatsapp", "zapzap", "whatsie", "wasistlos"),
          ("whatsapp", "whatsapp-desktop", "com.github.eneshecan.WhatsAppForLinux", "com.rtosta.zapzap")),
    Marca("discord", "Discord", "#5865F2", ("discord.com", "discordapp.com"),
          ("discord", "vesktop", "webcord", "legcord", "armcord"),
          ("discord", "com.discordapp.Discord", "vesktop", "dev.vencord.Vesktop")),
    Marca("telegram", "Telegram", "#2AABEE", ("telegram.org", "t.me"),
          ("telegram", "ayugram", "kotatogram"),
          ("org.telegram.desktop", "telegram", "telegram-desktop")),
    Marca("instagram", "Instagram", "#E1306C", ("instagram.com",), ("instagram",), ("instagram",)),
    Marca("youtube", "YouTube", "#FF0033", ("youtube.com", "youtu.be"), ("youtube",), ("youtube",)),
    Marca("gmail", "Gmail", "#EA4335", ("mail.google.com",), ("gmail",), ("gmail", "google-gmail")),
    Marca("outlook", "Outlook", "#0F78D4", ("outlook.live.com", "outlook.office.com", "outlook.office365.com"),
          ("outlook",), ("outlook", "ms-outlook")),
    Marca("teams", "Teams", "#6264A7", ("teams.microsoft.com", "teams.live.com"),
          ("teams",), ("teams-for-linux", "teams", "com.github.IsmaelMartinez.teams_for_linux")),
    Marca("slack", "Slack", "#E01E5A", ("slack.com",), ("slack",), ("slack", "com.slack.Slack")),
    Marca("spotify", "Spotify", "#1DB954", ("spotify.com",), ("spotify",), ("spotify", "com.spotify.Client")),
    Marca("steam", "Steam", "#66C0F4", ("steampowered.com", "steamcommunity.com"), ("steam",), ("steam",)),
    Marca("twitch", "Twitch", "#9146FF", ("twitch.tv",), ("twitch",), ("twitch",)),
    Marca("github", "GitHub", "#C9D1D9", ("github.com",), ("github",), ("github-desktop", "github")),
    Marca("linkedin", "LinkedIn", "#0A66C2", ("linkedin.com",), ("linkedin",), ("linkedin",)),
    Marca("reddit", "Reddit", "#FF4500", ("reddit.com",), ("reddit",), ("reddit",)),
    Marca("x", "X", "#E7E9EA", ("x.com", "twitter.com"), ("twitter",), ("twitter",)),
)

NAVEGADORES = ("firefox", "chrome", "chromium", "edge", "brave", "vivaldi", "opera", "zen", "librewolf", "floorp")


def _nome_curto(nome: str) -> str:
    """'Microsoft Edge' → 'Edge', 'Google Chrome' → 'Chrome'."""
    for prefixo in ("Microsoft ", "Google ", "Mozilla "):
        nome = (nome or "").removeprefix(prefixo)
    return nome


@dataclass
class Visual:
    """Como desenhar o ícone: colorido, glifo branco sobre a cor da marca, ou letra."""
    gicon: Gio.Icon | None = None
    glifo: bool = False       # True = ícone monocromático (pintar sobre a cor da marca)
    letra: str = ""


@dataclass
class Identidade:
    nome: str
    cor: str | None           # hex; None = descobrir pela imagem/ícone
    visual: Visual
    marca: str | None = None  # id da marca conhecida
    via: str | None = None    # navegador, quando veio de um site
    chave: str = ""           # usada para silenciar/agrupar


# ------------------------------------------------------------------ origem

_HOST = r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?"
_ORIGEM = re.compile(
    rf'^\s*(?:<a\s+href="[^"]*">\s*({_HOST})\s*</a>|({_HOST}))\s*(?:\n+|$)', re.I)


def separar_origem(corpo: str):
    """Navegadores colocam o site na 1ª linha do corpo. Retorna (host, corpo_sem_origem)."""
    m = _ORIGEM.match(corpo or "")
    if not m:
        return None, corpo
    host = (m.group(1) or m.group(2)).lower()
    return host, corpo[m.end():]


# ------------------------------------------------------------------ ícones

@lru_cache(maxsize=1)
def _temas_extras():
    """Outros temas de ícones instalados (para achar marcas que o tema atual não tem)."""
    pastas = [os.path.expanduser("~/.local/share/icons"), os.path.expanduser("~/.icons"),
              "/usr/share/icons", "/var/lib/flatpak/exports/share/icons"]
    atual = _tema_atual().get_theme_name()
    nomes = []
    for p in pastas:
        try:
            for nome in sorted(os.listdir(p)):
                if nome != atual and _tem_icones(os.path.join(p, nome, "index.theme")):
                    nomes.append(nome)
        except OSError:
            pass
    return [Gtk.IconTheme(theme_name=n) for n in dict.fromkeys(nomes)]


def _tem_icones(index_theme: str) -> bool:
    """Temas só de cursor não têm 'Directories=' — ignorar."""
    try:
        with open(index_theme, encoding="utf-8", errors="ignore") as f:
            return any(l.startswith("Directories=") and l.strip() != "Directories=" for l in f)
    except OSError:
        return False


def _tema_atual():
    return Gtk.IconTheme.get_for_display(Gdk.Display.get_default())


def _arquivo_do_icone(tema, nome):
    try:
        pint = tema.lookup_icon(nome, None, 48, 1, Gtk.TextDirection.NONE, 0)
        f = pint.get_file()
        return f.get_path() if f else None
    except Exception:
        return None


def _visual_por_nomes(nomes) -> Visual | None:
    tema = _tema_atual()
    for nome in nomes:
        if nome and tema.has_icon(nome):
            return Visual(Gio.ThemedIcon.new(nome))
    # O tema atual não tem: procura nos outros temas instalados.
    for nome in nomes:
        for extra in _temas_extras():
            for variante, glifo in ((f"{nome}-symbolic", True), (nome, False)):
                if extra.has_icon(variante):
                    caminho = _arquivo_do_icone(extra, variante)
                    if caminho:
                        # ícones de temas "mono" (brancos) também viram glifo
                        mono = glifo or "white" in extra.get_theme_name().lower()
                        if mono and not caminho.endswith("-symbolic.svg"):
                            continue
                        return Visual(Gio.FileIcon.new(Gio.File.new_for_path(caminho)), glifo=mono)
    return None


# ------------------------------------------------------------------ apps instalados

@lru_cache(maxsize=1)
def _apps():
    return [a for a in Gio.AppInfo.get_all() if isinstance(a, Gio.DesktopAppInfo)]


def _app_por_nome(nome: str) -> Gio.DesktopAppInfo | None:
    alvo = (nome or "").strip().lower()
    if not alvo:
        return None
    for a in _apps():
        candidatos = {(a.get_id() or "").lower().removesuffix(".desktop"),
                      (a.get_name() or "").lower(),
                      (a.get_startup_wm_class() or "").lower(),
                      os.path.basename((a.get_executable() or "")).lower()}
        if alvo in candidatos:
            return a
    return None


def _app_por_entrada(entrada: str) -> Gio.DesktopAppInfo | None:
    if not entrada:
        return None
    try:
        return Gio.DesktopAppInfo.new(entrada.removesuffix(".desktop") + ".desktop")
    except TypeError:
        return None


def _marca_por_texto(*textos) -> Marca | None:
    for t in textos:
        t = (t or "").lower()
        if not t:
            continue
        for m in MARCAS:
            if any(k in t for k in m.nomes):
                return m
    return None


def _marca_por_site(host: str) -> Marca | None:
    for m in MARCAS:
        if any(host == s or host.endswith("." + s) for s in m.sites):
            return m
    return None


# ------------------------------------------------------------------ principal

def identificar(app_name: str, entrada: str, app_icon: str, host: str | None) -> Identidade:
    info = _app_por_entrada(entrada) or _app_por_nome(app_name)
    navegador = any(b in (app_name or entrada or "").lower() for b in NAVEGADORES)

    marca = _marca_por_site(host) if host else None
    via = _nome_curto(info.get_name() if info else app_name) if marca else None
    if marca is None and not navegador:
        marca = _marca_por_texto(entrada, app_name, info.get_id() if info else "")

    if marca:
        nomes = list(marca.icones)
        icone_app = info.get_icon() if info and not via else None
        visual = None
        if isinstance(icone_app, Gio.FileIcon):
            visual = Visual(icone_app)
        elif isinstance(icone_app, Gio.ThemedIcon):
            # app de verdade instalado (ex.: discord.desktop): o ícone dele vem primeiro
            nomes = list(icone_app.get_names()) + nomes
        visual = visual or _visual_por_nomes(nomes) or Visual(letra=marca.nome[:1])
        return Identidade(marca.nome, marca.cor, visual, marca.id, via, chave=marca.id)

    nome = (info.get_name() if info else "") or app_name or (host or "") or "Notificação"
    visual = None
    if app_icon and not app_icon.startswith(("/", "file://")):
        visual = _visual_por_nomes([app_icon])
    if visual is None and info and info.get_icon():
        visual = Visual(info.get_icon())
    if visual is None:
        visual = _visual_por_nomes([(app_name or "").lower()]) or Visual(letra=nome[:1].upper())
    chave = (info.get_id() if info else "") or (app_name or nome).lower()
    if host:
        chave = host
    return Identidade(nome, None, visual, None, None, chave=chave)
