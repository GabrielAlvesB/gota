"""Configuração da Gota: ~/.config/mosaico/gota.toml"""

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass
class Config:
    margem_topo: int = 8          # distância do topo da tela (px)
    largura: int = 500            # largura da ilha expandida (px)
    tempo_padrao: int = 5000      # tempo na tela quando o app não define (ms)
    tempo_maximo: int = 10000     # teto para textos longos (ms)
    max_linhas: int = 2           # linhas do corpo antes de cortar com "…"
    max_caracteres: int = 120     # acima disso o corpo é resumido; "Ver mais" mostra o resto
    pausar_no_mouse: bool = True  # passar o mouse congela o tempo
    fechar_ao_sair: bool = True   # passou o mouse e saiu: a notificação fecha (já foi vista)


def caminho_config() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "mosaico" / "gota.toml"


def carregar() -> Config:
    cfg = Config()
    arquivo = caminho_config()
    if not arquivo.exists():
        return cfg
    try:
        dados = tomllib.loads(arquivo.read_text()).get("gota", {})
    except (tomllib.TOMLDecodeError, OSError) as e:
        print(f"[gota] config ignorada ({arquivo}): {e}")
        return cfg
    for campo in fields(Config):
        if campo.name in dados:
            setattr(cfg, campo.name, type(getattr(cfg, campo.name))(dados[campo.name]))
    return cfg
