# Mosaico

**Um pouco de tudo para deixar o Linux mais prático e bonito.**
Cada ferramenta é uma peça do mosaico. Sozinhas resolvem uma coisa, juntas formam o sistema.

## Peça 1 — Gota 💧

Notificações numa ilha flutuante centralizada no topo da tela. Ela nasce como uma
pequena gota, se expande com efeito de mola e some de volta para o topo.

- **Centralizada no topo**, por cima de todas as janelas (via gtk4-layer-shell)
- **Ícone de verdade de cada app**: reconhece Discord, WhatsApp, Telegram, Instagram,
  YouTube, Gmail, Outlook, Teams, Slack, Spotify, Steam, Twitch, GitHub e outros, inclusive
  quando vêm **do navegador** (WhatsApp Web no Edge/Firefox aparece como WhatsApp, "via Edge")
- **Foto + selo**: quando o app manda a foto do contato, o ícone do app vira um selo no canto
- **Brilho com a cor da marca** (verde no WhatsApp, roxo no Discord…)
- **Timer em mosaico**: ladrilhos coloridos que se apagam conforme o tempo passa
- **Fila inteligente**: o selo `+N` mostra quantas notificações estão esperando, e as críticas furam a fila com um brilho vermelho pulsante
- **Progresso ao vivo**: apps que mandam `value` (downloads, updates) atualizam a barra no lugar

### Recursos úteis

- **Copiar código**: chegou um código de verificação/2FA? Aparece o botão `Copiar 482913`
  (e a notificação fica mais tempo na tela)
- **Abrir link**: links no texto viram um botão
- **Silenciar app por 1 hora** (ícone de sino riscado ao passar o mouse), com "Desfazer"
- **Não perturbe**: só alertas críticos aparecem; o resto vai direto para a central
- **Tema escuro, claro ou do sistema**: botão na Central (alterna Sistema → Escuro → Claro)
  ou `mosaico tema claro`. "Sistema" acompanha o tema do KDE automaticamente
- **Central (Meta+N)**: histórico agrupado por app, com os botões de copiar código e abrir link.
  Clique fora ou `Esc` para fechar

### Gestos

| Ação | O que faz |
|---|---|
| Passar o mouse | pausa o tempo e mostra os botões silenciar e ✕ |
| Clique esquerdo | abre o app (ação padrão) e dispensa |
| Arrastar para cima | dispensa |
| Clique do meio | dispensa |
| Clique direito | limpa tudo, inclusive a fila |
| Rolar | navega entre as notificações da fila |
| Clicar no `+N` | abre a central |

## Instalação

```bash
./instalar.sh --agora   # instala (pede a senha para o gtk4-layer-shell) e já troca o Plasma pela Gota
mosaico demo            # dispara notificações de teste
```

Sem `--agora`, a troca vale a partir do próximo login. O atalho **Meta+N** também só passa a
valer depois do próximo login. Se não funcionar, crie em *Configurações → Atalhos → Adicionar
aplicativo → "Central de notificações"*.

| Comando | O que faz |
|---|---|
| `mosaico central` | abre/fecha a central |
| `mosaico silencio` | liga/desliga o não perturbe |
| `mosaico tema [escuro\|claro\|sistema]` | escolhe o tema (sem valor, alterna) |
| `mosaico demo` | notificações de teste |

Para ver só o visual, sem trocar nada no sistema: `./bin/mosaico gota --previa`

Para desinstalar e devolver as notificações ao Plasma: `./instalar.sh --remover`

### Trocar o servidor do Plasma pela Gota

Só um programa por vez pode receber as notificações (`org.freedesktop.Notifications`
no D-Bus), e no KDE quem faz isso é o `plasmashell`. O serviço `mosaico-gota` sobe
**antes** do plasmashell no login. Quando o Plasma encontra o nome já ocupado, ele
simplesmente não mostra os popups dele. Se a Gota falhar, o Plasma assume sozinho.

## Configuração

`~/.config/mosaico/gota.toml` (todos os campos são opcionais):

```toml
[gota]
margem_topo = 8        # px do topo da tela
largura = 500          # largura da ilha expandida
tempo_padrao = 5000    # ms na tela (textos longos ganham um pouco mais)
tempo_maximo = 10000
max_linhas = 2         # linhas do corpo antes do "…"
max_caracteres = 120   # acima disso resume; "Ver mais" mostra o resto
pausar_no_mouse = true  # mouse em cima congela o tempo
fechar_ao_sair = true   # passou o mouse e saiu: fecha na hora
```

## Estrutura

```
mosaico/
├── bin/mosaico              lançador
├── instalar.sh
├── systemd/mosaico-gota.service
└── mosaico/
    ├── __main__.py          CLI (mosaico gota | demo)
    └── gota/
        ├── servidor.py      D-Bus org.freedesktop.Notifications (spec 1.2)
        ├── ilha.py          janela layer-shell, animação de mola, cartão, fila, silenciar
        ├── central.py       histórico agrupado por app
        ├── marcas.py        reconhece o app/site e escolhe ícone e cor da marca
        ├── notificacao.py   modelo, imagens, detecção de código e link
        ├── historico.py     ~/.local/state/mosaico/historico.json
        ├── visual.py        avatar, selo, ícones
        ├── tema.py          escuro / claro / sistema
        ├── util.py          área de transferência, abrir links
        ├── estilo.css       visual
        ├── config.py
        └── demo.py
```

Stack: Python 3 · GTK 4 · libadwaita (animações de mola) · gtk4-layer-shell (Wayland)

## Próximas peças (ideias)

- **Ilha viva**: a gota mostrando música tocando, volume e brilho, gravação de tela
- **Atalhos**: lançador rápido de apps e comandos
