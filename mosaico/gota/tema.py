"""Tema da Gota: escuro, claro ou seguindo o sistema (KDE/GNOME)."""

import colorsys

import gi

gi.require_version("Adw", "1")
from gi.repository import Adw  # noqa: E402

OPCOES = ("sistema", "escuro", "claro")
NOMES = {"sistema": "Sistema", "escuro": "Escuro", "claro": "Claro"}
ICONES = {"sistema": "computer-symbolic", "escuro": "weather-clear-night-symbolic",
          "claro": "display-brightness-symbolic"}


class Tema:
    def __init__(self, historico):
        self.historico = historico
        self.janelas = []
        self.ouvintes = []
        self.gerente = Adw.StyleManager.get_default()
        self.gerente.connect("notify::dark", lambda *_: self._aplicar())
        self._aplicar()

    @property
    def escolha(self) -> str:
        return self.historico.tema if self.historico.tema in OPCOES else "sistema"

    @property
    def claro(self) -> bool:
        if self.escolha == "sistema":
            return not self.gerente.get_dark()
        return self.escolha == "claro"

    def registrar(self, janela):
        self.janelas.append(janela)
        self._aplicar_classe(janela)

    def definir(self, escolha: str):
        if escolha not in OPCOES:
            raise ValueError(f"tema inválido: {escolha} (use {', '.join(OPCOES)})")
        self.historico.definir_tema(escolha)
        self._aplicar()

    def proximo(self):
        i = OPCOES.index(self.escolha)
        self.definir(OPCOES[(i + 1) % len(OPCOES)])

    def cor_texto(self, rgb):
        """Cor de destaque legível sobre o fundo atual (escurece no tema claro)."""
        if not self.claro:
            return rgb
        h, s, v = colorsys.rgb_to_hsv(*rgb)
        return colorsys.hsv_to_rgb(h, max(s, 0.55), min(v, 0.62))

    # ------------------------------------------------------------------
    def _aplicar(self):
        esquema = {"escuro": Adw.ColorScheme.FORCE_DARK, "claro": Adw.ColorScheme.FORCE_LIGHT,
                   "sistema": Adw.ColorScheme.DEFAULT}[self.escolha]
        if self.gerente.get_color_scheme() != esquema:
            self.gerente.set_color_scheme(esquema)
        for j in self.janelas:
            self._aplicar_classe(j)
        for f in self.ouvintes:
            f()

    def _aplicar_classe(self, janela):
        if self.claro:
            janela.add_css_class("claro")
        else:
            janela.remove_css_class("claro")
