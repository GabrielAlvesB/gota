"""Histórico de notificações (para a central) + estado persistente (não perturbe)."""

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from gi.repository import GLib

LIMITE = 200


def _pasta() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "mosaico"


@dataclass
class Registro:
    id: int
    app: str
    chave_app: str
    marca: str | None
    cor: str | None        # hex da marca ou do acento
    icone: str             # gicon serializado ("" = letra)
    glifo: bool
    resumo: str
    corpo: str             # texto puro
    quando: float
    codigo: str | None = None
    link: str | None = None


class Historico:
    def __init__(self, persistir=True):
        self.persistir = persistir
        self.arquivo = _pasta() / "historico.json"
        self.registros: list[Registro] = []
        self.nao_perturbe = False
        self.tema = "sistema"
        self.ouvintes = []
        self._salvar_id = 0
        if persistir:
            self._carregar()

    def _carregar(self):
        try:
            dados = json.loads(self.arquivo.read_text())
            self.nao_perturbe = bool(dados.get("nao_perturbe", False))
            self.tema = str(dados.get("tema", "sistema"))
            campos = set(Registro.__dataclass_fields__)
            self.registros = [Registro(**{k: v for k, v in r.items() if k in campos})
                              for r in dados.get("registros", [])]
        except (OSError, ValueError, TypeError):
            pass

    def _mudou(self):
        for f in self.ouvintes:
            f()
        if self.persistir and not self._salvar_id:   # agrupa várias mudanças num único salvamento
            self._salvar_id = GLib.timeout_add(600, self._salvar)

    def _salvar(self):
        self._salvar_id = 0
        try:
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.arquivo.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "nao_perturbe": self.nao_perturbe,
                "tema": self.tema,
                "registros": [asdict(r) for r in self.registros],
            }, ensure_ascii=False))
            tmp.replace(self.arquivo)
        except OSError as e:
            print(f"[gota] não consegui salvar o histórico: {e}")
        return False

    # ------------------------------------------------------------------
    def adicionar(self, n):
        from .notificacao import texto_puro
        from .visual import _hex
        if n.transitoria or n.interna:
            return
        ident = n.identidade
        v = ident.visual if ident else None
        reg = Registro(
            id=n.id, app=n.app, chave_app=n.chave_app,
            marca=ident.marca if ident else None,
            cor=(ident.cor if ident and ident.cor else "#" + _hex(n.acento)),
            icone=v.gicon.to_string() if v and v.gicon else "",
            glifo=bool(v and v.glifo),
            resumo=n.resumo, corpo=texto_puro(n.corpo), quando=time.time(),
            codigo=n.codigo, link=n.link,
        )
        # Mesma notificação atualizada (replaces_id): substitui em vez de duplicar.
        self.registros = [r for r in self.registros if not (r.id == n.id and r.chave_app == n.chave_app)]
        self.registros.insert(0, reg)
        del self.registros[LIMITE:]
        self._mudou()

    def remover(self, reg: Registro):
        self.registros = [r for r in self.registros if r is not reg]
        self._mudou()

    def limpar_app(self, chave_app: str):
        self.registros = [r for r in self.registros if r.chave_app != chave_app]
        self._mudou()

    def limpar(self):
        self.registros.clear()
        self._mudou()

    def definir_nao_perturbe(self, ativo: bool):
        self.nao_perturbe = ativo
        self._mudou()

    def definir_tema(self, tema: str):
        self.tema = tema
        self._mudou()

    def agrupado(self):
        """[(chave_app, [registros…]), …] — grupos ordenados pelo mais recente."""
        grupos: dict[str, list[Registro]] = {}
        for r in self.registros:
            grupos.setdefault(r.chave_app, []).append(r)
        return list(grupos.items())
