"""Servidor org.freedesktop.Notifications (especificação 1.2) sobre Gio."""

from gi.repository import Gio, GLib

from .. import __version__

# ATENÇÃO: este módulo é importado ANTES do GTK (para reservar o nome no login).
# Nada aqui pode importar Gtk/Adw/notificacao no topo: o PyGObject inicializa o
# GTK ao importar, e isso trava esperando os portais enquanto a sessão sobe.
NORMAL = 1

NOME = "org.freedesktop.Notifications"
CAMINHO = "/org/freedesktop/Notifications"

INTERFACE = """
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="GetCapabilities">
      <arg direction="out" type="as"/>
    </method>
    <method name="Notify">
      <arg direction="in" name="app_name" type="s"/>
      <arg direction="in" name="replaces_id" type="u"/>
      <arg direction="in" name="app_icon" type="s"/>
      <arg direction="in" name="summary" type="s"/>
      <arg direction="in" name="body" type="s"/>
      <arg direction="in" name="actions" type="as"/>
      <arg direction="in" name="hints" type="a{sv}"/>
      <arg direction="in" name="expire_timeout" type="i"/>
      <arg direction="out" type="u"/>
    </method>
    <method name="CloseNotification">
      <arg direction="in" name="id" type="u"/>
    </method>
    <method name="GetServerInformation">
      <arg direction="out" name="name" type="s"/>
      <arg direction="out" name="vendor" type="s"/>
      <arg direction="out" name="version" type="s"/>
      <arg direction="out" name="spec_version" type="s"/>
    </method>
    <signal name="NotificationClosed">
      <arg name="id" type="u"/>
      <arg name="reason" type="u"/>
    </signal>
    <signal name="ActionInvoked">
      <arg name="id" type="u"/>
      <arg name="action_key" type="s"/>
    </signal>
  </interface>
</node>
"""

# Mesmo conjunto que o Plasma anuncia (menos inline-reply, que a Gota ainda não faz),
# para nenhum app tratar a Gota diferente do servidor do KDE.
CAPACIDADES = ["body", "body-hyperlinks", "body-markup", "body-images", "icon-static", "actions",
               "persistence", "sound", "x-kde-urls", "x-kde-origin-name", "x-kde-display-appname"]


class Servidor:
    """Reserva org.freedesktop.Notifications de forma SÍNCRONA, antes de qualquer GTK.

    O serviço systemd (Type=dbus) só é considerado pronto quando o nome existe, e o
    plasmashell espera por ele. Por isso o nome é pego em milissegundos, sem tocar em
    display/portais; notificações que chegarem antes da ilha existir ficam na fila.
    """

    def __init__(self, substituir=False):
        self.gota = None
        self.ao_perder_nome = None
        self.proximo_id = 1
        self.pendentes = []   # (id, params) recebidos antes da ilha existir
        self.info = Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0]
        self.conexao = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.conexao.register_object(CAMINHO, self.info, self._chamada, None, None)

        # Sem ALLOW_REPLACEMENT: o plasmashell pede para substituir quem tiver o nome
        # quando inicia; se permitíssemos, ele tomaria o lugar da Gota.
        flags = 4  # DBUS_NAME_FLAG_DO_NOT_QUEUE
        if substituir:
            flags |= 2  # DBUS_NAME_FLAG_REPLACE_EXISTING
        r = self.conexao.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                   "RequestName", GLib.Variant("(su)", (NOME, flags)),
                                   GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 3000, None)
        self.dono = r.unpack()[0] in (1, 4)   # 1 = virou dono, 4 = já era dono
        if not self.dono:
            print(f"[gota] outro servidor já cuida das notificações ({_quem_tem_o_nome(self.conexao)}).\n"
                  "       No KDE, veja 'Trocar o servidor do Plasma pela Gota' no README.")
            return
        self.conexao.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameLost",
                                      "/org/freedesktop/DBus", NOME, Gio.DBusSignalFlags.NONE,
                                      self._nome_perdido)
        print("[gota] nome reservado — recebendo notificações em org.freedesktop.Notifications")

    def conectar(self, gota, ao_perder_nome=None):
        """Liga a ilha (criada depois do GTK) e entrega o que chegou enquanto isso."""
        self.gota = gota
        self.ao_perder_nome = ao_perder_nome
        gota.ao_fechar = self._emitir_fechada
        gota.ao_acionar = self._emitir_acao
        pendentes, self.pendentes = self.pendentes, []
        for id_, params in pendentes:
            self._mostrar(id_, params)
        print("[gota] pronta")

    def _nome_perdido(self, *_):
        print("[gota] perdeu org.freedesktop.Notifications para outro servidor.")
        if self.ao_perder_nome:
            self.ao_perder_nome()

    # ---------------------------------------------------------- métodos
    def _chamada(self, _conexao, _remetente, _caminho, _iface, metodo, params, invocacao):
        try:
            if metodo == "Notify":
                id_ = self._notify(params)
                invocacao.return_value(GLib.Variant("(u)", (id_,)))
            elif metodo == "CloseNotification":
                (id_,) = params.unpack()
                if self.gota is None:
                    self.pendentes = [(i, p) for i, p in self.pendentes if i != id_]
                else:
                    self.gota.fechar(id_, 3)
                invocacao.return_value(None)
            elif metodo == "GetCapabilities":
                invocacao.return_value(GLib.Variant("(as)", (CAPACIDADES,)))
            elif metodo == "GetServerInformation":
                invocacao.return_value(GLib.Variant(
                    "(ssss)", ("Mosaico Gota", "Mosaico", __version__, "1.2")))
            else:
                invocacao.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", metodo)
        except Exception as e:  # nunca deixar o app remetente sem resposta
            print(f"[gota] erro em {metodo}: {e!r}")
            invocacao.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(e))

    def _notify(self, params):
        substitui = params.get_child_value(1).get_uint32()
        if substitui:
            id_ = substitui
        else:
            id_ = self.proximo_id
            self.proximo_id += 1
        if self.gota is None:          # ilha ainda carregando: guarda e responde já
            self.pendentes.append((id_, params))
        else:
            self._mostrar(id_, params)
        return id_

    def _mostrar(self, id_, params):
        from .notificacao import Notificacao, preparar   # só agora: GTK já está pronto
        app, _subst, icone, resumo, corpo, acoes, hints, timeout = params.unpack()

        urgencia = hints.get("urgency", NORMAL)
        valor = hints.get("value")
        n = Notificacao(
            id=id_,
            app=app,
            resumo=resumo,
            corpo=corpo,
            acoes=list(zip(acoes[0::2], acoes[1::2])),
            urgencia=int(urgencia) if isinstance(urgencia, int) else NORMAL,
            timeout=timeout,
            valor=int(valor) if isinstance(valor, int) else None,
            residente=bool(hints.get("resident", False)),
        )
        preparar(n, icone, hints, params.get_child_value(6))
        self.gota.receber(n)

    # ---------------------------------------------------------- sinais
    def _emitir(self, sinal, formato, valores):
        if self.conexao is not None:
            self.conexao.emit_signal(None, CAMINHO, NOME, sinal, GLib.Variant(formato, valores))

    def _emitir_fechada(self, id_, motivo):
        self._emitir("NotificationClosed", "(uu)", (id_, motivo))

    def _emitir_acao(self, id_, chave):
        self._emitir("ActionInvoked", "(us)", (id_, chave))


def _quem_tem_o_nome(conexao) -> str:
    try:
        r = conexao.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "GetConnectionUnixProcessID", GLib.Variant("(s)", (NOME,)),
                              None, Gio.DBusCallFlags.NONE, 1000, None)
        pid = r.unpack()[0]
        with open(f"/proc/{pid}/comm") as f:
            return f"{f.read().strip()}, pid {pid}"
    except Exception:
        return "desconhecido"
