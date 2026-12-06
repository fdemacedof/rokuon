"""Janela do ROKUON: a interface roda num terminal embutido (sem a cara de terminal) e as
capas aparecem como imagens de verdade, desenhadas por cima, no lugar que a interface indica.

A interface (tui.py) conversa com a janela por um socket Unix (variável ROKUON_JANELA),
uma mensagem JSON por linha:
  interface -> janela: capa {arq, x, y, w, h} ou null (em células), fundo e texto "#rrggbb",
                       fonte "glasstty" | "3270" | "spleen" | "unifont" | "ocra" | "plex" | "sistema",
                       logo {x, y, w, h, gira} ou null (o disco do ROKUON girando no player),
                       escolhe_arquivo {id, titulo, pasta, tipos}
  janela -> interface: celula [largura, altura] em pixels, arquivo {id, caminho}
"""
import json
import math
import os
import socket
import sys
from pathlib import Path

import cairo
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
LOGO = next((s for s in (PASTA / "debian" / "rokuon.svg", Path("/usr/share/icons/hicolor/scalable/apps/rokuon.svg"))
             if s.exists()), None)
# fontes da janela: família e quanto maior que a monoespaçada do sistema, para dar mais ou menos
# o mesmo número de colunas (a Glass TTY e a 3270 desenham letras menores no mesmo tamanho)
FONTES = {"glasstty": ("Glass TTY VT220", 1.3), "3270": ("IBM 3270", 1.2), "spleen": ("Spleen 8x16", 1.09),
          "unifont": ("Unifont", 1.18), "ocra": ("OCRA", 0.82), "plex": ("IBM Plex Mono", 1.0),
          "sistema": (None, 1.0)}
GIRO = 0.55  # voltas por segundo, perto de um LP (33⅓ rpm)
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rokuon" / "config.json"
FUNDOS = {"grafite": "#121212", "preto": "#000000", "carvao": "#1d1f21", "noite": "#0e1525",
          "musgo": "#111a14", "vinho": "#1c1014", "sepia": "#1e1912", "papel": "#f2efe8"}  # versão 0.3


def sem_cliques(area):
    """As camadas por cima do terminal (CRT, disco girando) não podem pegar cliques: uma
    DrawingArea, com janela própria do GDK, pegava todos mesmo com o pass-through do
    GtkOverlay. As camadas agora são Gtk.Box (sem janela) e, por garantia, a área de clique
    da janela onde desenham fica vazia."""
    janela = area.get_window()
    if janela is not None:
        janela.input_shape_combine_region(cairo.Region(), 0, 0)


def registra_erro():
    """Guarda o erro em ~/.cache/rokuon/janela.log (aberta pelo atalho, não há terminal)."""
    import traceback
    try:
        log = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "rokuon" / "janela.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a") as f:
            f.write(traceback.format_exc() + "\n")
    except OSError:
        pass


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
        self.term.set_font(self.fonte(cfg.get("fonte", "glasstty")))
        self.term.set_scrollback_lines(0)
        self.term.set_mouse_autohide(True)
        self.term.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
        cores = cfg.get("cores") or {"fundo": FUNDOS.get(cfg.get("fundo"), "#121212")}
        self.term.set_colors(rgba(cores.get("texto", "#e0e0e0")), rgba(cores["fundo"]), None)
        self.fundo = rgba(cores["fundo"])
        self.add(self.term)
        self.imagem = Gtk.Image()
        self.imagem.set_no_show_all(True)
        self.add_overlay(self.imagem)
        self.set_overlay_pass_through(self.imagem, True)  # cliques vão para a interface
        self.lugar, self.carregada = None, None  # retângulo da capa na janela; chave da imagem
        # o disco do ROKUON girando, numa caixa que a interface reserva no player
        self.disco = Gtk.Box()  # sem janela própria do GDK: não tem como pegar os cliques
        self.disco.set_no_show_all(True)
        self.disco.connect("draw", self.desenha_disco)
        self.disco.connect("realize", sem_cliques)
        self.add_overlay(self.disco)
        self.set_overlay_pass_through(self.disco, True)
        self.logo, self.lugar_logo, self.angulo, self.giro, self.pb_logo = None, None, 0.0, None, None
        # por cima de tudo, a tela de CRT: linhas de varredura e uma faixa de luz descendo devagar
        self.crt, self.crt_y = None, 0
        if cfg.get("crt", True):
            self.crt = Gtk.Box()  # sem janela própria do GDK: não tem como pegar os cliques
            self.crt.connect("draw", self.desenha_crt)
            self.crt.connect("realize", sem_cliques)
            self.add_overlay(self.crt)
            self.set_overlay_pass_through(self.crt, True)
            GLib.timeout_add(50, self.desce_crt)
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

    def fonte(self, escolha):
        """A fonte escolhida em Configurações → Fonte, no tamanho proporcional ao do sistema.
        Se ela não estiver instalada, fica a monoespaçada do sistema."""
        try:
            base = Gio.Settings.new("org.gnome.desktop.interface").get_string("monospace-font-name")
        except Exception:
            base = "Monospace 11"
        desc = Pango.FontDescription.from_string(base)
        familia, fator = FONTES.get(escolha, FONTES["glasstty"])
        instaladas = {f.get_name() for f in self.term.get_pango_context().list_families()}
        if familia and familia in instaladas:
            tam = (desc.get_size() / Pango.SCALE) or 11
            # o que a fonte retrô não tem (setas, ▶, ⚠...) vem da DejaVu Sans Mono, que cabe na célula
            desc.set_family(f"{familia}, DejaVu Sans Mono")
            desc.set_size(round(tam * fator) * Pango.SCALE)
        return desc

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
                self.fundo = rgba(d["fundo"])
                self.disco.queue_draw()
            if "logo" in d:
                self.logo = d["logo"]
                self.posiciona_logo()
            if "fonte" in d:  # a interface recebe as medidas novas pelo char-size-changed
                self.term.set_font(self.fonte(d["fonte"]))
            if "escolhe_arquivo" in d:
                try:
                    self.escolhe_arquivo(d["escolhe_arquivo"])
                except Exception:  # aberta pelo atalho, a janela não tem onde mostrar o erro
                    registra_erro()
                    self.manda(arquivo={"id": d["escolhe_arquivo"].get("id"), "caminho": None})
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
        lugar = self.lugar if filho is self.imagem else self.lugar_logo if filho is self.disco else None
        if not lugar:
            return False
        ret.x, ret.y, ret.width, ret.height = lugar
        return True

    # ---------- tela de CRT ----------

    CRT_FAIXA = 140  # altura da faixa de luz, em pixels

    def desce_crt(self):
        h = self.get_allocated_height()
        if h and self.crt.get_mapped():
            antes = self.crt_y
            self.crt_y = (self.crt_y + 3) % (h + self.CRT_FAIXA)
            w = self.get_allocated_width()
            self.crt.queue_draw_area(0, antes - self.CRT_FAIXA, w, self.CRT_FAIXA + 6)
        return True

    def desenha_crt(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cr.set_source_rgba(0, 0, 0, 0.3)  # uma linha escura a cada dois pixels
        for y in range(0, h, 2):
            cr.rectangle(0, y, w, 1)
        cr.fill()
        y1 = self.crt_y
        faixa = cairo.LinearGradient(0, y1 - self.CRT_FAIXA, 0, y1)
        faixa.add_color_stop_rgba(0, 1, 1, 1, 0)
        faixa.add_color_stop_rgba(0.85, 1, 1, 1, 0.06)
        faixa.add_color_stop_rgba(1, 1, 1, 1, 0)
        cr.set_source(faixa)
        cr.rectangle(0, y1 - self.CRT_FAIXA, w, self.CRT_FAIXA)
        cr.fill()
        return False

    # ---------- o disco girando ----------

    def posiciona_logo(self):
        lg = self.logo
        if not lg or not LOGO:
            self.lugar_logo = None
            self.disco.hide()
            self.para_giro()
            return
        cw, ch = self.term.get_char_width(), self.term.get_char_height()
        pad = self.term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
        lado = min(lg["w"] * cw, lg["h"] * ch)
        x = int(pad.left + lg["x"] * cw + (lg["w"] * cw - lado) / 2)
        y = int(pad.top + lg["y"] * ch + (lg["h"] * ch - lado) / 2)
        lugar = (x, y, lado, lado)
        self.disco.show()
        if lugar != self.lugar_logo:
            self.lugar_logo = lugar
            GLib.idle_add(lambda: self.queue_resize() or False)
        if lg.get("gira") and self.giro is None:
            self.giro = GLib.timeout_add(33, self.anda)
        elif not lg.get("gira"):
            self.para_giro()

    def para_giro(self):
        if self.giro is not None:
            GLib.source_remove(self.giro)
            self.giro = None

    def anda(self):
        self.angulo = (self.angulo + 2 * math.pi * GIRO * 0.033) % (2 * math.pi)
        self.disco.queue_draw()
        return True

    def desenha_disco(self, area, cr):
        lado = min(area.get_allocated_width(), area.get_allocated_height())
        Gdk.cairo_set_source_rgba(cr, self.fundo)
        cr.paint()
        if not lado or not LOGO:
            return False
        escala = self.get_scale_factor()
        if not self.pb_logo or self.pb_logo[0] != lado * escala:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO), lado * escala, lado * escala, True)
            except GLib.Error:
                return False
            self.pb_logo = (lado * escala, pb)
        pb = self.pb_logo[1]
        cr.translate(lado / 2, lado / 2)
        cr.rotate(self.angulo)
        cr.scale(1 / escala, 1 / escala)
        Gdk.cairo_set_source_pixbuf(cr, pb, -pb.get_width() / 2, -pb.get_height() / 2)
        cr.paint()
        return False

    def escolhe_arquivo(self, pedido):
        topo = self.get_toplevel()
        pasta = pedido.get("pasta")
        dialogo = Gtk.FileChooserNative.new(pedido.get("titulo", "Escolher imagem"),
                                            topo if isinstance(topo, Gtk.Window) else None,
                                            Gtk.FileChooserAction.SELECT_FOLDER if pasta
                                            else Gtk.FileChooserAction.OPEN, "Escolher", "Cancelar")
        if pasta:
            dialogo.set_current_folder(str(Path.home()))
        elif pedido.get("tipos") or pedido.get("iso"):
            tipos = pedido.get("tipos") or ["iso"]
            filtro = Gtk.FileFilter()
            filtro.set_name(" ou ".join(x.upper() for x in tipos))
            for x in tipos:
                filtro.add_pattern(f"*.{x}")
                filtro.add_pattern(f"*.{x.upper()}")
            dialogo.add_filter(filtro)
            baixados = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
            dialogo.set_current_folder(baixados or str(Path.home()))
        else:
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
    if comando[0].endswith("disco"):  # com o mesmo Python da janela (no Mac, o do .venv, não o do sistema)
        comando = [sys.executable] + comando
    Gtk.Window.set_default_icon_name("rokuon")
    j = Janela(comando)
    j.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
