"""Janela do ROKUON: a interface roda num terminal embutido (sem a cara de terminal) e as
capas aparecem como imagens de verdade, desenhadas por cima, no lugar que a interface indica.

A interface (tui.py) conversa com a janela por um socket Unix (variável ROKUON_JANELA),
uma mensagem JSON por linha:
  interface -> janela: capa {arq, x, y, w, h} ou null (em células), fundo e texto "#rrggbb",
                       escolhe_arquivo {id, titulo}
  janela -> interface: celula [largura, altura] em pixels, arquivo {id, caminho}
"""
import json
import os
import socket
import sys
from pathlib import Path

import gi
from gi.repository import GLib

# o GNOME liga a janela ao atalho (nome e ícone) pelo nome do programa: precisa vir antes do Gtk
GLib.set_prgname("rokuon")
GLib.set_application_name("録音 ROKUON")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, Gtk, Pango, Vte  # noqa: E402

Gdk.set_program_class("rokuon")

PASTA = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rokuon" / "config.json"
FUNDOS = {"grafite": "#121212", "preto": "#000000", "carvao": "#1d1f21", "noite": "#0e1525",
          "musgo": "#111a14", "vinho": "#1c1014", "sepia": "#1e1912", "papel": "#f2efe8"}  # versão 0.3


def le_config():
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def rgba(cor):
    c = Gdk.RGBA()
    c.parse(cor)
    return c


class Conteudo(Gtk.Overlay):
    """Terminal embutido rodando a interface + a imagem da capa por cima."""

    def __init__(self, comando, ao_acabar):
        super().__init__()
        cfg = le_config()
        self.cliente, self.buf, self.capa, self.dialogo = None, b"", None, None
        self.term = Vte.Terminal()
        self.term.set_font(Pango.FontDescription(self.fonte()))
        self.term.set_scrollback_lines(0)
        self.term.set_mouse_autohide(True)
        self.term.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
        cores = cfg.get("cores") or {"fundo": FUNDOS.get(cfg.get("fundo"), "#121212")}
        self.term.set_colors(rgba(cores.get("texto", "#e0e0e0")), rgba(cores["fundo"]), None)
        self.add(self.term)
        self.imagem = Gtk.Image()
        self.imagem.set_no_show_all(True)
        self.add_overlay(self.imagem)
        self.set_overlay_pass_through(self.imagem, True)  # cliques vão para a interface
        self.lugar, self.carregada = None, None  # retângulo da capa na janela; chave da imagem
        self.connect("get-child-position", self.lugar_da_capa)

        # socket por onde a interface fala com a janela
        self.caminho = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / f"rokuon-{os.getpid()}.sock"
        self.caminho.unlink(missing_ok=True)
        self.servidor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.servidor.bind(str(self.caminho))
        os.chmod(self.caminho, 0o600)
        self.servidor.listen(1)
        GLib.io_add_watch(self.servidor.fileno(), GLib.IO_IN, self.aceita)

        env = {**os.environ, "ROKUON_JANELA": str(self.caminho), "TERM": "xterm-256color",
               "COLORTERM": "truecolor"}
        self.term.spawn_async(Vte.PtyFlags.DEFAULT, str(Path.home()), comando,
                              [f"{k}={v}" for k, v in env.items()], GLib.SpawnFlags.DEFAULT,
                              None, None, -1, None, None, None)
        self.term.connect("child-exited", lambda *_: (self.caminho.unlink(missing_ok=True), ao_acabar()))
        self.term.connect("char-size-changed", lambda *_: self.manda_celula())
        self.connect("size-allocate", lambda *_: self.posiciona())

    @staticmethod
    def fonte():
        try:
            return Gio.Settings.new("org.gnome.desktop.interface").get_string("monospace-font-name")
        except Exception:
            return "Monospace 11"

    # ---------- conversa com a interface ----------

    def aceita(self, *_):
        self.cliente, _ = self.servidor.accept()
        GLib.io_add_watch(self.cliente.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.recebe)
        self.manda_celula()
        return True

    def manda(self, **d):
        if self.cliente:
            try:
                self.cliente.sendall((json.dumps(d) + "\n").encode())
            except OSError:
                pass

    def manda_celula(self):
        self.manda(celula=[self.term.get_char_width(), self.term.get_char_height()])
        self.posiciona()

    def recebe(self, _fd, cond):
        bloco = self.cliente.recv(65536) if cond & GLib.IO_IN else b""
        if not bloco:
            self.cliente = None
            return False
        self.buf += bloco
        *linhas, self.buf = self.buf.split(b"\n")
        for linha in linhas:
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            if "capa" in d:
                self.capa = d["capa"]
                self.posiciona()
            if "fundo" in d:
                self.term.set_colors(rgba(d.get("texto", "#e0e0e0")), rgba(d["fundo"]), None)
            if "escolhe_arquivo" in d:
                self.escolhe_arquivo(d["escolhe_arquivo"])
        return True

    # ---------- capa ----------

    def posiciona(self):
        """Põe a imagem sobre as células que a interface reservou, sem distorcer. A imagem só é
        recarregada quando a capa ou o tamanho mudam; o lugar vai para o GtkOverlay pelo sinal
        get-child-position (com margens, ele deixava a capa cortada no lugar antigo)."""
        c = self.capa
        if not c:
            self.lugar = None
            self.imagem.hide()
            return
        cw, ch = self.term.get_char_width(), self.term.get_char_height()
        pad = self.term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
        caixa_l, caixa_a = c["w"] * cw, c["h"] * ch
        escala = self.get_scale_factor()
        chave = (c["arq"], c.get("v"), caixa_l, caixa_a, escala)
        if chave != self.carregada:
            try:
                img = GdkPixbuf.Pixbuf.new_from_file_at_scale(c["arq"], caixa_l * escala, caixa_a * escala, True)
            except GLib.Error:
                self.lugar, self.carregada = None, None
                self.imagem.hide()
                return
            l, a = img.get_width() / escala, img.get_height() / escala
            try:  # nítida em tela HiDPI (precisa do python3-gi-cairo)
                self.imagem.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(img, escala, None))
            except (TypeError, ImportError):
                if escala != 1:
                    img = img.scale_simple(int(l), int(a), GdkPixbuf.InterpType.HYPER)
                self.imagem.set_from_pixbuf(img)
            self.carregada, self.tam_img = chave, (int(l), int(a))
        l, a = self.tam_img
        lugar = (int(pad.left + c["x"] * cw + (caixa_l - l) / 2), int(pad.top + c["y"] * ch + (caixa_a - a) / 2), l, a)
        self.imagem.show()
        if lugar != self.lugar:
            self.lugar = lugar
            GLib.idle_add(lambda: self.queue_resize() or False)  # fora da distribuição em andamento

    def lugar_da_capa(self, _overlay, filho, ret):
        if filho is not self.imagem or not self.lugar:
            return False
        ret.x, ret.y, ret.width, ret.height = self.lugar
        return True

    def escolhe_arquivo(self, pedido):
        topo = self.get_toplevel()
        dialogo = Gtk.FileChooserNative.new(pedido.get("titulo", "Escolher imagem"),
                                            topo if isinstance(topo, Gtk.Window) else None,
                                            Gtk.FileChooserAction.OPEN, "Escolher", "Cancelar")
        filtro = Gtk.FileFilter()
        filtro.set_name("Imagens (JPEG, PNG)")
        for tipo in ("image/jpeg", "image/png"):
            filtro.add_mime_type(tipo)
        dialogo.add_filter(filtro)
        imagens = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if imagens:
            dialogo.set_current_folder(imagens)

        def resposta(d, r):
            caminho = d.get_filename() if r == Gtk.ResponseType.ACCEPT else None
            self.manda(arquivo={"id": pedido.get("id"), "caminho": caminho})
            d.destroy()
            self.dialogo = None
        dialogo.connect("response", resposta)
        self.dialogo = dialogo  # sem esta referência o Python descarta o diálogo antes de ele abrir
        dialogo.show()


class Janela(Gtk.Window):
    def __init__(self, comando):
        super().__init__(title="録音 ROKUON")
        self.set_icon_name("rokuon")
        largura, altura = le_config().get("janela", [1480, 900])
        self.set_default_size(largura, altura)
        self.saindo = False
        self.conteudo = Conteudo(comando, self.acabou)
        self.add(self.conteudo)
        self.connect("delete-event", self.fechando)
        self.conteudo.term.grab_focus()

    def fechando(self, *_):
        """Fechar a janela pede para a interface sair (ela confirma se há tarefa rodando)."""
        if self.saindo:
            return False
        self.conteudo.term.feed_child(b"\x11")  # Ctrl+Q
        return True

    def acabou(self):
        self.saindo = True
        cfg = le_config()
        cfg["janela"] = list(self.get_size())
        try:
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps(cfg, indent=1))
        except OSError:
            pass
        Gtk.main_quit()


def main():
    comando = sys.argv[1:] or [str(PASTA / "disco"), "tui"]
    Gtk.Window.set_default_icon_name("rokuon")
    j = Janela(comando)
    j.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
