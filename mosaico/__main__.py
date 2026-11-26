"""Linha de comando do Mosaico.

    mosaico gota               inicia o servidor de notificações
    mosaico gota --substituir  tenta tomar o lugar do servidor atual
    mosaico gota --previa      mostra notificações de exemplo (sem D-Bus)
    mosaico central            abre/fecha a central de notificações
    mosaico silencio           liga/desliga o "não perturbe"
    mosaico tema [valor]       escuro, claro ou sistema (sem valor, alterna)
    mosaico demo               envia notificações de teste ao servidor ativo
"""

import argparse
import os
import sys

# MOSAICO_LAYER_SHELL permite apontar para uma cópia local da biblioteca.
LAYER_SHELL_LIB = os.environ.get("MOSAICO_LAYER_SHELL", "/usr/lib/libgtk4-layer-shell.so")


def _garantir_preload():
    """O gtk4-layer-shell precisa ser carregado antes da libwayland.

    No Python isso só funciona com LD_PRELOAD, então reiniciamos o processo
    com a variável definida (uma única vez).
    """
    if not os.path.exists(LAYER_SHELL_LIB):
        return
    atual = os.environ.get("LD_PRELOAD", "")
    if LAYER_SHELL_LIB in atual.split(":"):
        return
    env = dict(os.environ)
    env["LD_PRELOAD"] = f"{LAYER_SHELL_LIB}:{atual}" if atual else LAYER_SHELL_LIB
    os.execve(sys.executable, [sys.executable, "-m", "mosaico", *sys.argv[1:]], env)


def main():
    parser = argparse.ArgumentParser(prog="mosaico", description="Mosaico — um pouco de tudo para o seu Linux.")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_gota = sub.add_parser("gota", help="ilha de notificações no topo da tela")
    p_gota.add_argument("--substituir", action="store_true",
                        help="pede para substituir o servidor de notificações atual")
    p_gota.add_argument("--previa", action="store_true",
                        help="roda sem D-Bus, só com notificações de exemplo")

    sub.add_parser("central", help="abre/fecha a central de notificações")
    sub.add_parser("silencio", help='liga/desliga o "não perturbe"')
    p_tema = sub.add_parser("tema", help="escolhe o tema: escuro, claro ou sistema (sem valor, alterna)")
    p_tema.add_argument("valor", nargs="?", default="", choices=["", "escuro", "claro", "sistema"])
    sub.add_parser("demo", help="envia notificações de teste ao servidor ativo")

    args = parser.parse_args()

    if args.comando == "demo":
        from mosaico.gota.demo import enviar_demo
        enviar_demo()
        return
    if args.comando == "tema":
        from mosaico.gota.app import acionar_remoto
        sys.exit(0 if acionar_remoto("tema", args.valor) else 1)
    if args.comando in ("central", "silencio"):
        from mosaico.gota.app import acionar_remoto
        sys.exit(0 if acionar_remoto("central" if args.comando == "central" else "nao-perturbe") else 1)

    _garantir_preload()
    from mosaico.gota.app import rodar
    sys.exit(rodar(previa=args.previa, substituir=args.substituir))


if __name__ == "__main__":
    main()
