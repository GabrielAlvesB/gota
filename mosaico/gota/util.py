"""Pequenas utilidades do sistema: área de transferência e abrir links."""

import shutil
import subprocess

from gi.repository import Gdk, Gio, GLib


def copiar(texto: str):
    """Copia para a área de transferência.

    A ilha nunca recebe o foco do teclado, e no Wayland isso pode impedir o GTK
    de ser dono da seleção. Por isso o wl-copy vem primeiro.
    """
    if shutil.which("wl-copy"):
        try:
            subprocess.Popen(["wl-copy", "--", texto], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return
        except OSError:
            pass
    Gdk.Display.get_default().get_clipboard().set(texto)


def abrir(uri: str):
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
    except GLib.Error as e:
        print(f"[gota] não consegui abrir {uri}: {e.message}")
