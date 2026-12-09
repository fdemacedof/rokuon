"""Janela do ROKUON: a interface roda num terminal embutido (sem a cara de terminal) e as
capas aparecem como imagens de verdade, desenhadas por cima, no lugar que a interface indica.

A interface (tui.py) conversa com a janela por um socket Unix (variável ROKUON_JANELA),
uma mensagem JSON por linha:
  interface -> janela: capa {arq, x, y, w, h} ou null (em células), fundo e texto "#rrggbb",
                       fonte "glasstty" | "3270" | "spleen" | "unifont" | "ocra" | "plex" | "sistema",
                       logo {x, y, w, h, gira, arq, brilho} ou null (o disco do ROKUON girando no
                       player; com arq, o disco de um vinil, em PNG, e o brilho parado por cima),
                       crt "suave" | "media" | "forte" | null (a tela de tubo),
                       virada {x, y, w, h, de, para} ou null (o vinil virando de lado, no lugar da
                       capa do player; de e para são os SVGs das duas faces),
                       painel {tipo "vu" | "fita", x, y, w, h, gira, fr, cores} ou null (o visual que a
                       janela desenha) e nivel [esq, dir] (de 0 a 1, os ponteiros do VU),
                       mini {cols, linhas} ou null (a janela encolhe para o mini player, ou volta),
                       mini_fixas [linhas] (no mini player, as linhas com controles: o resto arrasta),
                       traz true (os controles de mídia pediram a janela),
                       escolhe_arquivo {id, titulo, pasta, tipos, varios}
  janela -> interface: celula [largura, altura] em pixels, arquivo {id, caminho, caminhos},
                       soltou [caminhos] (arquivos arrastados para a janela)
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

import idiomas  # noqa: E402
from idiomas import tr  # noqa: E402

Gdk.set_program_class("rokuon")

PASTA = Path(__file__).resolve().parent
LOGO = next((s for s in (PASTA / "debian" / "rokuon.svg", Path("/usr/share/icons/hicolor/scalable/apps/rokuon.svg"))
             if s.exists()), None)
# tamanho da fonte (escala do VTE): os mesmos passos de configurações → fonte na interface
TAMANHOS = (0.8, 0.9, 1.0, 1.1, 1.2, 1.35, 1.5, 1.7, 2.0)

# fontes da janela: família e quanto maior que a monoespaçada do sistema, para dar mais ou menos
# o mesmo número de colunas (a Glass TTY e a 3270 desenham letras menores no mesmo tamanho)
FONTES = {"glasstty": ("Glass TTY VT220", 1.3), "3270": ("IBM 3270", 1.2), "spleen": ("Spleen 8x16", 1.09),
          "unifont": ("Unifont", 1.18), "ocra": ("OCRA", 0.82), "plex": ("IBM Plex Mono", 1.0),
          "sistema": (None, 1.0)}
GIRO = 0.55  # voltas por segundo, perto de um LP (33⅓ rpm)
GAMA = 2.2  # a tela guarda as cores com gama: um valor de 50% emite uns 22% da luz
# a tela de tubo, pensada em luz de verdade (não em valor de tela); a conta com o gama acha a
# transparência que dá cada efeito. Por nível: quanto da luz cada linha escura tira; quanto o
# fósforo brilha a mais, em halo; quanto a faixa que rola clareia; quanto da luz os cantos do vidro
# perdem; e a força do reflexo da sala no vidro
CRT_NIVEIS = {
    "suave": {"linha": 0.25, "halo": 0.02, "faixa": 0.06, "vidro": 0.25, "reflexo": 0.012, "ruido": 0.035},
    "media": {"linha": 0.40, "halo": 0.04, "faixa": 0.10, "vidro": 0.35, "reflexo": 0.020, "ruido": 0.055},
    "forte": {"linha": 0.55, "halo": 0.06, "faixa": 0.15, "vidro": 0.45, "reflexo": 0.030, "ruido": 0.08},
}
RUIDO_LADO, RUIDO_QUADROS = 192, 6  # o chuvisco: quadros de 192 px, repetidos pela tela, trocando
_ruidos = {}


def ruido_crt(nivel):
    """Os quadros do chuvisco: pontos claros e escuros de força aleatória (até n["ruido"] de
    opacidade), em ARGB pré-multiplicado. Feitos uma vez por nível."""
    if nivel not in _ruidos:
        maximo = CRT_NIVEIS[nivel]["ruido"]
        quadros = []
        for _ in range(RUIDO_QUADROS):
            bruto = os.urandom(RUIDO_LADO * RUIDO_LADO * 2)
            px = bytearray(RUIDO_LADO * RUIDO_LADO * 4)
            for k in range(RUIDO_LADO * RUIDO_LADO):
                a = int(bruto[2 * k] * maximo)
                cor = a if bruto[2 * k + 1] & 1 else 0  # claro (branco com alfa a) ou escuro (preto)
                px[4 * k:4 * k + 4] = bytes((cor, cor, cor, a))
            sup = cairo.ImageSurface.create_for_data(px, cairo.FORMAT_ARGB32, RUIDO_LADO, RUIDO_LADO)
            quadros.append((sup, px))  # o px fica junto: a superfície usa a memória dele
        _ruidos.clear()
        _ruidos[nivel] = quadros
    return _ruidos[nivel]
# o halo do fósforo: cópias da tela deslocadas (dx, dy, peso), somadas; os pesos somam 1
HALO = ((0, 0, 0.4), (1, 0, 0.1), (-1, 0, 0.1), (0, 1, 0.1), (0, -1, 0.1),
        (2, 0, 0.05), (-2, 0, 0.05), (0, 2, 0.05), (0, -2, 0.05))
_vidros = {}


def em_tela(luz):
    """A fração de luz que sobra -> o quanto escurecer no valor de tela (o alfa do preto por cima)."""
    return 1 - max(luz, 0) ** (1 / GAMA)


def vidro_crt(w, h, escala, nivel):
    """O vidro abaulado do tubo, parado: as bordas perdendo luz para fora, os cantos arredondados
    (o gabinete por trás) e o reflexo de uma janela da sala no canto de cima. Desenhado uma vez
    por tamanho e nível."""
    chave = (w, h, escala, nivel)
    if chave in _vidros:
        return _vidros[chave]
    _vidros.clear()
    n = CRT_NIVEIS[nivel]
    sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * escala, h * escala)
    sup.set_device_scale(escala, escala)
    cr = cairo.Context(sup)
    # as bordas: um oval que escurece do meio para fora (em luz, até perder n["vidro"] nos cantos)
    cr.save()
    cr.translate(w / 2, h / 2)
    cr.scale(w / 2, h / 2)
    borda = cairo.RadialGradient(0, 0, 0.55, 0, 0, 1.45)
    for t in (0, 0.25, 0.5, 0.75, 1):
        borda.add_color_stop_rgba(t, 0, 0, 0, em_tela(1 - n["vidro"] * t ** 1.6))
    cr.set_source(borda)
    cr.paint()
    cr.restore()
    # o reflexo: uma mancha clara, alongada e inclinada, no canto de cima à esquerda
    cr.save()
    cr.translate(w * 0.24, h * 0.2)
    cr.rotate(-0.35)
    cr.scale(w * 0.22, h * 0.13)
    luz = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
    luz.add_color_stop_rgba(0, 1, 1, 1, n["reflexo"])
    luz.add_color_stop_rgba(0.6, 1, 1, 1, n["reflexo"] * 0.5)
    luz.add_color_stop_rgba(1, 1, 1, 1, 0)
    cr.set_source(luz)
    cr.paint()
    cr.restore()
    # os cantos arredondados do vidro: fora dele, o gabinete escuro
    r = max(10, min(w, h) * 0.035)
    cr.new_path()
    cr.rectangle(0, 0, w, h)
    cr.new_sub_path()
    cr.arc(w - r, r, r, -math.pi / 2, 0)
    cr.arc(w - r, h - r, r, 0, math.pi / 2)
    cr.arc(r, h - r, r, math.pi / 2, math.pi)
    cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()
    cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    cr.set_source_rgb(0.02, 0.02, 0.02)
    cr.fill()
    _vidros[chave] = sup
    return sup


def nivel_crt(cfg):
    """O nível da tela de tubo na configuração (as versões antigas guardavam True/False)."""
    v = cfg.get("crt", "media")
    return "media" if v is True else v if v in CRT_NIVEIS else None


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


VERMELHO = (0.878, 0.322, 0.247)  # o vermelho do logo: a zona alta do VU e a cabeça da fita
VEL_FITA = 0.9  # a velocidade da fita: a bobina menor gira mais rápido, como numa de verdade


def cor_cairo(cor):
    c = rgba(cor)
    return c.red, c.green, c.blue


def mistura(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


def caixa_redonda(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def desenha_vu(cr, w, h, niveis, cores):
    """Dois mostradores: lado a lado se houver largura, senão um sobre o outro."""
    lado_a_lado = w >= 1.4 * h
    n_w = (w - 36) / 2 if lado_a_lado else w - 24
    n_h = min(n_w * 0.62, h - 24 if lado_a_lado else (h - 36) / 2)
    n_w = min(n_w, n_h / 0.62)
    total_w, total_h = (2 * n_w + 12, n_h) if lado_a_lado else (n_w, 2 * n_h + 12)
    x0, y0 = (w - total_w) / 2, (h - total_h) / 2
    for k, (nome, nivel) in enumerate(zip("LR", niveis)):
        x = x0 + (n_w + 12) * k if lado_a_lado else x0
        y = y0 if lado_a_lado else y0 + (n_h + 12) * k
        mostrador_vu(cr, x, y, n_w, n_h, nivel, nome, cores)


def mostrador_vu(cr, x, y, w, h, nivel, nome, cores):
    face = mistura(cores["fundo"], cores["texto"], 0.07)
    caixa_redonda(cr, x, y, w, h, max(4, h * 0.05))
    cr.set_source_rgb(*face)
    cr.fill_preserve()
    cr.set_source_rgb(*cores["borda"])
    cr.set_line_width(2)
    cr.stroke()
    cx, cy, r = x + w / 2, y + h * 1.02, h * 0.82
    ini, fim = math.radians(-138), math.radians(-42)
    angulo = lambda f: ini + (fim - ini) * f
    zona = 0.72  # 0 VU: daqui para cima, o vermelho
    cr.set_line_width(max(2, h * 0.022))
    cr.set_source_rgb(*cores["texto"])
    cr.arc(cx, cy, r, ini, angulo(zona))
    cr.stroke()
    cr.set_line_width(max(3, h * 0.045))
    cr.set_source_rgb(*VERMELHO)
    cr.arc(cx, cy, r, angulo(zona), fim)
    cr.stroke()
    cr.select_font_face("monospace", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(max(9, h * 0.065))
    for f, rotulo in ((0, "20"), (0.24, "10"), (0.48, "5"), (zona, "0"), (1, "+3")):
        a = angulo(f)
        cr.set_source_rgb(*(VERMELHO if f > zona else cores["texto"]))
        cr.set_line_width(max(1, h * 0.012))
        cr.move_to(cx + r * math.cos(a), cy + r * math.sin(a))
        cr.line_to(cx + (r * 1.05) * math.cos(a), cy + (r * 1.05) * math.sin(a))
        cr.stroke()
        e = cr.text_extents(rotulo)
        cr.move_to(cx + r * 1.14 * math.cos(a) - e.width / 2, cy + r * 1.14 * math.sin(a) + e.height / 2)
        cr.show_text(rotulo)
    cr.set_font_size(max(10, h * 0.09))
    cr.set_source_rgb(*mistura(cores["fundo"], cores["texto"], 0.7))
    rotulo = f"VU  {nome}"
    e = cr.text_extents(rotulo)
    cr.move_to(cx - e.width / 2, y + h * 0.93)
    cr.show_text(rotulo)
    # o ponteiro nasce fora do mostrador: recorta para não sair da caixa
    cr.save()
    caixa_redonda(cr, x + 1, y + 1, w - 2, h - 2, max(4, h * 0.05))
    cr.clip()
    a = angulo(min(max(nivel, 0), 1))
    cr.set_source_rgb(*cores["texto"])
    cr.set_line_width(max(1.5, h * 0.016))
    cr.move_to(cx + r * 0.42 * math.cos(a), cy + r * 0.42 * math.sin(a))
    cr.line_to(cx + r * 1.03 * math.cos(a), cy + r * 1.03 * math.sin(a))
    cr.stroke()
    cr.restore()


def raios_fita(fr, minimo=0.32, maximo=1.0):
    """Quanta fita há em cada bobina (a área do rolo é o que se conserva): a da esquerda esvazia."""
    total = maximo ** 2 - minimo ** 2
    fr = min(max(fr, 0), 1)
    return (math.sqrt(minimo ** 2 + total * (1 - fr)), math.sqrt(minimo ** 2 + total * fr))


def desenha_fita(cr, w, h, angulos, fr, cores):
    """O gravador de rolo: duas bobinas, a fita passando pela cabeça embaixo, no meio."""
    larg = min(w - 24, (h - 24) * 1.7)
    R = larg * 0.235
    cy, sep = (h - larg / 1.7) / 2 + R + 4, larg * 0.26
    cx = w / 2
    raios = raios_fita(fr)
    cabeca_y = cy + R * 1.55
    centros = ((cx - sep, cy), (cx + sep, cy))
    # a fita: de cada rolo até a cabeça
    cr.set_source_rgb(*mistura(cores["fundo"], cores["texto"], 0.55))
    cr.set_line_width(max(1.5, R * 0.03))
    for (x, y), raio, lado in zip(centros, raios, (-1, 1)):
        cr.move_to(x + lado * R * raio, y)
        cr.line_to(cx + lado * R * 0.45, cabeca_y)
    cr.line_to(cx - R * 0.45, cabeca_y)
    cr.stroke()
    caixa_redonda(cr, cx - R * 0.26, cabeca_y - R * 0.05, R * 0.52, R * 0.2, 2)
    cr.set_source_rgb(*VERMELHO)
    cr.fill()
    for (x, y), raio, ang in zip(centros, raios, angulos):
        # a borda da bobina, o rolo de fita e o miolo
        cr.arc(x, y, R, 0, 2 * math.pi)
        cr.set_source_rgb(*mistura(cores["fundo"], cores["texto"], 0.08))
        cr.fill_preserve()
        cr.set_source_rgb(*cores["borda"])
        cr.set_line_width(max(1.5, R * 0.025))
        cr.stroke()
        cr.arc(x, y, R * raio * 0.97, 0, 2 * math.pi)
        cr.set_source_rgb(*mistura(cores["fundo"], cores["destaque"], 0.55))
        cr.fill()
        cr.arc(x, y, R * 0.3, 0, 2 * math.pi)
        cr.set_source_rgb(*mistura(cores["fundo"], cores["texto"], 0.85))
        cr.fill()
        # os três raios do miolo: é por eles que se vê o giro
        cr.set_source_rgb(*cores["fundo"])
        cr.set_line_width(max(2, R * 0.05))
        for k in range(3):
            a = ang + k * 2 * math.pi / 3
            cr.move_to(x + R * 0.09 * math.cos(a), y + R * 0.09 * math.sin(a))
            cr.line_to(x + R * 0.27 * math.cos(a), y + R * 0.27 * math.sin(a))
            cr.stroke()
        cr.arc(x, y, R * 0.07, 0, 2 * math.pi)
        cr.fill()


class Conteudo(Gtk.Overlay):
    """Terminal embutido rodando a interface + a imagem da capa por cima."""

    def __init__(self, comando, ao_acabar):
        super().__init__()
        cfg = le_config()
        self.cliente, self.buf, self.capa, self.dialogo = None, b"", None, None
        self.term = Vte.Terminal()
        self.term.set_font(self.fonte(cfg.get("fonte", "glasstty")))
        self.term.set_font_scale(cfg.get("tamanho", 1.0) if cfg.get("tamanho") in TAMANHOS else 1.0)
        self.term.connect("key-press-event", self.tecla)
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
        # o vinil virando de lado entre um lado e outro, no lugar da capa do player
        self.vira = Gtk.Box()  # sem janela própria do GDK: não tem como pegar os cliques
        self.vira.set_no_show_all(True)
        self.vira.connect("draw", self.desenha_virada)
        self.vira.connect("realize", sem_cliques)
        self.add_overlay(self.vira)
        self.set_overlay_pass_through(self.vira, True)
        self.virada, self.lugar_vira, self.faces, self.vira_t0, self.vira_timer = None, None, None, 0, None
        # os medidores de VU e as bobinas de fita, no lado do visual do player
        self.quadro = Gtk.Box()  # sem janela própria do GDK: não tem como pegar os cliques
        self.quadro.set_no_show_all(True)
        self.quadro.connect("draw", self.desenha_painel)
        self.quadro.connect("realize", sem_cliques)
        self.add_overlay(self.quadro)
        self.set_overlay_pass_through(self.quadro, True)
        self.painel, self.lugar_painel, self.painel_timer = None, None, None
        self.ponteiros, self.alvos, self.bobinas, self.t_painel = [0.0, 0.0], [0.0, 0.0], [0.0, 0.0], 0
        # por cima de tudo, a tela de CRT: linhas de varredura e uma faixa de luz descendo devagar
        self.crt_y, self.crt_nivel, self.crt_timer, self.crt_quadro = 0, None, None, 0
        self.crt = Gtk.Box()  # sem janela própria do GDK: não tem como pegar os cliques
        self.crt.connect("draw", self.desenha_crt)
        self.crt.connect("realize", sem_cliques)
        self.add_overlay(self.crt)
        self.set_overlay_pass_through(self.crt, True)
        self.muda_crt(nivel_crt(cfg))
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
        # arquivos arrastados para a janela (as fotos do CD) vão para a interface como caminhos
        self.term.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new("text/uri-list", 0, 0)],
                                Gdk.DragAction.COPY)
        self.term.connect("drag-data-received", self.soltou)
        self.mini_fixas = []
        self.term.connect("button-press-event", self.clique_mini)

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
            # o que a fonte retrô não tem (setas, ▶, ⚠...) vem da DejaVu Sans Mono, que cabe na célula;
            # o japonês, da Unifont, um bitmap como as fontes retrô (se não houver, o sistema escolhe)
            desc.set_family(f"{familia}, DejaVu Sans Mono, Unifont-JP")
            desc.set_size(round(tam * fator) * Pango.SCALE)
        return desc

    def clique_mini(self, _w, ev):
        """O mini player não tem barra de título: arrastar por ele move a janela (menos nas linhas
        com controles, que a interface informa) e o botão direito abre o menu da janela."""
        topo = self.get_toplevel()
        if not getattr(topo, "medida_mini", None) or ev.type != Gdk.EventType.BUTTON_PRESS:
            return False
        if ev.button == 3:
            topo.get_window().show_window_menu(ev)
            return True
        pad = self.term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
        if ev.button == 1 and int((ev.y - pad.top) / self.term.get_char_height()) not in self.mini_fixas:
            topo.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)
            return True
        return False

    def tecla(self, _w, ev):
        """Ctrl+= / Ctrl++ aumenta a fonte, Ctrl+- diminui, Ctrl+0 volta ao normal; a interface guarda."""
        if not ev.state & Gdk.ModifierType.CONTROL_MASK:
            return False
        nome = Gdk.keyval_name(ev.keyval) or ""
        atual = min(TAMANHOS, key=lambda t: abs(t - self.term.get_font_scale()))
        i = TAMANHOS.index(atual)
        if nome in ("equal", "plus", "KP_Add"):
            novo = TAMANHOS[min(i + 1, len(TAMANHOS) - 1)]
        elif nome in ("minus", "KP_Subtract"):
            novo = TAMANHOS[max(i - 1, 0)]
        elif nome in ("0", "KP_0"):
            novo = 1.0
        else:
            return False
        if novo != self.term.get_font_scale():
            self.term.set_font_scale(novo)
            self.manda(tamanho=novo)
        return True

    # ---------- conversa com a interface ----------

    def aceita(self, *_):
        """A interface conectou. Pode ser de novo (trocou o idioma e reiniciou): o que a anterior
        pôs por cima sai, e ela manda tudo outra vez."""
        cliente, _ = self.servidor.accept()
        self.cliente, self.buf = cliente, b""
        self.capa, self.logo = None, None
        self.posiciona()
        self.posiciona_logo()
        self.recebe_virada(None)
        self.recebe_painel(None)
        self.manda_janela("mini", None)
        GLib.io_add_watch(cliente.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.recebe, cliente)
        self.manda_celula()
        return True

    def manda_janela(self, metodo, *args):
        """Pede à janela de verdade (nos testes sem tela, o Conteudo fica em outra e nada acontece)."""
        f = getattr(self.get_toplevel(), metodo, None)
        if f:
            f(*args)

    def manda(self, **d):
        if self.cliente:
            try:
                self.cliente.sendall((json.dumps(d) + "\n").encode())
            except OSError:
                pass

    def manda_celula(self):
        self.manda(celula=[self.term.get_char_width(), self.term.get_char_height()])
        self.posiciona()

    def recebe(self, _fd, cond, cliente):
        bloco = cliente.recv(65536) if cond & GLib.IO_IN else b""
        if not bloco:
            if cliente is self.cliente:
                self.cliente = None
            cliente.close()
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
            if "virada" in d:
                self.recebe_virada(d["virada"])
            if "painel" in d:
                self.recebe_painel(d["painel"])
            if "nivel" in d:
                self.alvos = d["nivel"]
            if "crt" in d:
                self.muda_crt(d["crt"] if d["crt"] in CRT_NIVEIS else None)
            if "mini" in d:
                self.manda_janela("mini", d["mini"])
            if "mini_fixas" in d:
                self.mini_fixas = d["mini_fixas"]
            if d.get("traz"):
                self.manda_janela("present")
            if "fonte" in d:  # a interface recebe as medidas novas pelo char-size-changed
                self.term.set_font(self.fonte(d["fonte"]))
            if d.get("tamanho") in TAMANHOS:
                self.term.set_font_scale(d["tamanho"])
            if "escolhe_arquivo" in d:
                try:
                    self.escolhe_arquivo(d["escolhe_arquivo"])
                except Exception:  # aberta pelo atalho, a janela não tem onde mostrar o erro
                    registra_erro()
                    self.manda(arquivo={"id": d["escolhe_arquivo"].get("id"), "caminho": None})
        return True

    def soltou(self, _w, _ctx, _x, _y, dados, _info, _hora):
        caminhos = [p for p in (GLib.filename_from_uri(u)[0] for u in dados.get_uris() or []
                                if u.startswith("file://")) if p]
        if caminhos:
            self.manda(soltou=caminhos)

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
        lugar = self.lugar if filho is self.imagem else self.lugar_logo if filho is self.disco \
            else self.lugar_vira if filho is self.vira else self.lugar_painel if filho is self.quadro else None
        if not lugar:
            return False
        ret.x, ret.y, ret.width, ret.height = lugar
        return True

    # ---------- tela de CRT ----------

    CRT_VEL = 28  # pixels por segundo da faixa que rola (devagar, como num CRT filmado)

    def muda_crt(self, nivel):
        self.crt_nivel = nivel
        if nivel and self.crt_timer is None:
            self.crt_timer = GLib.timeout_add(83, self.desce_crt)
        elif not nivel and self.crt_timer is not None:
            GLib.source_remove(self.crt_timer)
            self.crt_timer = None
        self.crt.queue_draw()

    def faixa_crt(self, h):
        """(topo, altura) da faixa que rola agora: um terço da tela, descendo pelo relógio."""
        alt = max(60, h // 3)
        return (GLib.get_monotonic_time() / 1e6 * self.CRT_VEL) % (h + alt) - alt, alt

    def desce_crt(self):
        """A cada 1/12 s: o chuvisco troca de quadro (a tela toda é redesenhada) e a faixa anda."""
        h = self.get_allocated_height()
        if h and self.crt.get_mapped():
            self.crt_y = self.faixa_crt(h)[0]
            self.crt_quadro += 1
            self.crt.queue_draw()
        return True

    def desenha_crt(self, area, cr):
        """A tela de tubo por cima do que o terminal acabou de desenhar, com as contas em luz:
        1. o fósforo: cópias da tela, em halo, somadas; devolvem a luz que as linhas tiram (e um
           pouco mais), espalhada em volta do que é claro;
        2. a faixa que rola: soma mais uma cópia, mais forte no meio dela (clareia o que está na
           tela, sem acinzentar o preto);
        3. as linhas de varredura, uma escura a cada duas;
        4. o chuvisco, de leve, que muda a cada quadro;
        5. o vidro: bordas, cantos e o reflexo, parados."""
        if not self.crt_nivel:
            return False
        n = CRT_NIVEIS[self.crt_nivel]
        w, h = area.get_allocated_width(), area.get_allocated_height()
        x1, y1, x2, y2 = cr.clip_extents()  # só o pedaço que está sendo redesenhado
        x1, y1 = max(0, math.floor(x1) - 2), max(0, math.floor(y1) - 2)
        x2, y2 = min(w, math.ceil(x2) + 2), min(h, math.ceil(y2) + 2)
        if x2 <= x1 or y2 <= y1:
            return False
        alvo = cr.get_target()
        escala = round(alvo.get_device_scale()[0]) or 1
        copia = cairo.ImageSurface(cairo.FORMAT_RGB24, (x2 - x1) * escala, (y2 - y1) * escala)
        copia.set_device_scale(escala, escala)
        c = cairo.Context(copia)
        c.translate(-x1, -y1)
        tela = cairo.SurfacePattern(alvo)
        tela.set_matrix(cr.get_matrix())  # a tela do jeito que a camada a vê
        c.set_source(tela)
        c.set_operator(cairo.OPERATOR_SOURCE)
        c.paint()
        cr.save()
        cr.set_operator(cairo.OPERATOR_ADD)
        # metade das linhas perde n["linha"] da luz: na média sobra 1 - linha/2; a cópia somada
        # multiplica o valor de tela por g, o que em luz vale g ** GAMA
        ganho = (1 / (1 - n["linha"] / 2)) ** (1 / GAMA) - 1 + n["halo"]
        for dx, dy, peso in HALO:
            cr.set_source_surface(copia, x1 + dx, y1 + dy)
            cr.paint_with_alpha(ganho * peso)
        topo, alt = self.faixa_crt(h)
        faixas = 12  # a faixa em tiras, mais forte no meio (um sino)
        for k in range(faixas):
            ya, yb = topo + alt * k / faixas, topo + alt * (k + 1) / faixas
            if yb < y1 or ya > y2:
                continue
            forca = math.sin(math.pi * (k + 0.5) / faixas) ** 2
            cr.save()
            cr.rectangle(x1, ya, x2 - x1, yb - ya)
            cr.clip()
            cr.set_source_surface(copia, x1, y1)
            cr.paint_with_alpha(((1 + n["faixa"]) ** (1 / GAMA) - 1) * forca)
            cr.restore()
        cr.restore()
        cr.set_source_rgba(0, 0, 0, em_tela(1 - n["linha"]))
        for y in range(int(y1) - int(y1) % 2, int(y2) + 1, 2):
            cr.rectangle(x1, y, x2 - x1, 1)
        cr.fill()
        # o chuvisco: um quadro por vez, em posição sorteada (o desenho não se repete à vista)
        quadros = ruido_crt(self.crt_nivel)
        k = self.crt_quadro
        sup = quadros[k % len(quadros)][0]
        chuvisco = cairo.SurfacePattern(sup)
        chuvisco.set_extend(cairo.EXTEND_REPEAT)
        chuvisco.set_filter(cairo.FILTER_NEAREST)
        m = cairo.Matrix()
        m.translate((k * 73) % RUIDO_LADO, (k * 131) % RUIDO_LADO)
        chuvisco.set_matrix(m)
        cr.set_source(chuvisco)
        cr.rectangle(x1, y1, x2 - x1, y2 - y1)
        cr.fill()
        cr.set_source_surface(vidro_crt(w, h, escala, self.crt_nivel), 0, 0)
        cr.paint()
        return False

    # ---------- o disco girando ----------

    def posiciona_logo(self):
        lg = self.logo
        if not lg or not (lg.get("arq") or LOGO):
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
        lg = self.logo or {}
        arq = lg.get("arq") or (str(LOGO) if LOGO else None)
        if not lado or not arq:
            return False
        escala = self.get_scale_factor()
        chave = (lado * escala, arq, lg.get("brilho"))
        if not self.pb_logo or self.pb_logo[0] != chave:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(arq, lado * escala, lado * escala, True)
                luz = GdkPixbuf.Pixbuf.new_from_file_at_scale(lg["brilho"], lado * escala, lado * escala, True) \
                    if lg.get("brilho") else None
            except GLib.Error:
                return False
            self.pb_logo = (chave, pb, luz)
        _, pb, luz = self.pb_logo
        cr.translate(lado / 2, lado / 2)
        cr.scale(1 / escala, 1 / escala)
        cr.save()
        cr.rotate(self.angulo)
        Gdk.cairo_set_source_pixbuf(cr, pb, -pb.get_width() / 2, -pb.get_height() / 2)
        cr.paint()
        cr.restore()
        if luz:  # a luz nos sulcos fica parada enquanto o disco gira
            Gdk.cairo_set_source_pixbuf(cr, luz, -luz.get_width() / 2, -luz.get_height() / 2)
            cr.paint()
        return False

    # ---------- vinil virando de lado ----------

    VIRA_ESPERA, VIRA_DURA = 0.35, 1.3  # segundos parado antes de virar; quanto leva a virada

    def recebe_virada(self, v):
        antes, self.virada = self.virada, v
        if not v:
            self.lugar_vira, self.faces = None, None
            self.vira.hide()
            if self.vira_timer is not None:
                GLib.source_remove(self.vira_timer)
                self.vira_timer = None
            return
        cw, ch = self.term.get_char_width(), self.term.get_char_height()
        pad = self.term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
        lado = min(v["w"] * cw, v["h"] * ch)
        self.lugar_vira = (int(pad.left + v["x"] * cw + (v["w"] * cw - lado) / 2),
                           int(pad.top + v["y"] * ch + (v["h"] * ch - lado) / 2), lado, lado)
        if not antes or (antes["de"], antes["para"]) != (v["de"], v["para"]):  # outra virada: começa do início
            self.faces, self.vira_t0 = None, GLib.get_monotonic_time()
            if self.vira_timer is None:
                self.vira_timer = GLib.timeout_add(16, self.anda_virada)
        self.vira.show()
        GLib.idle_add(lambda: self.queue_resize() or False)

    def anda_virada(self):
        self.vira.queue_draw()
        if (GLib.get_monotonic_time() - self.vira_t0) / 1e6 > self.VIRA_ESPERA + self.VIRA_DURA:
            self.vira_timer = None
            return False  # parado no lado novo até o play
        return True

    def face(self, svg, lado):
        ld = GdkPixbuf.PixbufLoader.new_with_type("svg")
        ld.set_size(lado, lado)
        ld.write(svg.encode())
        ld.close()
        return ld.get_pixbuf()

    def desenha_virada(self, area, cr):
        lado = min(area.get_allocated_width(), area.get_allocated_height())
        Gdk.cairo_set_source_rgba(cr, self.fundo)
        cr.paint()
        if not lado or not self.virada:
            return False
        escala = self.get_scale_factor()
        if not self.faces or self.faces[0] != lado * escala:
            try:
                self.faces = (lado * escala, self.face(self.virada["de"], lado * escala),
                              self.face(self.virada["para"], lado * escala))
            except GLib.Error:
                return False
        t = (GLib.get_monotonic_time() - self.vira_t0) / 1e6 - self.VIRA_ESPERA
        u = min(max(t / self.VIRA_DURA, 0), 1)
        fi = math.pi * (1 - math.cos(math.pi * u)) / 2  # começa e termina devagar
        pb = self.faces[2 if fi > math.pi / 2 else 1]
        cr.translate(lado / 2, lado / 2)
        cr.scale(max(abs(math.cos(fi)), 0.004) / escala, 1 / escala)  # gira em torno do eixo vertical
        Gdk.cairo_set_source_pixbuf(cr, pb, -pb.get_width() / 2, -pb.get_height() / 2)
        cr.paint()
        return False

    # ---------- medidores de VU e bobinas de fita ----------

    def recebe_painel(self, p):
        self.painel = p
        if not p:
            self.lugar_painel = None
            self.quadro.hide()
            if self.painel_timer is not None:
                GLib.source_remove(self.painel_timer)
                self.painel_timer = None
            self.alvos = [0.0, 0.0]
            return
        cw, ch = self.term.get_char_width(), self.term.get_char_height()
        pad = self.term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
        lugar = (int(pad.left + p["x"] * cw), int(pad.top + p["y"] * ch), p["w"] * cw, p["h"] * ch)
        self.quadro.show()
        if lugar != self.lugar_painel:
            self.lugar_painel = lugar
            GLib.idle_add(lambda: self.queue_resize() or False)
        if self.painel_timer is None:
            self.t_painel = GLib.get_monotonic_time()
            self.painel_timer = GLib.timeout_add(33, self.anda_painel)

    def anda_painel(self):
        agora = GLib.get_monotonic_time()
        dt, self.t_painel = (agora - self.t_painel) / 1e6, agora
        p = self.painel
        alvos = self.alvos if p and p.get("gira") else [0.0, 0.0]  # pausado, o ponteiro volta ao repouso
        # como um VU de verdade: o ponteiro leva uns 300 ms para chegar aonde o som está
        passo = min(dt / 0.3 * 3, 1)
        self.ponteiros = [a + (b - a) * passo for a, b in zip(self.ponteiros, alvos)]
        if p and p.get("gira"):
            raios = raios_fita(p.get("fr", 0))
            self.bobinas = [(a + VEL_FITA * dt / r) % (2 * math.pi) for a, r in zip(self.bobinas, raios)]
        self.quadro.queue_draw()
        return True

    def desenha_painel(self, area, cr):
        p = self.painel
        if not p:
            return False
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cores = {k: cor_cairo(v) for k, v in p["cores"].items()}
        cr.set_source_rgb(*cores["fundo"])
        cr.paint()
        if p["tipo"] == "vu":
            desenha_vu(cr, w, h, self.ponteiros, cores)
        else:
            desenha_fita(cr, w, h, self.bobinas, p.get("fr", 0), cores)
        return False

    def escolhe_arquivo(self, pedido):
        topo = self.get_toplevel()
        pasta = pedido.get("pasta")
        idiomas.define()  # pode ter mudado desde que a janela abriu
        dialogo = Gtk.FileChooserNative.new(pedido.get("titulo", tr("Escolher imagem")),
                                            topo if isinstance(topo, Gtk.Window) else None,
                                            Gtk.FileChooserAction.SELECT_FOLDER if pasta
                                            else Gtk.FileChooserAction.OPEN, tr("Escolher"), tr("Cancelar"))
        if pasta:
            dialogo.set_current_folder(str(Path.home()))
        elif pedido.get("tipos") or pedido.get("iso"):
            tipos = pedido.get("tipos") or ["iso"]
            filtro = Gtk.FileFilter()
            nomes = [x.upper() for x in tipos]
            filtro.set_name(tr("{a} ou {b}", a=nomes[0], b=nomes[1]) if len(nomes) == 2 else nomes[0])
            for x in tipos:
                filtro.add_pattern(f"*.{x}")
                filtro.add_pattern(f"*.{x.upper()}")
            dialogo.add_filter(filtro)
            baixados = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
            dialogo.set_current_folder(baixados or str(Path.home()))
        else:
            varios = pedido.get("varios")  # as fotos do CD: o leitor também aceita WebP
            dialogo.set_select_multiple(bool(varios))
            filtro = Gtk.FileFilter()
            filtro.set_name(tr("Imagens (JPEG, PNG, WebP)") if varios else tr("Imagens (JPEG, PNG)"))
            for tipo in ("image/jpeg", "image/png") + (("image/webp",) if varios else ()):
                filtro.add_mime_type(tipo)
            dialogo.add_filter(filtro)
            imagens = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            if imagens:
                dialogo.set_current_folder(imagens)

        def resposta(d, r):
            caminhos = list(d.get_filenames() or []) if r == Gtk.ResponseType.ACCEPT else []
            self.manda(arquivo={"id": pedido.get("id"), "caminho": caminhos[0] if caminhos else None,
                                "caminhos": caminhos})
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
        self.medida_mini, self.normal = None, None  # o mini player; o tamanho para onde voltar
        self.conteudo = Conteudo(comando, self.acabou)
        self.add(self.conteudo)
        self.conteudo.term.connect("char-size-changed", lambda *_: self.encolhe())  # a letra mudou
        self.connect("delete-event", self.fechando)
        self.conteudo.term.grab_focus()

    # o GTK leva um instante para refazer a moldura: mudar o tamanho junto com a barra de título
    # usaria as medidas antigas, e a janela cresceria um pouco a cada volta
    ESPERA_MOLDURA = 80

    def mini(self, medida):
        """Encolhe para o mini player (`medida` em células), sem a barra de título, ou volta como
        estava."""
        if medida and not self.medida_mini:
            maximizada = self.is_maximized()
            self.normal = (*self.get_size(), maximizada)
            if maximizada:
                self.unmaximize()
        voltando = self.medida_mini and not medida
        self.medida_mini = medida
        if medida:
            if self.normal[2]:  # o sistema leva um instante para tirar do maximizado
                GLib.timeout_add(200, self.sai_do_maximizado)
            else:
                self.tira_barra()
        elif voltando:
            normal, self.normal = self.normal, None
            self.set_decorated(True)
            GLib.timeout_add(self.ESPERA_MOLDURA, self.volta_tamanho, normal)

    def sai_do_maximizado(self):
        """Guarda o tamanho de antes de maximizar: é a ele que o sistema volta ao desmaximizar, e
        sem isso a janela ficaria do tamanho do mini player."""
        if self.medida_mini:
            self.normal = (*self.get_size(), True)
            self.tira_barra()
        return False

    def tira_barra(self):
        self.set_decorated(False)  # a borda do ROKUON já emoldura
        GLib.timeout_add(self.ESPERA_MOLDURA, self.encolhe)

    def volta_tamanho(self, normal, tentativas=12):
        if self.medida_mini:  # entrou no mini de novo nesse meio-tempo
            return False
        if tuple(self.get_size()) != tuple(normal[:2]) and tentativas:  # como no encolhe: confere
            self.resize(normal[0], normal[1])
            GLib.timeout_add(100, self.volta_tamanho, normal, tentativas - 1)
        elif normal[2]:
            self.maximize()
        return False

    def encolhe(self, tentativas=12):
        """Pede o tamanho do mini player e confere: a moldura pode demorar mais que a espera, e
        um pedido feito antes disso se perde."""
        m, term = self.medida_mini, self.conteudo.term
        if not m:
            return False
        pad = term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
        alvo = (m["cols"] * term.get_char_width() + pad.left + pad.right,
                m["linhas"] * term.get_char_height() + pad.top + pad.bottom)
        if tuple(self.get_size()) != alvo:
            self.resize(*alvo)
            if tentativas:
                GLib.timeout_add(100, self.encolhe, tentativas - 1)
        return False

    def fechando(self, *_):
        """Fechar a janela pede para a interface sair (ela confirma se há tarefa rodando)."""
        if self.saindo:
            return False
        self.conteudo.term.feed_child(b"\x11")  # Ctrl+Q
        return True

    def acabou(self):
        self.saindo = True
        cfg = le_config()
        cfg["janela"] = list(self.normal[:2] if self.normal else self.get_size())  # não o tamanho do mini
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
