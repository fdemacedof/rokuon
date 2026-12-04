"""Interface de terminal do disco. Cada tarefa roda o script `disco` em modo JSON."""
import fcntl
import importlib.machinery
import importlib.util
import json
import os
import random
import shutil
import socket
import struct
import subprocess
import sys
import termios
import threading
import time
import urllib.parse
from pathlib import Path

from rich.cells import cell_len, set_cell_size
from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Color
from textual.css.query import NoMatches
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import (Button, Checkbox, ContentSwitcher, Footer, Header, Input, Label,
                             OptionList, ProgressBar, RadioButton, RadioSet, RichLog, Select,
                             SelectionList, Static)

def escape(texto):
    """Escapa '[' para o markup do Textual. O escape do rich deixa passar coisas como '[Errno 2]'."""
    return str(texto).replace("[", "\\[")


DISCO = os.environ.get("DISCO_BACKEND") or str(Path(__file__).resolve().parent / "disco")
AMBIENTE = {**os.environ, "DISCO_JSON": "1"}

# reaproveita as funções do script (estado do drive, pastas, tags) sem rodar o main dele
sys.dont_write_bytecode = True
_l = importlib.machinery.SourceFileLoader("disco", DISCO)
disco = importlib.util.module_from_spec(importlib.util.spec_from_loader("disco", _l))
_l.exec_module(disco)

PLAYLISTS = disco.DADOS / "playlists"
CAPAS = disco.CACHE / "capas"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rokuon" / "config.json"
MODO_CAPA = os.environ.get("ROKUON_CAPA", "sextantes")  # "blocos" se a fonte não tiver sextantes

# menu lateral: grupos que abrem e fecham (um aberto por vez) e itens soltos
GRUPOS = [
    ("reproduzir", "Reproduzir", [("disco", "◉", "Disco no drive"), ("assistir", "▶", "ISOs e vídeos")]),
    ("biblioteca", "Biblioteca", [("albuns", "♫", "Álbuns")]),  # + as playlists e "Nova playlist"
    ("ferramentas", "Ferramentas", [("cd", "♪", "CD → FLAC"), ("iso", "◉", "Disco → ISO"),
                                    ("mkv", "▦", "DVD → MKV"), ("deps", "⚙", "Programas")]),
    ("config", "Configurações", [("cores", "◐", "Cores")]),
]
SOLTOS = [("ajuda", "?", "Ajuda")]

# painéis que se recolhem e mudam de largura (arrastando as divisórias); fica salvo na configuração
LAYOUT = {"menu": 24, "menu_oculto": False, "lista": None, "lista_oculta": False,
          "capa": None, "capa_oculta": False}

# paletas completas, todas em cores sólidas: (id, nome, fundo, borda, texto, destaque)
PALETAS = [
    ("padrao", "Padrão", "#121212", "#0178d4", "#e0e0e0", "#0178d4"),
    ("grafite", "Grafite", "#1d1f21", "#6b6b6b", "#d8d8d8", "#5a6b7d"),
    ("ambar", "Âmbar", "#14100a", "#e0a526", "#f2c66d", "#9c6a0e"),
    ("fosforo", "Fósforo", "#0a120c", "#3fae6b", "#9be3b0", "#2e7d4f"),
    ("artico", "Ártico", "#2e3440", "#88c0d0", "#e5e9f0", "#5e81ac"),
    ("terra", "Terra", "#282828", "#d79921", "#ebdbb2", "#98694a"),
    ("petroleo", "Petróleo", "#002b36", "#268bd2", "#93a1a1", "#2aa198"),
    ("noturno", "Noturno", "#1e1b2e", "#bd93f9", "#f8f8f2", "#7c5cc4"),
    ("vinho", "Vinho", "#1c1014", "#d4638f", "#f0dce3", "#a33b62"),
    ("oceano", "Oceano", "#0e1525", "#2bb3c0", "#cfe3f0", "#1f6f9e"),
    ("mono", "Preto e branco", "#000000", "#ffffff", "#ffffff", "#5a5a5a"),
    ("papel", "Papel", "#f2efe8", "#8a7f6a", "#2b2620", "#8c3b2e"),
    ("neve", "Neve", "#fafafa", "#9a9a9a", "#1e1e1e", "#0178d4"),
]
# ajustes avulsos: (nome, cor)
BORDAS = [("Azul", "#0178d4"), ("Cinza", "#6b6b6b"), ("Branco", "#d8d8d8"), ("Âmbar", "#e0a526"),
          ("Verde", "#3fae6b"), ("Ciano", "#2bb3c0"), ("Gelo", "#88c0d0"), ("Lilás", "#9b7fd4"),
          ("Rosa", "#d4638f"), ("Vermelho", "#d9534f"), ("Areia", "#8a7f6a")]
FUNDOS = [("Grafite", "#121212"), ("Preto", "#000000"), ("Carvão", "#1d1f21"), ("Ardósia", "#2e3440"),
          ("Terra", "#282828"), ("Azul-noite", "#0e1525"), ("Petróleo", "#002b36"), ("Musgo", "#111a14"),
          ("Vinho", "#1c1014"), ("Sépia", "#1e1912"), ("Papel", "#f2efe8"), ("Neve", "#fafafa")]
TEXTOS = [("Claro", "#e0e0e0"), ("Branco", "#ffffff"), ("Gelo", "#e5e9f0"), ("Creme", "#ebdbb2"),
          ("Âmbar", "#f2c66d"), ("Verde", "#9be3b0"), ("Ciano", "#a6e3f0"), ("Rosa", "#f0dce3"),
          ("Cinza", "#93a1a1"), ("Sépia", "#2b2620"), ("Escuro", "#1e1e1e")]
# configurações antigas guardavam nomes em vez de cores
ANTIGOS = {"grafite": "#121212", "preto": "#000000", "carvao": "#1d1f21", "noite": "#0e1525",
           "musgo": "#111a14", "vinho": "#1c1014", "sepia": "#1e1912", "papel": "#f2efe8",
           "azul": "#0178d4", "cinza": "#6b6b6b", "branco": "#d8d8d8", "ambar": "#e0a526",
           "verde": "#3fae6b", "ciano": "#2bb3c0", "lilas": "#9b7fd4", "rosa": "#d4638f",
           "vermelho": "#d9534f"}
COLUNAS_COR = [("borda", BORDAS, "#cores_borda"), ("fundo", FUNDOS, "#cores_fundo"),
               ("texto", TEXTOS, "#cores_texto")]

IDIOMAS = {"Italian": "italiano", "Portuguese": "português", "English": "inglês",
           "Spanish": "espanhol", "French": "francês", "German": "alemão",
           "Japanese": "japonês", "?": "sem idioma"}
AJUDA = """\
[b]Como usar[/b]
O menu à esquerda tem quatro grupos; Enter abre um grupo (e fecha o outro).
[b]Reproduzir[/b]     o disco no drive e as ISOs. Com um CD ou DVD no drive, o
                programa já abre aqui; sem disco, abre na Biblioteca.
[b]Biblioteca[/b]     os álbuns da pasta de músicas e cada playlist; "+ Nova
                playlist" cria outra.
[b]Ferramentas[/b]    extrair CD, copiar disco, converter DVD, programas.
[b]Configurações[/b]  paletas de cores (fundo, bordas, texto, destaque).
Enquanto uma tarefa roda, o progresso aparece embaixo e você pode navegar,
mas só uma tarefa roda por vez.

[b]Ouvir[/b]
Álbuns tocam sempre na ordem: escolha a faixa de onde começar (Enter) ou ouça
uma faixa avulsa (s). O modo aleatório existe só nas playlists.
A ficha técnica vem do MusicBrainz e aparece quando há créditos ou gravadora.
Aberto pelo atalho ROKUON (ou pelo comando rokuon), o programa abre numa janela e as
capas aparecem como imagens, na proporção do disco: quadradas para CD e vinil, em pé
para DVD. Rodando num terminal (disco), a capa é desenhada com blocos.
c (ou clicar na capa) abre a imagem inteira no visualizador. Sem capa, clique na caixa
vazia para escolher uma imagem; C troca a capa. A do álbum vai para a pasta dele.

[b]Qual formato escolher?[/b]
[b]FLAC[/b]  Áudio do CD sem perda. Cerca de 250 a 350 MB por disco.
[b]ISO[/b]   Cópia exata do disco, com menus e extras. 4 a 8 GB num DVD.
[b]MKV sem perda[/b]  Só os títulos que você quiser, sem recomprimir. Rápido.
[b]MKV menor[/b]  Recomprime em H.265. Demora mais e perde um pouco de qualidade.

[b]Dica[/b]  Para DVD, faça a ISO primeiro e converta a partir dela: o drive lê
o disco uma vez só, e dá para refazer a conversão sem ele.

[b]Tela de reprodução[/b]
Ao tocar algo, abre uma tela só com a capa, a faixa, o tempo e as barras do áudio.
Esc volta para onde você estava; t (ou clicar na faixa tocando, embaixo) abre de novo.

[b]Arrumar a tela[/b]
Arraste as divisórias para mudar a largura do menu, da lista de álbuns e da capa;
arrastar até o fim (ou clique duplo na divisória) recolhe o painel.
F2  menu lateral     F3  lista de álbuns     F4  capa       Esc  traz o menu de volta

[b]Teclas do tocador[/b]
p  toca / pausa         \\[ ]  faixa anterior / próxima      ← →  volta / avança 10 s
x  para                 a    aleatório (só em playlist)

[b]Nas listas de faixas[/b]
Enter  toca a partir daqui     s  só esta faixa     +  (tecla ou clique no + da
linha) põe a faixa numa playlist, existente ou nova
c  abre a capa    C  troca a capa    Del  tira da playlist    Alt+↑ ↓  muda a ordem

[b]Outras teclas[/b]
Tab / Shift+Tab  muda de campo      ↑ ↓  anda no menu e nas listas
Espaço  marca ou desmarca           Enter  aciona o botão
F5  relê o disco e a pasta   F8  ejeta      Esc  volta
F9  cancela a tarefa                Ctrl+Q  sai
"""


def roda_json(*args):
    """Roda o disco e devolve (último evento útil, mensagem de erro)."""
    r = subprocess.run([DISCO, *args], env=AMBIENTE, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True)
    ev, erro = {}, ""
    for linha in r.stdout.splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if d.get("ev") == "erro":
            erro = d["texto"]
        elif d.get("ev") != "msg":
            ev = d
    if not ev and not erro:
        erro = (r.stderr.strip().splitlines() or ["sem resposta"])[-1]
    return ev, erro


def gb(n):
    return f"{n/1e9:.2f} GB" if n >= 1e9 else f"{n/1e6:.0f} MB"


def tempo(seg):
    if seg is None:
        return "calculando"
    seg = int(seg)
    if seg >= 3600:
        return f"{seg//3600}h{seg%3600//60:02d}"
    return f"{seg//60}:{seg%60:02d}"


def razao_celula():
    """Altura / largura de uma célula do terminal, em pixels (o VTE informa no TIOCGWINSZ)."""
    try:
        linhas, cols, px_l, px_a = struct.unpack(
            "HHHH", fcntl.ioctl(sys.__stdout__.fileno(), termios.TIOCGWINSZ, b"\0" * 8))
        if linhas and cols and px_l and px_a:
            return (px_a / linhas) / (px_l / cols)
    except (OSError, ValueError, AttributeError):
        pass
    return 2.0


# ---------- cores ----------

def le_config():
    try:
        cfg = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        cfg = {}
    if "cores" not in cfg:  # primeira vez, ou configuração da versão 0.3
        _, _, fundo, borda, texto, destaque = PALETAS[0]
        fundo = ANTIGOS.get(cfg.pop("fundo", None), fundo)
        borda = ANTIGOS.get(cfg.pop("borda", None), borda)
        if Color.parse(fundo).brightness > 0.5:
            texto = "#1e1e1e"
        cfg["cores"] = {"fundo": fundo, "borda": borda, "texto": texto, "destaque": destaque}
        cfg.setdefault("paleta", "padrao" if (fundo, borda) == PALETAS[0][2:4] else "")
    return cfg


def grava_config(cfg):
    try:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, indent=1))
    except OSError:
        pass


def tema(cores):
    """Tema do Textual com fundo, borda, texto e destaque escolhidos, tudo em cores sólidas."""
    fundo, borda = Color.parse(cores["fundo"]), Color.parse(cores["borda"])
    texto, destaque = Color.parse(cores["texto"]), Color.parse(cores["destaque"])
    claro = fundo.brightness > 0.5
    mexe = fundo.darken if claro else fundo.lighten
    nome = "rokuon-" + "".join(c.hex[1:] for c in (fundo, borda, texto, destaque))
    return Theme(
        name=nome.lower(), primary=destaque.hex, secondary=destaque.darken(0.15).hex,
        accent="#ffa62b", warning="#ffa62b", error="#ba3c5b", success="#4ebf71",
        foreground=texto.hex, background=fundo.hex,
        surface=mexe(0.04).hex, panel=mexe(0.08).hex, dark=not claro,
        variables={"borda": borda.hex, "borda-suave": borda.blend(fundo, 0.55).hex},
    )


# ---------- playlists: arquivos .m3u8 comuns, legíveis por outros tocadores ----------

def nomes_playlists():
    return sorted((p.stem for p in PLAYLISTS.glob("*.m3u8")), key=str.casefold)


def le_m3u(nome):
    try:
        linhas = (PLAYLISTS / f"{nome}.m3u8").read_text(errors="replace").splitlines()
    except OSError:
        return []
    saida = []
    for linha in linhas:
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if linha.startswith("file://"):
            linha = urllib.parse.unquote(urllib.parse.urlparse(linha).path)
        saida.append(str(PLAYLISTS / linha) if not linha.startswith("/") else linha)
    return saida


def grava_m3u(nome, faixas):
    PLAYLISTS.mkdir(parents=True, exist_ok=True)
    linhas = ["#EXTM3U"]
    for f in faixas:
        nome_faixa = f"{f['artista']} - {f['titulo']}" if f.get("artista") else f["titulo"]
        linhas += [f"#EXTINF:{int(f.get('dur') or 0)},{nome_faixa}", f["arq"]]
    parcial = PLAYLISTS / f".{nome}.m3u8.part"
    parcial.write_text("\n".join(linhas) + "\n")
    parcial.rename(PLAYLISTS / f"{nome}.m3u8")


class Fila:
    """O que está tocando. Álbum e faixa avulsa seguem a ordem; só playlist embaralha."""

    def __init__(self, faixas, modo, inicio=0, aleatorio=False, nome=""):
        self.faixas, self.modo, self.nome = faixas, modo, nome
        self.ordem, self.pos, self.aleatorio = list(range(len(faixas))), inicio, False
        if aleatorio and modo == "playlist":
            resto = [i for i in self.ordem if i != inicio]
            random.shuffle(resto)
            self.ordem, self.pos, self.aleatorio = [inicio] + resto, 0, True

    def atual(self):
        return self.faixas[self.ordem[self.pos]]

    def proxima(self):
        return self.faixas[self.ordem[self.pos + 1]] if self.pos + 1 < len(self.ordem) else None

    def alterna_aleatorio(self):
        agora = self.ordem[self.pos]
        if self.aleatorio:  # volta à ordem da playlist, seguindo da faixa atual
            self.ordem, self.pos = list(range(len(self.faixas))), agora
        else:  # embaralha só o que ainda não tocou
            resto = self.ordem[self.pos + 1:]
            random.shuffle(resto)
            self.ordem = self.ordem[:self.pos + 1] + resto
        self.aleatorio = not self.aleatorio


# ---------- widgets ----------

class Menu(OptionList):
    """Menu lateral em grupos que abrem e fecham. Só um grupo fica aberto por vez."""
    BINDINGS = [
        Binding("enter", "select", "Abrir", show=False),
        Binding("right", "direita", show=False),
        Binding("left", "esquerda", show=False),
    ]

    def __init__(self, **kw):
        super().__init__(**kw)
        self.aberto, self.ids, self.apagados, self.playlists = "biblioteca", [], {"disco"}, []

    def grupo_de(self, pagina):
        if pagina.startswith("pl:") or pagina in ("nova_pl", "playlists"):
            return "biblioteca"
        return next((g for g, _, itens in GRUPOS if any(p == pagina for p, _, _ in itens)), None)

    def itens(self, g, itens):
        """Itens de um grupo; a Biblioteca ganha uma linha por playlist e a de criar uma nova."""
        saida = [(pid, icone, f"[dim]{rotulo}[/]" if pid in self.apagados else rotulo)
                 for pid, icone, rotulo in itens]
        if g == "biblioteca":
            for nome in self.playlists:
                curto = nome if cell_len(nome) <= 15 else set_cell_size(nome, 14) + "…"
                saida.append((f"pl:{nome}", "≡", escape(curto)))
            saida.append(("nova_pl", "+", "[dim]Nova playlist[/]"))
        return saida

    def monta(self, foco=None):
        if foco is None and self.highlighted is not None and self.highlighted < len(self.ids):
            foco = self.ids[self.highlighted]
        self.clear_options()
        self.ids = []
        for g, nome, itens in GRUPOS:
            seta = "▾" if g == self.aberto else "▸"
            self.add_option(f"[b]{seta} {nome}[/b]")
            self.ids.append(f"g:{g}")
            if g == self.aberto:
                for pid, icone, texto in self.itens(g, itens):
                    self.add_option(f"  {icone}  {texto}")
                    self.ids.append(pid)
        for pid, icone, rotulo in SOLTOS:
            self.add_option(f"[b]{icone}[/b] {rotulo}")
            self.ids.append(pid)
        if foco not in self.ids and foco and not foco.startswith("g:"):
            foco = f"g:{self.grupo_de(foco)}"
        self.highlighted = self.ids.index(foco) if foco in self.ids else 0

    def atual(self):
        k = self.highlighted
        return self.ids[k] if k is not None and k < len(self.ids) else None

    def alterna(self, g, abre=None):
        abre = (self.aberto != g) if abre is None else abre
        self.aberto = g if abre else None
        self.monta(f"g:{g}")

    def action_direita(self):
        i = self.atual()
        if i and i.startswith("g:"):
            self.alterna(i[2:], True)
        elif i:
            self.app.entra_pagina(i)

    def action_esquerda(self):
        i = self.atual()
        if i and i.startswith("g:"):
            self.alterna(i[2:], False)
        elif i and self.grupo_de(i):
            self.highlighted = self.ids.index(f"g:{self.grupo_de(i)}")


class Capa(Static):
    """Caixa da capa. No terminal, a imagem é desenhada com blocos; na janela do ROKUON a
    caixa fica lisa e a janela põe a imagem de verdade por cima. `alvo` é o álbum ou DVD."""
    alvo = None

    def mostra(self, celulas):
        self.set_class(not celulas, "vazia")
        if not celulas:
            self.update("[dim]sem capa\n\nclique para\nescolher uma imagem[/]")
            return
        t = Text(no_wrap=True)
        for n, linha in enumerate(celulas):
            if n:
                t.append("\n")
            for car, frente, fundo in linha:
                t.append(car, style=f"#{frente} on #{fundo}")
        self.update(t)

    def lisa(self):
        self.set_class(False, "vazia")
        self.update("")

    def on_click(self):
        if self.alvo and self.alvo.get("capa"):
            self.app.ver_capa(self.alvo)
        else:
            self.app.escolhe_capa(self.alvo)


class Divisor(Widget):
    """Divisória entre dois painéis: arrastar muda a largura; clique duplo recolhe ou abre.
    `alvo` é "menu", "lista" ou "capa". Sem `linha`, só aparece com o mouse em cima."""

    def __init__(self, alvo, linha=False, **kw):
        super().__init__(**kw)
        self.alvo, self.linha = alvo, linha
        self.arrastando, self.em_cima = False, False

    def render(self):
        car = "┃" if (self.arrastando or self.em_cima) else ("│" if self.linha else " ")
        return Text("\n".join([car] * max(self.size.height, 1)))

    def _marca(self):
        self.set_class(self.arrastando or self.em_cima, "ativo")
        self.refresh()

    def on_enter(self, _):
        self.em_cima = True
        self._marca()

    def on_leave(self, _):
        self.em_cima = False
        self._marca()

    def on_click(self, e):
        e.stop()
        if getattr(e, "chain", 1) == 2:  # clique duplo
            self.app.alterna_painel(self.alvo)

    def on_mouse_down(self, e):
        e.stop()
        self.arrastando = True
        self.capture_mouse()
        self._marca()

    def on_mouse_move(self, e):
        if self.arrastando:
            self.app.arrasta(self, e.screen_x)

    def on_mouse_up(self, e):
        if self.arrastando:
            self.arrastando = False
            self.release_mouse()
            self._marca()
            self.app.salva_layout()


class Espectro(Widget):
    """Barras do áudio que está tocando. O motor mede as frequências; aqui só se desenha,
    com as barras caindo devagar (e descendo até o chão quando a música pausa)."""
    BLOCOS = " ▁▂▃▄▅▆▇█"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.niveis, self.ultimo = [], 0.0

    def on_mount(self):
        self.set_interval(0.1, self._cai)

    def recebe(self, v):
        if len(v) != len(self.niveis):
            self.niveis = [0.0] * len(v)
        self.niveis = [x if x > n else max(x, n - 0.08) for x, n in zip(v, self.niveis)]
        self.ultimo = time.monotonic()
        self.refresh()

    def _cai(self):
        if any(self.niveis) and time.monotonic() - self.ultimo > 0.2:
            self.niveis = [max(0.0, n - 0.1) for n in self.niveis]
            self.refresh()

    def render(self):
        larg, alt = self.size
        n = max(1, (larg + 1) // 2)  # uma coluna por barra e uma de folga
        src = self.niveis or [0.0]
        L = len(src)
        vals = [max(src[int(k * L / n):max(int(k * L / n) + 1, int((k + 1) * L / n))]) for k in range(n)]
        linhas = []
        for r in range(alt):
            base = (alt - 1 - r) * 8
            chao = r == alt - 1
            linhas.append(" ".join(self.BLOCOS[max(1 if chao else 0, min(8, round(v * alt * 8) - base))]
                                   for v in vals))
        return Text("\n".join(linhas))


class BarraTocando(Horizontal):
    """A faixa tocando, embaixo. Clique abre a tela de reprodução."""

    def on_click(self):
        self.app.abre_tela_tocando()


class TelaTocando(Screen):
    """Tela de reprodução limpa: capa grande, a faixa, o tempo, as barras do áudio e o que vem."""
    BINDINGS = [
        Binding("escape", "volta", "Voltar"),
        Binding("p", "app.pausa", "Toca/pausa"),
        Binding("left_square_bracket", "app.anterior", "Anterior"),
        Binding("right_square_bracket", "app.proxima", "Próxima"),
        Binding("x", "app.parar", "Parar"),
        Binding("left", "app.busca(-10)", "Volta 10 s", show=False),
        Binding("right", "app.busca(10)", "Avança 10 s", show=False),
        Binding("a", "app.aleatorio", "Aleatório", show=False),
        Binding("f5", "app.reler", "Reler", show=False),
        Binding("f8", "app.ejetar", "Ejetar", show=False),
        Binding("f9", "app.cancelar", "Cancelar tarefa", show=False),
    ]

    def __init__(self):
        super().__init__()
        self.tam, self.faixa = None, None

    def compose(self) -> ComposeResult:
        with Horizontal(id="np"):
            yield Capa(id="np_capa", classes="capa")
            with Vertical(id="np_lado"):
                yield Static(id="np_titulo", classes="titulo")
                yield Static(id="np_artista")
                yield Static(id="np_album", classes="nota")
                with Horizontal(id="np_linha"):
                    yield Label(id="np_seg", classes="nota")
                    yield ProgressBar(total=100, show_percentage=False, show_eta=False, id="np_prog")
                    yield Label(id="np_dur", classes="nota")
                yield Espectro(id="np_esp")
                yield Static(id="np_seguir", classes="nota")
        yield Footer()

    def on_mount(self):
        self.ajusta()
        self.app.atualiza_tela(tudo=True)
        self.app.liga_espectro(True)

    def on_resize(self):
        self.ajusta()

    def ajusta(self):
        """Capa do maior tamanho que cabe (até metade da largura); o resto para o texto e as barras."""
        W, H = self.app.size
        razao = self.app.razao or razao_celula()
        linhas = max(6, min(H - 6, 40))
        cols = round(linhas * razao)
        if cols > W * 0.5:
            cols = int(W * 0.5)
            linhas = max(6, round(cols / razao))
        lado = max(24, min(72, W - cols - 12))
        self.query_one("#np").styles.height = linhas
        self.query_one("#np_lado").styles.width = lado
        self.query_one("#np_esp").styles.height = max(3, min(12, linhas - 12))
        self.tam = (cols, linhas)
        self.call_after_refresh(self.app.atualiza_tela, True)  # capa e "a seguir" na largura nova

    def action_volta(self):
        self.app.fecha_tela_tocando()


class Ponte:
    """Conversa com a janela do ROKUON (janela.py) por um socket Unix, em JSON por linha."""

    def __init__(self, caminho, ao_receber):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(caminho)
        threading.Thread(target=self._le, args=(ao_receber,), daemon=True).start()

    def manda(self, **d):
        try:
            self.s.sendall((json.dumps(d) + "\n").encode())
        except OSError:
            pass

    def _le(self, ao_receber):
        buf = b""
        try:
            while bloco := self.s.recv(65536):
                buf += bloco
                *linhas, buf = buf.split(b"\n")
                for linha in linhas:
                    ao_receber(json.loads(linha))
        except Exception:  # a interface fechou ou a janela sumiu
            pass


def visivel(w):
    """O widget e todos os que o contêm estão à mostra (o ContentSwitcher esconde páginas)."""
    while w is not None and not isinstance(w, Screen):
        if not w.display:
            return False
        w = w.parent
    return True


class Lista(OptionList):
    """Lista de álbuns ou playlists: Enter entra nas faixas."""
    BINDINGS = [Binding("enter", "select", "Abrir")]


class FaixasAlbum(OptionList):
    BINDINGS = [
        Binding("enter", "select", "Tocar daqui"),
        Binding("s", "so_esta", "Só esta"),
        Binding("plus", "adiciona", "+ Playlist"),
        Binding("c", "capa", "Capa"),
        Binding("C", "troca_capa", "Trocar capa", show=False),
        Binding("escape", "volta", "Voltar"),
    ]

    col_mais = None  # coluna do "+" nas linhas (None: sem "+", como nas faixas do CD)

    async def _on_click(self, event):
        """Clique no "+" de uma linha abre a escolha de playlist; no resto, toca como sempre."""
        k = event.style.meta.get("option")
        x = event.x + self.scroll_offset.x
        if k is not None and self.col_mais is not None and abs(x - self.col_mais) <= 1:
            event.prevent_default()  # o Textual também chamaria o _on_click do OptionList (tocar)
            event.stop()
            self.highlighted = k
            self.app.adiciona_faixa(self, k)

    def action_so_esta(self):
        self.app.toca_avulsa(self, self.highlighted)

    def action_adiciona(self):
        self.app.adiciona_faixa(self, self.highlighted)

    def action_capa(self):
        if isinstance(self.parent, PainelAlbum) and self.parent.album:
            self.app.ver_capa(self.parent.album)

    def action_troca_capa(self):
        if isinstance(self.parent, PainelAlbum) and self.parent.album:
            self.app.escolhe_capa(self.parent.album)

    def action_volta(self):
        self.app.volta_lista(self)


class FaixasPlaylist(FaixasAlbum):
    BINDINGS = [
        Binding("c", "capa", "Capa", show=False),
        Binding("C", "troca_capa", "Trocar capa", show=False),
        Binding("delete", "tira", "Tirar"),
        Binding("alt+up", "move(-1)", "Subir", show=False),
        Binding("alt+down", "move(1)", "Descer", show=False),
    ]

    def action_tira(self):
        self.app.tira_da_playlist(self.highlighted)

    def action_move(self, passo):
        self.app.move_na_playlist(self.highlighted, passo)


class PainelAlbum(Vertical):
    """Capa, dados, botões e faixas de um álbum. Serve à biblioteca e ao CD no drive.
    Estreito: capa ao lado dos dados e faixas embaixo. Largo (classe .largo): capa e
    dados numa coluna, faixas à direita."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.album, self.tam_capa = None, None

    def compose(self) -> ComposeResult:
        with Container(classes="esq"):
            yield Capa(classes="capa")
            with Vertical(classes="info"):
                yield Static(classes="titulo nome")
                yield Static(classes="artista")
                yield Static(classes="nota meta")
                yield Static(classes="nota selo")
                with Horizontal(classes="acoes"):
                    yield Button("Tocar", variant="primary", classes="b_tocar")
                    yield Button("Ficha técnica", classes="b_ficha")
                    yield Button("+ Playlist", classes="b_pl")
        yield Divisor("capa", classes="div_capa")
        yield FaixasAlbum(classes="lista faixas")

    @on(Button.Pressed, ".b_tocar")
    def _tocar(self, e):
        e.stop()
        self.app.toca_album(self)

    @on(Button.Pressed, ".b_ficha")
    def _ficha(self, e):
        e.stop()
        self.app.abre_ficha(self)

    @on(Button.Pressed, ".b_pl")
    def _playlist(self, e):
        e.stop()
        self.app.adiciona_album(self)

    @on(OptionList.OptionSelected, ".faixas")
    def _daqui(self, e):
        e.stop()
        self.app.toca_album_daqui(self, e.option_index)


class Confirma(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "dismiss(False)", "Voltar")]

    def __init__(self, texto, sim, nao="Voltar"):
        super().__init__()
        self.texto, self.sim, self.nao = texto, sim, nao

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa"):
            yield Static(self.texto)
            with Horizontal(classes="botoes"):
                yield Button(self.nao, id="nao")
                yield Button(self.sim, variant="error", id="sim")

    @on(Button.Pressed)
    def resposta(self, e):
        self.dismiss(e.button.id == "sim")


class PedeNome(ModalScreen):
    BINDINGS = [Binding("escape", "dismiss(None)", "Voltar")]

    def __init__(self, texto, valor=""):
        super().__init__()
        self.texto, self.valor = texto, valor

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa", classes="neutra"):
            yield Static(self.texto)
            yield Input(self.valor, id="nome_novo")
            with Horizontal(classes="botoes"):
                yield Button("Voltar", id="nao")
                yield Button("OK", variant="primary", id="sim")

    def on_mount(self):
        self.query_one(Input).focus()

    @on(Input.Submitted)
    @on(Button.Pressed, "#sim")
    def ok(self):
        self.dismiss(self.query_one(Input).value.strip() or None)

    @on(Button.Pressed, "#nao")
    def volta(self):
        self.dismiss(None)


class EscolhaPlaylist(Vertical):
    """Menu flutuante do +: playlists existentes, "Nova playlist" e um campo para o nome.
    Abre ao lado do + sem cobrir a janela; Esc ou clicar fora fecha."""
    BINDINGS = [Binding("escape", "fecha", "Fechar")]

    def compose(self) -> ComposeResult:
        yield Static(id="escolha_titulo", classes="nota")
        yield OptionList(id="escolha_lista", classes="lista")
        yield Input(id="escolha_nome", placeholder="nome da nova playlist")

    def action_fecha(self):
        self.app.fecha_escolha()

    def on_descendant_blur(self):
        self.call_after_refresh(self._ainda_aqui)

    def _ainda_aqui(self):
        f = self.app.focused
        while f is not None and f is not self:
            f = f.parent
        if f is None and self.display:  # o foco saiu (clique fora, Tab...)
            self.app.fecha_escolha(devolve_foco=False)

    @on(OptionList.OptionSelected, "#escolha_lista")
    def _escolheu(self, e):
        e.stop()
        self.app.escolheu_playlist(e.option_index)

    @on(Input.Submitted, "#escolha_nome")
    def _nomeou(self, e):
        e.stop()
        self.app.cria_e_poe(e.value)


class Ficha(ModalScreen):
    BINDINGS = [Binding("escape", "dismiss", "Fechar")]

    def __init__(self, texto):
        super().__init__()
        self.texto = texto

    def compose(self) -> ComposeResult:
        with Vertical(id="ficha"):
            with VerticalScroll(id="ficha_texto"):
                yield Static(self.texto)
            yield Static("[dim]Fonte: MusicBrainz   Esc fecha[/]")

    def on_mount(self):
        self.query_one("#ficha_texto").focus()


def texto_ficha(f):
    def linhas(pares):
        return [f"[dim]{escape(p).ljust(19)}[/]{escape(v)}" for p, v in pares]
    t = ["[b]Ficha técnica[/b]", f"{escape(f.get('titulo', ''))}  [dim]{escape(f.get('artista', ''))}[/]", ""]
    t += linhas(f.get("dados", []))
    if f.get("geral"):
        t += ["", "[b]Em todas as faixas[/b]"] + linhas(f["geral"])
    if f.get("faixas"):
        t += ["", "[b]Faixa a faixa[/b]"]
        for x in f["faixas"]:
            t += [f"{x['n']}  {escape(x['titulo'])}"] + ["    " + l for l in linhas(x["creditos"])]
    return "\n".join(t)


class Discos(App):
    TITLE = "録音 ROKUON"  # rokuon: gravação
    SUB_TITLE = ""
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("p", "pausa", "Toca/pausa"),
        Binding("left_square_bracket", "anterior", "Anterior", show=False),
        Binding("right_square_bracket", "proxima", "Próxima", show=False),
        Binding("left", "busca(-10)", "Volta 10 s", show=False),
        Binding("right", "busca(10)", "Avança 10 s", show=False),
        Binding("x", "parar", "Parar", show=False),
        Binding("a", "aleatorio", "Aleatório", show=False),
        Binding("f5", "reler", "Reler"),
        Binding("f8", "ejetar", "Ejetar"),
        Binding("f9", "cancelar", "Cancelar tarefa"),
        Binding("escape", "menu", "Menu"),
        Binding("t", "tela_tocando", "Tocando", show=False),
        Binding("f2", "painel('menu')", "Menu lateral", show=False),
        Binding("f3", "painel('lista')", "Lista de álbuns", show=False),
        Binding("f4", "painel('capa')", "Capa", show=False),
        Binding("ctrl+q", "sair", "Sair", priority=True),
    ]
    CSS = """
    Screen { background: $background; layers: base flutuante; }
    ModalScreen { background: $background 60%; }  /* diálogos deixam o app à vista, escurecido */
    #drive { height: 3; padding: 0 2; border: round $borda; display: none; }
    #drive.ativa { display: block; }
    Divisor { width: 1; height: 1fr; color: $borda-suave; }
    Divisor.ativo { color: $borda; }
    .aviso { color: $warning; margin-bottom: 1; }
    #meio { height: 1fr; }
    #menu { width: 24; height: 1fr; border: round $borda-suave; background: $background; padding: 0; }
    #menu:focus { border: round $borda; }
    #paginas { width: 1fr; height: 1fr; border: round $borda-suave; }
    .pagina { padding: 0 2; height: 100%; }
    .explica { color: $text-muted; margin-bottom: 1; }
    HeaderIcon { display: none; }
    .linha { height: 1; }
    .linha > Label { width: 10; }
    .linha > Input, .linha > Select { width: 1fr; }
    .opcao { height: 1; }
    .nota { color: $text-muted; }
    .compacto { border: none; }
    Input.compacto { height: 1; padding: 0 1; }
    Select.compacto > SelectCurrent { border: none; padding: 0 1; }
    Checkbox { padding: 0; margin: 0; }
    Checkbox > .toggle--button, SelectionList > .selection-list--button,
    SelectionList > .selection-list--button-highlighted { color: $panel; background: $panel; }
    Checkbox.-on > .toggle--button, SelectionList > .selection-list--button-selected,
    SelectionList > .selection-list--button-selected-highlighted { color: $success; background: $panel; text-style: bold; }
    .botoes { height: 3; margin-top: 1; }
    .botoes Button { margin-right: 2; }
    SelectionList { height: auto; min-height: 3; margin-top: 1; }
    RadioSet { width: 100%; margin-top: 1; }
    #tarefa { height: auto; max-height: 11; border: round $success; padding: 0 1; display: none; }
    #tarefa.ativa { display: block; }
    #topo { height: 1; }
    #nome_tarefa { width: 1fr; }
    #resta { width: auto; color: $text-muted; }
    .barra { height: 1; }
    .barra Label { width: 8; }
    .barra ProgressBar { width: 1fr; }
    .barra Bar { width: 1fr; }
    #log { height: 4; }
    Confirma, PedeNome, Ficha { align: center middle; }
    #caixa { width: 60; max-width: 90%; height: auto; padding: 1 2; background: $surface; border: thick $error; }
    #caixa.neutra { border: round $borda; }
    #nome_novo { margin-top: 1; }
    #escolha { layer: flutuante; position: absolute; width: 34; height: auto; display: none;
               background: $surface; border: round $borda; padding: 0 1; }
    #escolha_lista { height: auto; max-height: 12; }
    #escolha_nome { display: none; height: 1; border: none; padding: 0 1; margin-top: 1; }

    .lista { border: none; background: $background; padding: 0; scrollbar-size-vertical: 1; }
    .lista:focus { border: none; }
    .corpo { height: 1fr; }
    .lado { width: 30; height: 1fr; padding-right: 1; }
    .lado > .lista { height: 1fr; }
    .detalhe { width: 1fr; height: 1fr; padding-left: 2; }
    .detalhe > .lista { height: 1fr; margin-top: 1; }
    .sem_lado { padding-left: 0; }
    .titulo { text-style: bold; }
    .acoes { height: 1; margin-top: 1; }
    .acoes Button { height: 1; min-width: 0; width: auto; border: none; padding: 0 1; margin-right: 2; }
    .topo_lado { margin: 0 0 1 0; }

    PainelAlbum { height: 1fr; }
    PainelAlbum > .esq { layout: horizontal; height: auto; }
    PainelAlbum .info { width: 1fr; height: auto; }
    PainelAlbum .capa { width: 24; height: 12; margin-right: 2; }
    PainelAlbum > .faixas { height: 1fr; margin-top: 1; }
    PainelAlbum.largo { layout: horizontal; }
    PainelAlbum.largo > .esq { layout: vertical; width: auto; height: 1fr; }
    PainelAlbum .div_capa { display: none; }
    PainelAlbum.largo .div_capa { display: block; margin: 0 1; }
    PainelAlbum.largo .capa { margin-right: 0; }
    PainelAlbum.largo .info { margin-top: 1; }
    PainelAlbum.largo > .faixas { width: 1fr; margin-top: 0; }
    .capa.vazia { border: round $borda-suave; content-align: center middle; text-align: center; }
    #painel_bib { padding-left: 2; }

    #disco_sw { height: 1fr; }
    #disco_nada { padding: 1 0; }
    #disco_dvd { height: 1fr; padding-top: 1; }
    #dvd_capa { margin-right: 3; }
    #dvd_info { width: 1fr; height: auto; }
    .dica { margin-top: 2; }
    #cores_corpo { height: 1fr; }
    .paleta { width: 22; height: 1fr; margin-right: 3; }
    .paleta.larga { width: 32; }
    .paleta > .lista { height: 1fr; margin-top: 1; }

    #tocando { height: 3; border: round $borda; padding: 0 1; display: none; }
    #tocando.ativa { display: block; }
    #np_texto { width: 1fr; height: 1; text-wrap: nowrap; text-overflow: ellipsis; }
    #np_barra { width: 30; margin: 0 2; }
    #np_barra Bar { width: 1fr; }
    #np_tempo { width: auto; color: $text-muted; }
    #ficha { width: 90; max-width: 95%; height: auto; max-height: 90%; padding: 1 2; background: $surface; border: round $borda; }
    #ficha_texto { height: auto; max-height: 75vh; margin-bottom: 1; }

    TelaTocando { background: $background; align: center middle; }
    #np { width: auto; height: 24; }
    #np_capa { margin-right: 6; }
    #np_lado { width: 60; height: 100%; align: left middle; }
    #np_artista { margin-top: 1; }
    #np_linha { height: 1; margin-top: 2; }
    #np_seg, #np_dur { width: auto; }
    #np_prog { width: 1fr; margin: 0 2; }
    #np_prog Bar { width: 1fr; }
    #np_esp { height: 8; margin-top: 2; color: $primary; }
    #np_seguir { margin-top: 2; height: auto; }
    """

    def __init__(self):
        super().__init__()
        self.cfg = le_config()
        self.aplica_cores(salva=False)
        self.info = {"tipo": "?"}
        self.edicoes, self.duracoes, self.discid = [], {}, None
        self.proc = None
        self.args_tarefa = []
        self.origens = {}
        self.ultimo_estado = None
        self.leitura = 0  # descarta respostas de um disco que já saiu
        # biblioteca e tocador
        self.biblioteca, self.indice, self.album_cd = [], {}, None
        self.biblioteca_lida = False
        self.motor, self.fila, self.n_toca = None, None, 0
        self.seg, self.dur, self.tocando = 0.0, 0.0, False
        self.capas, self.capa_pedida, self.n_capa = {}, {}, 0
        self.fichas, self.fichas_pedidas, self.trava_mb = {}, set(), threading.Lock()
        self.pl_nome, self.pl_faixas = None, []
        self.lado_w = 30
        self.lay = {**LAYOUT, **self.cfg.get("layout", {})}
        self.dvd, self.tam_dvd = None, None
        self.ponte, self.razao, self.pedidos, self._capa_enviada = None, None, {}, None

    def w(self, seletor, tipo=None):
        """Widget da tela principal, mesmo com uma janela (modal) aberta por cima.
        No Textual 2, App.query_one só procura na tela ativa."""
        tela = self.screen_stack[0]
        return tela.query_one(seletor, tipo) if tipo else tela.query_one(seletor)

    def paineis(self):
        return [self.w("#painel_bib", PainelAlbum), self.w("#painel_cd", PainelAlbum)]

    # ---------- montagem ----------

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("Procurando o drive...", id="drive")
        with Horizontal(id="meio"):
            yield Menu(id="menu")
            yield Divisor("menu", id="div_menu")
            with ContentSwitcher(initial="albuns", id="paginas"):
                with Vertical(id="disco", classes="pagina"):
                    with ContentSwitcher(initial="disco_nada", id="disco_sw"):
                        yield Static("Procurando o drive...", id="disco_nada")
                        yield PainelAlbum(id="painel_cd")
                        with Horizontal(id="disco_dvd"):
                            yield Capa(id="dvd_capa", classes="capa")
                            with Vertical(id="dvd_info"):
                                yield Static(id="dvd_titulo", classes="titulo")
                                yield Static(id="dvd_meta", classes="nota")
                                with Horizontal(classes="acoes"):
                                    yield Button("Assistir no VLC", variant="primary", id="b_dvd_ver")
                                    yield Button("Escolher capa", id="b_dvd_capa")
                                yield Static("Para copiar o DVD, use Ferramentas → Disco → ISO ou DVD → MKV.",
                                             classes="nota dica")
                with VerticalScroll(id="assistir", classes="pagina"):
                    yield Static("Abre uma ISO da pasta de vídeos numa janela do VLC. O disco no drive "
                                 "fica em Reproduzir → Disco no drive.", classes="explica")
                    with Horizontal(classes="linha"):
                        yield Label("Origem")
                        yield Select([], classes="compacto", prompt="nenhuma ISO na pasta de vídeos",
                                     id="t_origem")
                    with Horizontal(classes="botoes"):
                        yield Button("Assistir", variant="primary", id="b_tocar")
                with Horizontal(id="albuns", classes="pagina corpo"):
                    with Vertical(classes="lado"):
                        yield Lista(id="lista_albuns", classes="lista")
                    yield Divisor("lista", linha=True, id="div_lista")
                    yield PainelAlbum(id="painel_bib")
                with Vertical(id="playlists", classes="pagina"):
                    with Vertical(classes="detalhe sem_lado"):
                        yield Static(id="pl_titulo", classes="titulo")
                        yield Static(id="pl_meta", classes="nota")
                        with Horizontal(classes="acoes"):
                            yield Button("Tocar", variant="primary", id="b_pl_tocar")
                            yield Button("Aleatório", id="b_pl_aleatorio")
                            yield Button("Renomear", id="b_pl_renomear")
                            yield Button("Apagar", id="b_pl_apagar")
                        yield FaixasPlaylist(id="pl_faixas", classes="lista")
                with VerticalScroll(id="cd", classes="pagina"):
                    yield Static(id="c_drive", classes="aviso")
                    yield Static("Extrai as faixas em FLAC, sem perda, com capa e tags do MusicBrainz. "
                                 "Cada faixa é conferida contra o índice do CD. Se parar no meio, "
                                 "rode de novo: o que já existe é pulado.", classes="explica")
                    with Horizontal(classes="linha"):
                        yield Label("Edição")
                        yield Select([], classes="compacto", prompt="coloque um CD de áudio", id="c_edicao")
                    with Horizontal(classes="linha"):
                        yield Label("Artista")
                        yield Input(classes="compacto", id="c_artista")
                    with Horizontal(classes="linha"):
                        yield Label("Álbum")
                        yield Input(classes="compacto", id="c_album")
                    yield Checkbox("Ejetar no fim", id="c_ejetar", classes="compacto")
                    with Horizontal(classes="botoes"):
                        yield Button("Extrair", variant="primary", id="b_cd", disabled=True)
                        yield Button("Todas / nenhuma", id="b_todas")
                    yield SelectionList(id="c_faixas")
                with VerticalScroll(id="iso", classes="pagina"):
                    yield Static(id="i_drive", classes="aviso")
                    yield Static("Cópia exata do disco num arquivo .iso, com menus e extras. Neste drive "
                                 "um DVD cheio leva cerca de meia hora. O tamanho é conferido no fim.",
                                 classes="explica")
                    with Horizontal(classes="linha"):
                        yield Label("Nome")
                        yield Input(classes="compacto", id="i_nome", placeholder="coloque um DVD ou disco de dados")
                    yield Checkbox("Modo resgate, para disco riscado: insiste nos setores ruins e retoma",
                                   id="i_resgate", classes="compacto")
                    yield Checkbox("Ejetar no fim", id="i_ejetar", classes="compacto")
                    yield Static(id="i_espaco", classes="nota")
                    with Horizontal(classes="botoes"):
                        yield Button("Criar ISO", variant="primary", id="b_iso", disabled=True)
                with VerticalScroll(id="mkv", classes="pagina"):
                    yield Static("Converte o DVD ou uma ISO. Sem perda: mantém vídeo, áudios, legendas e "
                                 "capítulos dos títulos marcados. Menor: recomprime só o filme principal.",
                                 classes="explica")
                    with Horizontal(classes="linha"):
                        yield Label("Origem")
                        yield Select([], classes="compacto", prompt="nenhum DVD ou ISO", id="k_origem")
                    with RadioSet(id="k_modo", classes="compacto"):
                        yield RadioButton("Sem perda (MakeMKV)", value=True, id="k_semperda")
                        yield RadioButton("Menor, H.265 (HandBrake)", id="k_menor")
                    with Horizontal(classes="botoes"):
                        yield Button("Converter", variant="primary", id="b_mkv", disabled=True)
                        yield Button("Ler títulos", id="b_titulos")
                    yield Static("Escolha a origem e leia os títulos.", id="k_aviso", classes="nota")
                    yield SelectionList(id="k_titulos")
                with VerticalScroll(id="deps", classes="pagina"):
                    yield Static("Programas usados por cada tarefa. Para instalar um que falta, saia e "
                                 "rode o comando indicado no terminal.", classes="explica")
                    yield Static(id="d_lista")
                    with Horizontal(classes="botoes"):
                        yield Button("Verificar de novo", id="b_deps")
                with Vertical(id="cores", classes="pagina"):
                    yield Static("Escolha uma paleta pronta (fundo, bordas, texto e destaque) ou ajuste "
                                 "cada parte ao lado. Tudo em cores sólidas; muda na hora e fica salvo.",
                                 classes="explica")
                    with Horizontal(id="cores_corpo"):
                        with Vertical(classes="paleta larga"):
                            yield Label("Paletas", classes="titulo")
                            yield OptionList(id="cores_paleta", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label("Bordas", classes="titulo")
                            yield OptionList(id="cores_borda", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label("Fundo", classes="titulo")
                            yield OptionList(id="cores_fundo", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label("Texto", classes="titulo")
                            yield OptionList(id="cores_texto", classes="lista")
                with VerticalScroll(id="ajuda", classes="pagina"):
                    yield Static(AJUDA)
        with BarraTocando(id="tocando"):
            yield Label("", id="np_texto")
            yield ProgressBar(total=100, show_percentage=False, show_eta=False, id="np_barra")
            yield Label("", id="np_tempo")
        with Vertical(id="tarefa"):
            with Horizontal(id="topo"):
                yield Label("", id="nome_tarefa")
                yield Label("", id="resta")
            with Horizontal(classes="barra"):
                yield Label("Total")
                yield ProgressBar(total=100, show_eta=False, id="p_total")
            with Horizontal(classes="barra", id="linha_item"):
                yield Label("Etapa")
                yield ProgressBar(total=100, show_eta=False, id="p_item")
            yield RichLog(id="log", wrap=True, markup=True, max_lines=200)
        yield Footer()
        yield EscolhaPlaylist(id="escolha")

    def on_mount(self):
        if os.environ.get("ROKUON_JANELA"):
            try:
                self.ponte = Ponte(os.environ["ROKUON_JANELA"],
                                   lambda d: self.call_from_thread(self.msg_janela, d))
                self.set_interval(0.15, self.sincroniza_capa)
            except OSError:
                self.ponte = None
        try:  # título da aba do terminal (na janela própria, o GTK já cuida disso)
            self._driver.write(f"\x1b]2;{self.TITLE}\x07")
        except Exception:
            pass
        menu = self.w("#menu", Menu)
        menu.monta("albuns")
        menu.focus()
        self.videos = disco.pasta_xdg("VIDEOS")
        self.musicas = disco.pasta_xdg("MUSIC")
        self.monta_cores()
        self.ajusta_layout()
        for p in self.paineis():
            self.mostra_album(p, None)
        self.mostra_playlists()
        self.atualiza_origens()
        self.le_deps()
        self.le_biblioteca()
        self.vigia()
        self.set_interval(3, self.vigia)

    def on_unmount(self):
        if self.motor and self.motor.poll() is None:
            self.motor.terminate()

    def on_resize(self):
        self.ajusta_layout()

    def ajusta_layout(self):
        """Distribui o espaço: menu e lista do tamanho escolhido (ou recolhidos), capa do tamanho
        certo para a fonte, painel largo ou não."""
        W, H = self.size
        lay = self.lay
        menu = self.w("#menu")
        menu.display = not lay["menu_oculto"]
        menu_w = 0 if lay["menu_oculto"] else max(16, min(lay["menu"], W // 3))
        if menu_w:
            menu.styles.width = menu_w
        self.lado_w = lay["lista"] or (30 if W >= 150 else 26 if W >= 110 else 22)
        lado = self.w("#albuns .lado")
        lado.display = not lay["lista_oculta"]
        lado.styles.width = self.lado_w
        base = W - menu_w - 1 - 2 - 4  # menu, divisória, borda das páginas, margem da página
        lista = 0 if lay["lista_oculta"] else self.lado_w
        self._larg_detalhe = base - lista - 3
        razao = self.razao or razao_celula()
        drive = 3 if self.w("#drive").has_class("ativa") else 0
        alt = H - 1 - drive - 1 - 2 - 3  # cabeçalho, drive, rodapé, bordas, tocador
        linhas = min(24, alt - 3)  # DVD: a caixa máxima é quadrada; a capa em pé ocupa a altura
        tam = (round(linhas * razao), linhas) if linhas >= 6 else None
        if tam != self.tam_dvd:
            self.tam_dvd = tam
            if self.dvd:
                self.mostra_capa(self.w("#dvd_capa", Capa), self.dvd, tam)
        for p in self.paineis():
            larg = base - (lista + 3 if p.id == "painel_bib" else 0)
            p._larg = larg
            largo = larg >= 100
            if largo and lay["capa"]:  # tamanho escolhido arrastando a divisória
                cols = int(lay["capa"] * larg)
                linhas = round(cols / razao)
                if linhas > alt - 9:
                    linhas = alt - 9
                    cols = round(linhas * razao)
            elif largo:
                linhas = min(22, alt - 9)
                cols = round(linhas * razao)
                if cols > larg * 0.45:
                    cols = int(larg * 0.45)
                    linhas = round(cols / razao)
            else:
                linhas = min(16, (alt - 6) // 2)
                cols = round(linhas * razao)
                if cols > larg - 30:
                    cols = larg - 30
                    linhas = round(cols / razao)
            tam = (cols, linhas) if linhas >= 6 and cols >= 10 and not lay["capa_oculta"] else None
            p.set_class(largo, "largo")
            p.query_one(".info").styles.width = (cols if tam else 34) if largo else "1fr"
            if tam != p.tam_capa:
                p.tam_capa = tam
                if p.album:
                    self.mostra_capa(p.query_one(".capa", Capa), p.album, tam)

    # ---------- painéis: recolher e mudar de largura ----------

    def arrasta(self, div, x):
        """Divisória arrastada até a coluna x da tela. Estreito demais recolhe o painel."""
        lay = self.lay
        if div.alvo == "menu":
            w = x - self.w("#meio").region.x
            if w < 12:
                lay["menu_oculto"] = True
            else:
                lay.update(menu_oculto=False, menu=min(w, 60))
        elif div.alvo == "lista":
            w = x - div.parent.content_region.x
            if w < 12:
                lay["lista_oculta"] = True
            else:
                lay.update(lista_oculta=False, lista=max(18, min(w, 80)))
        elif div.alvo == "capa":
            painel = div.parent
            cols = x - 1 - painel.content_region.x
            if cols < 10:
                lay["capa_oculta"] = True
            else:
                lay.update(capa_oculta=False, capa=round(min(cols / max(painel._larg, 1), 0.75), 3))
        self.ajusta_layout()
        self.foco_visivel()

    def alterna_painel(self, alvo):
        chave = {"menu": "menu_oculto", "lista": "lista_oculta", "capa": "capa_oculta"}[alvo]
        self.lay[chave] = not self.lay[chave]
        self.ajusta_layout()
        self.foco_visivel()
        self.salva_layout()

    def action_painel(self, alvo):
        self.alterna_painel(alvo)

    def salva_layout(self):
        self.cfg["layout"] = dict(self.lay)
        grava_config(self.cfg)

    def foco_visivel(self):
        """O foco não fica num painel recolhido."""
        f = self.focused
        if f is None or visivel(f):
            return
        if f.id == "menu":
            self.entra_pagina(self.w("#paginas").current)
        elif f.id == "lista_albuns":
            self.w("#painel_bib .faixas").focus()

    # ---------- menu ----------

    @on(OptionList.OptionHighlighted, "#menu")
    def muda_pagina(self, e):
        menu = self.w("#menu", Menu)
        if not 0 <= e.option_index < len(menu.ids):
            return
        i = menu.ids[e.option_index]
        if i.startswith("pl:"):
            self.w("#paginas").current = "playlists"
            if i[3:] != self.pl_nome:
                self.mostra_playlist(i[3:])
        elif not i.startswith("g:") and i != "nova_pl":
            self.w("#paginas").current = i

    @on(OptionList.OptionSelected, "#menu")
    def escolhe_menu(self, e):
        menu = self.w("#menu", Menu)
        i = menu.ids[e.option_index]
        if i.startswith("g:"):
            menu.alterna(i[2:])
        else:
            self.entra_pagina(i)

    def entra_pagina(self, pagina):
        """Leva o foco para dentro da página."""
        if pagina == "nova_pl":
            self.nova_playlist()
            return
        if pagina.startswith("pl:"):
            pagina = "playlists"
        if pagina in ("disco", "cd", "iso") and self.info.get("tipo") == "sem drive":
            self.notify("Drive não encontrado. Confira o cabo USB.", severity="warning")
        alvo = {
            "albuns": "#painel_bib .faixas" if self.lay["lista_oculta"] else "#lista_albuns",
            "playlists": "#pl_faixas" if self.pl_faixas else None,
            "cores": "#cores_paleta",
        }.get(pagina)
        if pagina == "disco":
            atual = self.w("#disco_sw").current
            alvo = "#painel_cd .faixas" if atual == "painel_cd" else "#b_dvd_ver" if atual == "disco_dvd" else None
        if alvo:
            self.w(alvo).focus()
            return
        for w in self.w(f"#{pagina}").query("Select, SelectionList, Input, Checkbox, Button"):
            if not w.disabled:
                w.focus()
                break

    def vai_para(self, pagina):
        """Abre o grupo da página no menu e mostra a página ("pl:nome" para uma playlist)."""
        menu = self.w("#menu", Menu)
        menu.aberto = menu.grupo_de(pagina) or menu.aberto
        menu.monta(pagina)
        if pagina.startswith("pl:"):
            self.mostra_playlist(pagina[3:])
            pagina = "playlists"
        self.w("#paginas").current = pagina

    def action_menu(self):
        if self.lay["menu_oculto"]:
            self.alterna_painel("menu")
        self.w("#menu").focus()

    # ---------- cores ----------

    def aplica_cores(self, salva=True):
        cores = self.cfg["cores"]
        t = tema(cores)
        self.register_theme(t)
        self.theme = t.name
        if getattr(self, "ponte", None):
            self.ponte.manda(fundo=cores["fundo"], texto=cores["texto"])
        if salva:
            grava_config(self.cfg)

    def monta_cores(self):
        cores = self.cfg["cores"]
        lista = self.w("#cores_paleta", OptionList)
        lista.clear_options()
        for _, nome, fundo, borda, texto, destaque in PALETAS:
            lista.add_option(f"[{texto} on {fundo}] Aa [/][{borda} on {fundo}]▌[/][{destaque} on {fundo}]██[/]"
                             f"[on {fundo}] [/] {nome}")
        ids = [p[0] for p in PALETAS]
        lista.highlighted = ids.index(self.cfg.get("paleta")) if self.cfg.get("paleta") in ids else None
        for chave, opcoes, id_ in COLUNAS_COR:
            lista = self.w(id_, OptionList)
            lista.clear_options()
            if chave == "texto":  # amostra de letra sobre o fundo atual
                lista.add_options([f"[{cor} on {cores['fundo']}]Aa[/]  {nome}" for nome, cor in opcoes])
            else:
                lista.add_options([f"[{cor}]████[/]  {nome}" for nome, cor in opcoes])
            self.marca_cor(chave)

    def marca_cor(self, chave):
        """Destaca na coluna a cor em uso (ou nada, se ela veio de uma paleta e não está na lista)."""
        _, opcoes, id_ = next(c for c in COLUNAS_COR if c[0] == chave)
        cores = [c.lower() for _, c in opcoes]
        atual = self.cfg["cores"][chave].lower()
        self.w(id_, OptionList).highlighted = cores.index(atual) if atual in cores else None

    @on(OptionList.OptionHighlighted, "#cores_paleta")
    def escolhe_paleta(self, e):
        pid, _, fundo, borda, texto, destaque = PALETAS[e.option_index]
        if pid == self.cfg.get("paleta"):
            return
        self.cfg["paleta"] = pid
        self.cfg["cores"] = {"fundo": fundo, "borda": borda, "texto": texto, "destaque": destaque}
        self.aplica_cores()
        self.monta_amostras_texto()
        for chave, _, _ in COLUNAS_COR:
            self.marca_cor(chave)

    def monta_amostras_texto(self):
        """As amostras de texto aparecem sobre o fundo atual."""
        lista = self.w("#cores_texto", OptionList)
        fundo = self.cfg["cores"]["fundo"]
        for k, (nome, cor) in enumerate(TEXTOS):
            lista.replace_option_prompt_at_index(k, f"[{cor} on {fundo}]Aa[/]  {nome}")

    @on(OptionList.OptionHighlighted, "#cores_borda")
    @on(OptionList.OptionHighlighted, "#cores_fundo")
    @on(OptionList.OptionHighlighted, "#cores_texto")
    def ajusta_cor(self, e):
        chave, opcoes, _ = next(c for c in COLUNAS_COR if c[2] == f"#{e.option_list.id}")
        cor = opcoes[e.option_index][1]
        if cor.lower() == self.cfg["cores"][chave].lower():
            return  # é só a lista acompanhando a paleta
        self.cfg["cores"][chave] = cor
        self.cfg["paleta"] = ""  # personalizada
        self.w("#cores_paleta", OptionList).highlighted = None
        self.aplica_cores()
        if chave == "fundo":
            self.monta_amostras_texto()

    # ---------- drive ----------

    def vigia(self):
        """Consulta leve a cada 3 s; só relê os dados quando o estado muda."""
        if self.proc:
            return
        e = disco.estado_drive()
        if e != self.ultimo_estado:
            self.ultimo_estado = e
            self.leitura += 1
            self.le_disco(self.leitura)

    @work(thread=True, group="disco")
    def le_disco(self, vez):
        info, erro = roda_json("info")
        self.call_from_thread(self.mostra_disco, vez, info or {"tipo": "vazio"})
        if info.get("tipo") == "cd":
            ev, erro = roda_json("faixas")
            self.call_from_thread(self.mostra_cd, vez, ev, erro)

    def mostra_disco(self, vez, info):
        if vez != self.leitura:
            return
        antes = self.info.get("tipo")
        self.info = info
        tipo = info["tipo"]
        rotulo = info.get("rotulo") or "sem rótulo"
        texto = {
            "cd": f"[b green]♪ CD de áudio[/]  {info.get('faixas')} faixas, identificando...",
            "dvd": f"[b green]◉ DVD[/]  {escape(rotulo)}  [dim]{gb(info.get('bytes', 0))}[/]",
            "dados": f"[b green]◉ Disco de dados[/]  {escape(rotulo)}  [dim]{gb(info.get('bytes', 0))}[/]",
            "aberto": "[yellow]Bandeja aberta[/]",
            "lendo": "[yellow]Lendo o disco...[/]",
            "sem drive": "[red]Drive não encontrado.[/] Confira o cabo USB.",
        }.get(tipo, "[dim]Drive vazio.[/] Coloque um disco.")
        barra = self.w("#drive")
        barra.update(texto)
        com_disco = tipo in ("cd", "dvd", "dados", "lendo")
        if barra.has_class("ativa") != com_disco:  # sem disco, nada de aviso: o drive só importa ao usá-lo
            barra.set_class(com_disco, "ativa")
            self.call_after_refresh(self.ajusta_layout)
        falta = "Drive não encontrado. Confira o cabo USB." if tipo == "sem drive" else \
            "A bandeja está aberta." if tipo == "aberto" else ""
        for id_, serve, pede in (("#c_drive", ("cd",), "Coloque um CD de áudio no drive."),
                                 ("#i_drive", ("dvd", "dados"), "Coloque um DVD ou disco de dados no drive.")):
            aviso = "" if tipo in serve or tipo in ("lendo", "?") else (falta or pede)
            self.w(id_).update(aviso)
            self.w(id_).display = bool(aviso)
        # página Reproduzir → Disco no drive
        sw = self.w("#disco_sw")
        if tipo == "dvd":
            self.w("#dvd_titulo").update(f"DVD  {escape(rotulo)}")
            self.w("#dvd_meta").update(gb(info.get("bytes", 0)))
            base = CAPAS / f"dvd-{disco.nome_seguro(rotulo)}-{info.get('bytes', 0)}"
            capa = next((c for c in (base.with_name(base.name + e) for e in (".jpg", ".png")) if c.exists()),
                        None)
            self.dvd = {"album": rotulo, "destino": str(base), "capa": str(capa) if capa else None}
            self.redesenha_capas(self.dvd)
            sw.current = "disco_dvd"
        else:
            self.dvd = None
            self.w("#dvd_capa", Capa).alvo = None
            sw.current = "disco_nada"
            self.w("#disco_nada").update({
                "cd": f"♪ CD de áudio, {info.get('faixas')} faixas. Identificando no MusicBrainz...",
                "dados": f"Disco de dados: {escape(rotulo)}. Para copiar, use Ferramentas → Disco → ISO.",
                "aberto": "Bandeja aberta.",
                "lendo": "Lendo o disco...",
                "sem drive": "Drive não encontrado. Confira o cabo USB.",
            }.get(tipo, "Drive vazio. Coloque um CD ou DVD para tocar."))
        menu = self.w("#menu", Menu)
        menu.apagados = set() if tipo in ("cd", "dvd") else {"disco"}
        menu.monta()
        if tipo in ("cd", "dvd") and antes not in ("cd", "dvd"):
            self.entra_no_disco()
        if tipo != "cd":
            self.edicoes, self.duracoes, self.discid = [], {}, None
            self.w("#c_edicao").set_options([])
            self.w("#c_faixas").clear_options()
            self.w("#c_artista").value = self.w("#c_album").value = ""
            self.w("#b_cd").disabled = True
            if self.tocando_cd():
                self.para_musica()
                self.notify("O CD saiu do drive.")
            if self.album_cd:
                self.album_cd = None
                self.mostra_album(self.w("#painel_cd", PainelAlbum), None)
        copiavel = tipo in ("dvd", "dados")
        self.w("#b_iso").disabled = not copiavel
        self.w("#i_nome").value = disco.nome_seguro(rotulo) if copiavel else ""
        if copiavel:
            livre = shutil.disk_usage(self.videos).free
            self.w("#i_espaco").update(f"precisa de {gb(info['bytes'])}, há {gb(livre)} livres")
        else:
            self.w("#i_espaco").update("")
        self.atualiza_origens()

    def entra_no_disco(self):
        """Disco novo no drive: vai para Reproduzir, a não ser que a pessoa esteja digitando."""
        if len(self.screen_stack) > 1 or isinstance(self.focused, Input):
            return
        self.vai_para("disco")
        if self.focused is None or self.focused.id != "menu":
            self.w("#menu").focus()

    def mostra_cd(self, vez, ev, erro):
        if vez != self.leitura:
            return
        if not ev:
            self.w("#drive").update(f"[b]♪ CD de áudio[/]  [red]{escape(erro)}[/]")
            self.w("#disco_nada").update(f"Não consegui ler o CD: {escape(erro)}")
            return
        self.edicoes = ev["edicoes"]
        self.discid = ev.get("discid")
        self.duracoes = {int(n): s for n, s in ev["duracoes"].items()}
        sel = self.w("#c_edicao")
        sel.set_options([(" ".join(f"{x['artista']} - {x['album']} {x['data']} {x.get('pais', '')}".split()), k)
                         for k, x in enumerate(self.edicoes)])
        sel.value = 0
        self.mostra_edicao(0)
        self.w("#b_cd").disabled = bool(self.proc)

    @on(Select.Changed, "#c_edicao")
    def troca_edicao(self, e):
        if isinstance(e.value, int):
            self.mostra_edicao(e.value)

    def mostra_edicao(self, k):
        if k >= len(self.edicoes):
            return
        x = self.edicoes[k]
        self.w("#c_artista").value = x["artista"]
        self.w("#c_album").value = x["album"]
        lista = self.w("#c_faixas")
        lista.clear_options()
        for n, seg in self.duracoes.items():
            titulo = x["faixas"].get(str(n), [f"Faixa {n}"])[0]
            lista.add_option((f"{n:02d}  {escape(titulo)}  [dim]{tempo(seg)}[/]", n, True))
        self.w("#drive").update(
            f"[b green]♪ CD de áudio[/]  {escape(x['artista'])} - {escape(x['album'])}  "
            f"[dim]{len(self.duracoes)} faixas, {tempo(sum(self.duracoes.values()))}[/]")
        self.monta_album_cd(x)

    def monta_album_cd(self, x):
        """O CD no drive vira um álbum como os da pasta, tocado direto do disco."""
        chave = x["id"] or self.discid  # capa baixada ou escolhida fica no cache com esta chave
        base = CAPAS / disco.nome_seguro(chave) if chave else None
        capa = next((c for c in (base.with_name(base.name + e) for e in (".jpg", ".png")) if c.exists()),
                    None) if base else None
        self.album_cd = {
            "chave": "cd", "artista": x["artista"], "album": x["album"], "ano": x["data"][:4],
            "capa": str(capa) if capa else None, "destino": str(base) if base else None,
            "mbid": x["id"], "discid": self.discid,
            "faixas": [{"uri": f"cdda://{n}", "arq": None, "n": n, "dur": seg,
                        "album": x["album"], "ano": x["data"][:4],
                        "titulo": x["faixas"].get(str(n), [f"Faixa {n}"])[0],
                        "artista": (x["faixas"].get(str(n)) or ["", ""])[1] or x["artista"]}
                       for n, seg in self.duracoes.items()],
        }
        self.mostra_album(self.w("#painel_cd", PainelAlbum), self.album_cd)
        self.capa_do_cd()
        self.w("#disco_sw").current = "painel_cd"

    @work(thread=True, group="capas")
    def baixa_capa(self, alb, mbid):
        destino = CAPAS / f"{mbid}.jpg"
        if destino.exists() or disco.baixa_capa_mb(mbid, destino):
            self.call_from_thread(self.capa_chegou, alb, str(destino))

    def capa_chegou(self, alb, arq):
        alb["capa"] = arq
        self.redesenha_capas(alb)
        self.capa_do_cd()

    def album_da_biblioteca(self, mbid, discid):
        return next((a for a in self.biblioteca if (mbid and a.get("mbid") == mbid)
                     or (discid and a.get("discid") == discid)), None)

    def capa_do_cd(self):
        """Se a biblioteca já tem este disco, o CD usa a capa (e a pasta) do álbum extraído e não
        busca nada. Senão, procura no Cover Art Archive, depois de a biblioteca ter sido lida."""
        alb = self.album_cd
        if not alb:
            return
        igual = self.album_da_biblioteca(alb["mbid"], alb["discid"])
        if igual:
            alb["destino"] = igual["destino"]  # capa escolhida aqui vai para a pasta do álbum
            if igual.get("capa") and alb.get("capa") != igual["capa"]:
                alb["capa"] = igual["capa"]
                self.redesenha_capas(alb)
            return
        if not alb.get("capa") and alb["mbid"] and self.biblioteca_lida and not alb.get("buscou"):
            alb["buscou"] = True
            self.baixa_capa(alb, alb["mbid"])

    @on(Button.Pressed, "#b_dvd_ver")
    def assiste_dvd(self):
        if not self.ocupado():
            subprocess.run([DISCO, "tocar-dvd"], stdin=subprocess.DEVNULL, capture_output=True)
            self.notify("Abrindo no VLC...")

    def atualiza_origens(self):
        """ISOs da pasta de vídeos (e o DVD, na conversão) nas listas de origem."""
        isos = sorted(self.videos.glob("*.iso"))
        arquivos = [(f"{f.name}  ({gb(f.stat().st_size)})", str(f)) for f in isos]
        dvd = [(f"DVD no drive: {self.info.get('rotulo') or 'sem rótulo'}", "drive")] \
            if self.info["tipo"] == "dvd" else []
        for id_, ops in (("#t_origem", arquivos), ("#k_origem", arquivos + dvd)):
            if self.origens.get(id_) == ops:  # trocar as opções apagaria os títulos já lidos
                continue
            self.origens[id_] = ops
            sel = self.w(id_, Select)
            antes = sel.value
            sel.set_options(ops)
            valores = [v for _, v in ops]
            if antes in valores:
                sel.value = antes
            elif valores:
                sel.value = valores[0]

    # ---------- biblioteca ----------

    @work(thread=True, group="biblioteca", exclusive=True)
    def le_biblioteca(self):
        try:
            albs = disco.biblioteca(self.musicas)
        except OSError:
            albs = []
        self.call_from_thread(self.mostra_biblioteca, albs)

    def mostra_biblioteca(self, albs):
        for a in albs:
            a["destino"] = str(Path(a["pasta"]) / "cover")  # capa escolhida vai para a pasta do álbum
            for f in a["faixas"]:
                f.update(uri=Path(f["arq"]).as_uri(), album=a["album"], ano=a["ano"],
                         artista=f["artista"] or a["artista"])
        self.biblioteca, self.biblioteca_lida = albs, True
        self.indice = {f["arq"]: (a, f) for a in albs for f in a["faixas"]}
        self.atualiza_lista_albuns()
        self.capa_do_cd()
        if self.pl_nome:
            self.mostra_playlist(self.pl_nome)

    def atualiza_lista_albuns(self):
        lista = self.w("#lista_albuns", OptionList)
        painel = self.w("#painel_bib", PainelAlbum)
        antes = painel.album["chave"] if painel.album else None
        lista.clear_options()
        for a in self.biblioteca:
            sub = " · ".join(filter(None, [a["artista"], a["ano"]]))
            lista.add_option(f"[b]{escape(a['album'])}[/b]\n[dim]{escape(sub)}[/]")
        if not self.biblioteca:
            self.mostra_album(painel, None)
            return
        chaves = [a["chave"] for a in self.biblioteca]
        k = chaves.index(antes) if antes in chaves else 0
        lista.highlighted = k
        self.mostra_album(painel, self.biblioteca[k])

    @on(OptionList.OptionHighlighted, "#lista_albuns")
    def album_destacado(self, e):
        painel = self.w("#painel_bib", PainelAlbum)
        if 0 <= e.option_index < len(self.biblioteca) and self.biblioteca[e.option_index] is not painel.album:
            self.mostra_album(painel, self.biblioteca[e.option_index])

    @on(OptionList.OptionSelected, "#lista_albuns")
    def entra_album(self):
        self.w("#painel_bib .faixas").focus()

    def volta_lista(self, lista):
        if lista.id == "pl_faixas":
            self.w("#menu").focus()
        elif lista.parent.id == "painel_bib" and not self.lay["lista_oculta"]:
            self.w("#lista_albuns").focus()
        else:
            self.w("#menu").focus()

    def mostra_album(self, painel, alb):
        painel.album = alb
        q = painel.query_one
        for b in (".b_tocar", ".b_pl", ".b_ficha"):
            q(b).display = bool(alb)
        if not alb:
            vazio = painel.id == "painel_bib"
            q(".nome").update("Nenhum álbum ainda" if vazio else "")
            q(".artista").update("")
            q(".meta").update(f"Os FLACs de {escape(self.musicas)} aparecem aqui. Extraia um CD em "
                              f"Ferramentas → CD → FLAC." if vazio else "")
            q(".selo").update("")
            q(".faixas", OptionList).clear_options()
            q(".capa").display = False
            return
        fx = alb["faixas"]
        q(".nome").update(escape(alb["album"]))
        q(".artista").update(escape(alb["artista"]))
        origem = "no drive" if alb["chave"] == "cd" else ""
        q(".meta").update(" · ".join(filter(None, [
            alb["ano"], f"{len(fx)} faixa{'s' * (len(fx) != 1)}", tempo(sum(f["dur"] for f in fx)), origem])))
        q(".b_pl").display = alb["chave"] != "cd"
        lista = q(".faixas", OptionList)
        lista.clear_options()
        larg = self.coluna(fx)
        lista.add_options([self.prompt_faixa(f, alb, larg=larg) for f in fx])
        lista.col_mais = self.col_mais(fx, alb, larg)
        lista.highlighted = 0 if fx else None
        self.mostra_capa(painel.query_one(".capa", Capa), alb, painel.tam_capa)
        self.prepara_ficha(painel)

    def coluna(self, faixas):
        """Largura dos títulos, para alinhar as durações (conta caracteres largos, como os japoneses)."""
        teto = max(min(48, self._larg_detalhe - 12), 12)
        return min(max((cell_len(f["titulo"]) for f in faixas), default=0), teto)

    def numero_faixa(self, f, alb, k, total):
        if k is not None:
            return f"{k + 1:0{max(2, len(str(total)))}d}"
        num = f"{f['n']:02d}"
        if alb and len({x.get("disco", 1) for x in alb["faixas"]}) > 1:
            num = f"{f.get('disco', 1)}-{num}"
        return num

    def col_mais(self, faixas, alb, larg):
        """Coluna do "+" (igual em todas as linhas); None quando as faixas não vão para playlist."""
        if not faixas or not any(f.get("arq") for f in faixas):
            return None
        num = max(len(self.numero_faixa(f, alb, None if alb else k, len(faixas))) for k, f in enumerate(faixas))
        return num + 2 + larg + 2 + 5 + 2

    def prompt_faixa(self, f, alb=None, k=None, larg=0):
        total = len(alb["faixas"]) if alb else len(self.pl_faixas)
        num = self.numero_faixa(f, alb, k, total)
        num = f"[b]{'▶'.rjust(len(num))}[/b]" if self.faixa_tocando(f) else f"[dim]{num}[/]"
        t = f["titulo"]
        t = set_cell_size(t, larg - 1) + "…" if cell_len(t) > larg else t + " " * (larg - cell_len(t))
        titulo = escape(t)
        if f.get("falta"):
            return f"{num}  [dim strike]{titulo}[/]  [dim]arquivo não encontrado[/]"
        mais = "  [b]+[/b]" if f.get("arq") else ""  # clique no + para pôr numa playlist
        extra = ""
        if alb is None:  # na playlist: de onde vem a faixa
            extra = " · ".join(filter(None, [f["artista"], f["album"]]))
        elif f.get("artista") and f["artista"] != alb["artista"]:
            extra = f["artista"]
        cabe = self._larg_detalhe - larg - 15  # o que sobra para artista e álbum
        extra = f"   [dim]{escape(extra)}[/]" if extra and cabe >= min(cell_len(extra), 24) else ""
        return f"{num}  {titulo}  [dim]{tempo(f['dur']).rjust(5)}[/]{mais}{extra}"

    def faixa_tocando(self, f):
        return bool(self.fila) and f.get("uri") == self.fila.atual().get("uri")

    def marca_tocando(self):
        """Redesenha o ▶ nas listas de faixas sem perder a posição do cursor."""
        for p in self.paineis():
            if not p.album:
                continue
            lista = p.query_one(".faixas", OptionList)
            larg = self.coluna(p.album["faixas"])
            for k, f in enumerate(p.album["faixas"][:lista.option_count]):
                lista.replace_option_prompt_at_index(k, self.prompt_faixa(f, p.album, larg=larg))
        lista = self.w("#pl_faixas", OptionList)
        larg = self.coluna(self.pl_faixas)
        for k, f in enumerate(self.pl_faixas[:lista.option_count]):
            lista.replace_option_prompt_at_index(k, self.prompt_faixa(f, None, k, larg))

    def encaixa(self, maximo, arq):
        """Caixa (colunas, linhas) dentro do máximo com a proporção da imagem: quadrada para CD e
        vinil, em pé para DVD. Sem imagem, a caixa máxima."""
        d = disco.dimensoes_imagem(arq) if arq else None
        if not d or not all(d):
            return maximo
        cols, linhas = maximo
        a, r = d[0] / d[1], self.razao or razao_celula()
        if a >= cols / (linhas * r):
            return cols, max(2, round(cols / (a * r)))
        return max(2, round(linhas * r * a)), linhas

    def mostra_capa(self, capa, alvo, maximo):
        capa.alvo = alvo
        capa.display = bool(alvo and maximo)
        if not capa.display:
            return
        arq = alvo.get("capa")
        larg, alt = self.encaixa(maximo, arq)
        capa.styles.width, capa.styles.height = larg, alt
        if not arq:
            capa.mostra(None)
            return
        if self.ponte:  # a janela desenha a imagem por cima desta caixa
            capa.lisa()
            return
        try:
            chave = (arq, os.path.getmtime(arq), larg, alt)
        except OSError:
            capa.mostra(None)
            return
        if chave in self.capas:
            capa.mostra(self.capas[chave])
            return
        capa.lisa()
        self.n_capa += 1
        self.capa_pedida[self.n_capa] = (chave, capa, alvo)
        self.motor_cmd(c="capa", id=self.n_capa, arq=arq, larg=larg, alt=alt, modo=MODO_CAPA)

    def redesenha_capas(self, alvo):
        for p in self.paineis():
            if p.album is alvo:
                self.mostra_capa(p.query_one(".capa", Capa), alvo, p.tam_capa)
        if self.dvd is alvo:
            self.mostra_capa(self.w("#dvd_capa", Capa), alvo, self.tam_dvd)
            self.w("#b_dvd_capa").label = "Trocar capa" if alvo.get("capa") else "Escolher capa"

    def sincroniza_capa(self):
        """Diz à janela onde está a capa visível (ou que não há), só quando muda."""
        estado = None
        tela = self.screen
        if not isinstance(tela, ModalScreen):
            for capa in tela.query(Capa):
                arq = (capa.alvo or {}).get("capa")
                r = capa.content_region
                menu = self.w("#escolha")
                coberta = tela is self.screen_stack[0] and menu.display and bool(menu.region.intersection(r).area)
                if arq and visivel(capa) and r.width and r.height and not coberta:
                    try:
                        versao = os.path.getmtime(arq)
                    except OSError:
                        continue
                    estado = {"arq": arq, "v": versao, "x": r.x, "y": r.y, "w": r.width, "h": r.height}
                    break
        if estado != self._capa_enviada:
            self._capa_enviada = estado
            self.ponte.manda(capa=estado)

    def msg_janela(self, d):
        if "celula" in d:
            cw, ch = d["celula"]
            if cw and ch:
                self.razao = ch / cw
                self.tam_dvd = None
                for p in self.paineis():
                    p.tam_capa = None
                self.ajusta_layout()
                if self.tela_np():
                    self.tela_np().ajusta()
        if "arquivo" in d:
            resposta = self.pedidos.pop(d["arquivo"].get("id"), None)
            if resposta:
                resposta(d["arquivo"].get("caminho"))

    def ver_capa(self, alvo):
        """Abre a capa inteira no visualizador de imagens do sistema."""
        arq = (alvo or {}).get("capa")
        if not arq:
            self.notify("Ainda não há capa. Clique na caixa ou aperte C para escolher uma.")
            return
        try:
            subprocess.Popen(["xdg-open", arq], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.notify("Não achei o xdg-open para abrir a imagem.", severity="warning")

    # ---------- escolher capa ----------

    def pede_arquivo(self, titulo, resposta):
        """Escolha de arquivo: o diálogo da janela, o zenity, ou digitar o caminho."""
        if self.ponte:
            self.n_capa += 1
            self.pedidos[self.n_capa] = resposta
            self.ponte.manda(escolhe_arquivo={"id": self.n_capa, "titulo": titulo})
        elif shutil.which("zenity") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
            self.zenity(titulo, resposta)
        else:
            self.push_screen(PedeNome(f"{escape(titulo)}: caminho da imagem (JPEG ou PNG)"),
                             lambda c: resposta(os.path.expanduser(c) if c else None))

    @work(thread=True, group="zenity")
    def zenity(self, titulo, resposta):
        r = subprocess.run(["zenity", "--file-selection", f"--title={titulo}",
                            "--file-filter=Imagens | *.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"],
                           capture_output=True, text=True)
        self.call_from_thread(resposta, r.stdout.strip() or None)

    def escolhe_capa(self, alvo):
        if not alvo or not alvo.get("destino"):
            return

        def recebeu(caminho):
            if not caminho:
                return
            if not disco.dimensoes_imagem(caminho):
                self.notify("Use uma imagem JPEG ou PNG.", severity="warning")
                return
            with open(caminho, "rb") as f:
                ext = ".png" if f.read(4) == b"\x89PNG" else ".jpg"
            base = Path(alvo["destino"])
            novo = base.with_name(base.name + ext)
            try:
                base.parent.mkdir(parents=True, exist_ok=True)
                if Path(caminho).resolve() != novo.resolve():
                    for e in (".jpg", ".png"):
                        base.with_name(base.name + e).unlink(missing_ok=True)
                    shutil.copyfile(caminho, novo)
            except OSError as e:
                self.notify(f"Não consegui gravar a capa: {escape(e.strerror or e)}", severity="error")
                return
            # vale para todos que usam esta capa (o CD no drive e o mesmo álbum na biblioteca)
            for a in [self.album_cd, self.dvd, *self.biblioteca]:
                if a and a.get("destino") == alvo["destino"]:
                    a["capa"] = str(novo)
                    self.redesenha_capas(a)
            self.notify(f"Capa salva em {escape(novo)}")
        self.pede_arquivo(f"Capa de {alvo.get('album', '')}", recebeu)

    @on(Button.Pressed, "#b_dvd_capa")
    def capa_dvd(self):
        self.escolhe_capa(self.dvd)

    # ---------- ficha técnica ----------

    @staticmethod
    def chave_ficha(alb):
        return alb.get("mbid") or alb.get("discid")

    def prepara_ficha(self, painel):
        alb = painel.album
        b = painel.query_one(".b_ficha", Button)
        k = self.chave_ficha(alb)
        f = self.fichas.get(k)
        b.display = bool(k) and (f is None or f.get("tem", False))
        b.disabled = f is None
        selo = next((v for p, v in (f or {}).get("dados", []) if p == "Gravadora"), "")
        painel.query_one(".selo").update(escape(selo))
        if k and f is None and k not in self.fichas_pedidas:
            self.fichas_pedidas.add(k)
            self.busca_ficha(painel, alb, k)

    @work(thread=True, group="ficha")
    def busca_ficha(self, painel, alb, k):
        time.sleep(0.4)  # quem passa rápido pela lista não dispara consultas à toa
        if painel.album is not alb:
            self.fichas_pedidas.discard(k)
            return
        with self.trava_mb:
            args = ["ficha", f"--album={alb['album']}"]
            args += [f"--mbid={alb['mbid']}"] if alb.get("mbid") else []
            args += [f"--discid={alb['discid']}"] if alb.get("discid") else []
            ev, _ = roda_json(*args)
        self.call_from_thread(self.ficha_chegou, alb, k, ev or {"tem": False, "falhou": True})

    def ficha_chegou(self, alb, k, f):
        self.fichas_pedidas.discard(k)
        self.fichas[k] = f
        if not alb.get("capa") and f.get("mbid") and alb is not self.album_cd:  # o CD segue capa_do_cd
            self.baixa_capa(alb, f["mbid"])
        for p in self.paineis():
            if p.album and self.chave_ficha(p.album) == k:
                self.prepara_ficha(p)

    def abre_ficha(self, painel):
        f = self.fichas.get(self.chave_ficha(painel.album or {}))
        if f and f.get("tem"):
            self.push_screen(Ficha(texto_ficha(f)))

    # ---------- tocador ----------

    def motor_cmd(self, **c):
        if not self.motor or self.motor.poll() is not None:
            self.motor = subprocess.Popen([DISCO, "motor"], env=AMBIENTE, stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          text=True, errors="replace")
            threading.Thread(target=self.le_motor, args=(self.motor,), daemon=True).start()
        try:
            self.motor.stdin.write(json.dumps(c) + "\n")
            self.motor.stdin.flush()
        except OSError:
            self.notify("O tocador não respondeu.", severity="error")

    def le_motor(self, proc):  # thread própria (daemon): não segura a saída do programa
        try:
            for linha in proc.stdout:
                try:
                    d = json.loads(linha)
                except ValueError:
                    continue
                self.call_from_thread(self.evento_motor, d)
            proc.wait()
            self.call_from_thread(self.motor_parou, proc)
        except Exception:  # a interface já fechou (RuntimeError, NoMatches...)
            pass

    def motor_parou(self, proc):
        if proc is self.motor and self.fila:
            self.fila = None
            self.atualiza_tocando()
            self.notify("O tocador parou. Confira se o GStreamer está instalado.", severity="error")

    def evento_motor(self, d):
        ev = d.get("ev")
        if ev in ("trocou", "fim", "erro") and d.get("n") != self.n_toca:
            return  # sobra de uma faixa que já foi trocada
        if ev == "pos":
            self.seg, self.dur, self.tocando = d["seg"], d["dur"], d["tocando"]
            self.atualiza_tocando()
        elif ev == "trocou" and self.fila and self.fila.proxima():
            self.fila.pos += 1
            self.seg = 0
            prox = self.fila.proxima()
            self.motor_cmd(c="prox", uri=prox["uri"] if prox else None)
            self.depois_de_trocar()
        elif ev == "fim":
            self.fila = None
            self.depois_de_trocar()
        elif ev == "erro" and self.fila:
            self.notify(f"Não deu para tocar {escape(self.fila.atual()['titulo'])}: {escape(d.get('texto', ''))}",
                        severity="error")
            if self.fila.proxima():
                self.fila.pos += 1
                self.toca_atual()
            else:
                self.fila = None
                self.depois_de_trocar()
        elif ev == "esp":
            t = self.tela_np()
            if t is not None and self.screen is t:
                t.query_one(Espectro).recebe(d.get("v") or [])
        elif ev == "capa":
            chave, capa, alvo = self.capa_pedida.pop(d.get("id"), (None, None, None))
            if chave:
                self.capas[chave] = d.get("celulas")
                if capa.alvo is alvo and (capa.styles.width.value, capa.styles.height.value) == chave[2:]:
                    capa.mostra(d.get("celulas"))

    def toca(self, fila):
        if fila.atual()["uri"].startswith("cdda:") and self.proc:
            self.notify("O drive está ocupado com a tarefa.", severity="warning")
            return
        self.fila = fila
        self.toca_atual()
        self.abre_tela_tocando()

    def toca_atual(self):
        f, prox = self.fila.atual(), self.fila.proxima()
        self.n_toca += 1
        self.motor_cmd(c="toca", n=self.n_toca, uri=f["uri"], prox=prox["uri"] if prox else None)
        if self.tela_np():
            self.liga_espectro(True)  # o motor pode ter sido reaberto
        self.seg, self.dur, self.tocando = 0.0, f["dur"], True
        self.depois_de_trocar()

    def depois_de_trocar(self):
        self.atualiza_tocando()
        self.marca_tocando()
        if not self.fila:
            self.fecha_tela_tocando()

    # ---------- tela de reprodução ----------

    def tela_np(self):
        return next((s for s in self.screen_stack if isinstance(s, TelaTocando)), None)

    def abre_tela_tocando(self):
        if self.fila and self.tela_np() is None:
            self.fecha_escolha(devolve_foco=False)
            self.push_screen(TelaTocando())

    def action_tela_tocando(self):
        if self.fila:
            self.abre_tela_tocando()

    def fecha_tela_tocando(self):
        if isinstance(self.screen, TelaTocando):
            self.liga_espectro(False)
            self.pop_screen()

    def liga_espectro(self, liga):
        if self.motor and self.motor.poll() is None:
            self.motor_cmd(c="espectro", liga=liga)

    def album_de(self, f):
        if f.get("arq") in self.indice:
            return self.indice[f["arq"]][0]
        if (f.get("uri") or "").startswith("cdda:"):
            return self.album_cd
        return None

    def atualiza_tela(self, tudo=False):
        """Põe na tela de reprodução a faixa atual; `tudo` redesenha a capa e o que vem depois."""
        t = self.tela_np()
        if t is None or not self.fila:
            return
        try:
            self._atualiza_tela(t, tudo)
        except NoMatches:  # a tela ainda está sendo montada
            pass

    def _atualiza_tela(self, t, tudo):
        q = t.query_one
        f = self.fila.atual()
        pausa = "" if self.tocando else "   [dim]❚❚ pausado[/]"
        q("#np_titulo").update(f"{escape(f['titulo'])}{pausa}")
        if tudo or t.faixa is not f:
            t.faixa = f
            q("#np_artista").update(escape(f["artista"]))
            q("#np_album").update(escape(" · ".join(filter(None, [f["album"], f.get("ano")]))))
            alb = self.album_de(f)
            capa = q("#np_capa", Capa)
            if alb:
                self.mostra_capa(capa, alb, t.tam)
            else:
                capa.alvo, capa.display = None, False
            fila = self.fila
            seguir = [fila.faixas[i] for i in fila.ordem[fila.pos + 1:fila.pos + 4]]
            linhas = []
            if fila.modo == "playlist":
                linhas.append(f"≡ {escape(fila.nome)}{' · aleatório' if fila.aleatorio else ''}")
            if seguir:
                linhas.append("a seguir")
                larg = max(10, int(t.query_one("#np_lado").size.width or 40) - 10)
                for x in seguir:
                    tit = x["titulo"] if cell_len(x["titulo"]) <= larg else set_cell_size(x["titulo"], larg - 1) + "…"
                    linhas.append(f"  {escape(tit)}  {tempo(x['dur'])}")
            q("#np_seguir").update("\n".join(linhas))
        dur = self.dur or f["dur"]
        q("#np_seg").update(tempo(self.seg))
        q("#np_dur").update(tempo(dur))
        q("#np_prog", ProgressBar).update(progress=min(self.seg / dur, 1) * 100 if dur else 0)

    def atualiza_tocando(self):
        caixa = self.w("#tocando")
        if not self.fila:
            caixa.remove_class("ativa")
            return
        caixa.add_class("ativa")
        f = self.fila.atual()
        album = f["album"] + (f" ({f['ano']})" if f.get("ano") else "")
        origem = " · ".join(filter(None, [f["artista"], album]))
        extra = ""
        if self.fila.modo == "playlist":
            extra = f"  [dim]≡ {escape(self.fila.nome)}{' · aleatório' if self.fila.aleatorio else ''}[/]"
        icone = "▶" if self.tocando else "❚❚"
        self.w("#np_texto").update(f"{icone}  [b]{escape(f['titulo'])}[/]  [dim]{escape(origem)}[/]{extra}")
        dur = self.dur or f["dur"]
        self.w("#np_barra", ProgressBar).update(progress=min(self.seg / dur, 1) * 100 if dur else 0)
        self.w("#np_tempo").update(f"{tempo(self.seg)} / {tempo(dur)}")
        self.atualiza_tela()

    def tocando_cd(self):
        return bool(self.fila) and self.fila.atual()["uri"].startswith("cdda:")

    def para_musica(self):
        if self.motor and self.motor.poll() is None:
            self.motor_cmd(c="para")
        self.fila = None
        self.depois_de_trocar()

    def action_pausa(self):
        if self.fila:
            self.motor_cmd(c="pausa")

    def action_parar(self):
        if self.fila:
            self.para_musica()

    def action_proxima(self):
        if not self.fila:
            return
        if self.fila.proxima():
            self.fila.pos += 1
            self.toca_atual()
        else:
            self.notify("É a última faixa.")

    def action_anterior(self):
        if not self.fila:
            return
        if self.seg > 3 or self.fila.pos == 0:
            self.motor_cmd(c="busca", seg=0)
        else:
            self.fila.pos -= 1
            self.toca_atual()

    def action_busca(self, passo):
        if self.fila:
            dur = self.dur or self.fila.atual()["dur"]
            self.seg = max(0, min(self.seg + passo, dur - 1))
            self.motor_cmd(c="busca", seg=self.seg)
            self.atualiza_tocando()

    def action_aleatorio(self):
        if not self.fila:
            return
        if self.fila.modo != "playlist":
            self.notify("O aleatório vale só para playlists. Álbuns tocam na ordem.")
            return
        self.fila.alterna_aleatorio()
        prox = self.fila.proxima()
        self.motor_cmd(c="prox", uri=prox["uri"] if prox else None)
        self.atualiza_tocando()
        self.notify("Aleatório ligado." if self.fila.aleatorio else "Aleatório desligado: segue a ordem da playlist.")

    def faixas_de(self, lista):
        if isinstance(lista.parent, PainelAlbum):
            return lista.parent.album["faixas"] if lista.parent.album else []
        return self.pl_faixas

    def toca_album(self, painel):
        if painel.album and painel.album["faixas"]:
            self.toca(Fila(painel.album["faixas"], "album"))

    def toca_album_daqui(self, painel, k):
        if painel.album and k < len(painel.album["faixas"]):
            self.toca(Fila(painel.album["faixas"], "album", k))

    def toca_avulsa(self, lista, k):
        fx = self.faixas_de(lista)
        if k is None or k >= len(fx):
            return
        if fx[k].get("falta"):
            self.notify("O arquivo desta faixa não existe mais.", severity="warning")
            return
        self.toca(Fila([fx[k]], "avulsa"))

    # ---------- playlists ----------

    def faixa_de_arquivo(self, arq):
        if arq in self.indice:
            alb, f = self.indice[arq]
            return dict(f)
        p = Path(arq)
        if not p.is_file():
            return {"arq": arq, "uri": None, "titulo": p.stem, "artista": "", "album": "", "ano": "",
                    "dur": 0, "falta": True}
        try:
            tags, dur = disco.abre_flac(p)
        except (OSError, ValueError, IndexError):
            tags, dur = {}, 0  # outro formato: toca, só não sabemos a duração
        return {"arq": arq, "uri": p.as_uri(), "titulo": tags.get("TITLE") or p.stem,
                "artista": tags.get("ARTIST", ""), "album": tags.get("ALBUM", ""),
                "ano": tags.get("DATE", "")[:4], "dur": dur}

    def mostra_playlists(self, escolhe=None):
        """Atualiza as playlists no menu lateral e a página da playlist aberta."""
        nomes = nomes_playlists()
        menu = self.w("#menu", Menu)
        menu.playlists = nomes
        atual = menu.atual()
        if atual and atual.startswith("pl:") and atual[3:] not in nomes:  # renomeada ou apagada
            atual = f"pl:{escolhe}" if escolhe in nomes else "nova_pl"
        menu.monta(atual)
        alvo = escolhe if escolhe in nomes else (self.pl_nome if self.pl_nome in nomes else None)
        self.mostra_playlist(alvo)

    def mostra_playlist(self, nome, cursor=None):
        self.pl_nome = nome
        for b in ("#b_pl_tocar", "#b_pl_aleatorio", "#b_pl_renomear", "#b_pl_apagar"):
            self.w(b).display = bool(nome)
        lista = self.w("#pl_faixas", OptionList)
        lista.clear_options()
        if not nome:
            self.pl_faixas = []
            self.w("#pl_titulo").update("Nenhuma playlist")
            self.w("#pl_meta").update("Crie uma em Biblioteca → + Nova playlist, ou no + ao lado de uma "
                                      "faixa em Álbuns.")
            return
        self.pl_faixas = [self.faixa_de_arquivo(a) for a in le_m3u(nome)]
        fx = self.pl_faixas
        self.w("#pl_titulo").update(escape(nome))
        faltam = sum(1 for f in fx if f.get("falta"))
        self.w("#pl_meta").update(" · ".join(filter(None, [
            f"{len(fx)} faixa{'s' * (len(fx) != 1)}" if fx else "vazia: use o + ao lado de uma faixa em Álbuns",
            tempo(sum(f["dur"] for f in fx)) if fx else "",
            f"{faltam} sem arquivo" if faltam else ""])))
        larg = self.coluna(fx)
        lista.add_options([self.prompt_faixa(f, None, k, larg) for k, f in enumerate(fx)])
        lista.col_mais = self.col_mais(fx, None, larg)
        if fx:
            lista.highlighted = min(cursor or 0, len(fx) - 1)

    def tocaveis(self):
        return [f for f in self.pl_faixas if not f.get("falta")]

    @on(Button.Pressed, "#b_pl_tocar")
    def toca_playlist(self):
        if self.tocaveis():
            self.toca(Fila(self.tocaveis(), "playlist", nome=self.pl_nome))

    @on(Button.Pressed, "#b_pl_aleatorio")
    def toca_playlist_aleatoria(self):
        fx = self.tocaveis()
        if fx:
            self.toca(Fila(fx, "playlist", random.randrange(len(fx)), aleatorio=True, nome=self.pl_nome))

    @on(OptionList.OptionSelected, "#pl_faixas")
    def toca_playlist_daqui(self, e):
        escolhida = self.pl_faixas[e.option_index]
        if escolhida.get("falta"):
            self.notify("O arquivo desta faixa não existe mais.", severity="warning")
            return
        fx = self.tocaveis()
        self.toca(Fila(fx, "playlist", fx.index(escolhida), nome=self.pl_nome))

    def nova_playlist(self):
        def criada(nome):
            self.mostra_playlists(nome)
            self.vai_para(f"pl:{nome}")
        self.pede_nome_playlist(criada)

    def pede_nome_playlist(self, depois, texto="Nome da nova playlist:", valor=""):
        def resp(nome):
            if not nome:
                return
            nome = disco.nome_seguro(nome)
            if nome != valor and (PLAYLISTS / f"{nome}.m3u8").exists():
                self.notify(f"Já existe a playlist {escape(nome)}.", severity="warning")
                return
            if not valor:
                grava_m3u(nome, [])
            depois(nome)
        self.push_screen(PedeNome(texto, valor), resp)

    @on(Button.Pressed, "#b_pl_renomear")
    def renomeia_playlist(self):
        antigo = self.pl_nome

        def feito(nome):
            if nome != antigo:
                (PLAYLISTS / f"{antigo}.m3u8").rename(PLAYLISTS / f"{nome}.m3u8")
                if self.fila and self.fila.modo == "playlist" and self.fila.nome == antigo:
                    self.fila.nome = nome
                    self.atualiza_tocando()
            self.pl_nome = None
            self.mostra_playlists(nome)
            self.vai_para(f"pl:{nome}")
        self.pede_nome_playlist(feito, "Novo nome da playlist:", antigo)

    @on(Button.Pressed, "#b_pl_apagar")
    def apaga_playlist(self):
        nome = self.pl_nome

        def resp(sim):
            if sim:
                (PLAYLISTS / f"{nome}.m3u8").unlink(missing_ok=True)
                self.pl_nome = None
                self.mostra_playlists()
        self.push_screen(Confirma(f"Apagar a playlist {escape(nome)}? As músicas continuam na pasta.",
                                  "Apagar"), resp)

    def adiciona_album(self, painel):
        if painel.album:
            b = painel.query_one(".b_pl").region
            self.adiciona(painel.album["faixas"], f"o álbum {painel.album['album']}",
                          (b.x, b.y + 1), painel.query_one(".b_pl"))

    def adiciona_faixa(self, lista, k):
        fx = self.faixas_de(lista)
        if k is None or k >= len(fx):
            return
        r = lista.content_region
        x = r.x + (lista.col_mais or 0) - int(lista.scroll_offset.x)
        y = r.y + k - int(lista.scroll_offset.y)
        self.adiciona([fx[k]], fx[k]["titulo"], (x, y + 1), lista)

    def adiciona(self, faixas, oque, ancora, volta):
        """Abre o menu flutuante de playlists junto de `ancora` (x, y na tela)."""
        if any(not f.get("arq") for f in faixas):
            self.notify("Faixas do CD entram em playlists depois de extraídas.", severity="warning")
            return
        nomes = nomes_playlists()
        self._escolha = (faixas, nomes, volta)
        caixa = self.w("#escolha")
        self.w("#escolha_titulo").update(f"Adicionar {escape(oque)} a:")
        lista = self.w("#escolha_lista", OptionList)
        lista.clear_options()
        lista.add_options(["[b]+[/b] Nova playlist"] +
                          [f"≡ {escape(n if cell_len(n) <= 26 else set_cell_size(n, 25) + '…')}" for n in nomes])
        lista.highlighted = 1 if nomes else 0
        entrada = self.w("#escolha_nome", Input)
        entrada.value, entrada.display = "", False
        # cabe na tela: se faltar espaço embaixo, abre para cima
        W, H = self.size
        alt = min(len(nomes) + 1, 12) + 4
        x, y = ancora
        x = max(0, min(x - 2, W - 35))
        if y + alt > H - 1:
            y = max(0, y - alt - 1)
        caixa.styles.offset = (x, y)
        caixa.display = True
        lista.focus()

    def fecha_escolha(self, devolve_foco=True):
        caixa = self.w("#escolha")
        if not caixa.display:
            return
        caixa.display = False
        volta = getattr(self, "_escolha", (None, None, None))[2]
        if devolve_foco and volta is not None:
            volta.focus()

    def escolheu_playlist(self, k):
        faixas, nomes, _ = self._escolha
        if k == 0:  # nova: o campo do nome aparece ali mesmo
            entrada = self.w("#escolha_nome", Input)
            entrada.display = True
            entrada.focus()
            return
        self.poe_na_playlist(nomes[k - 1], faixas)
        self.fecha_escolha()

    def cria_e_poe(self, nome):
        nome = disco.nome_seguro(nome.strip()) if nome.strip() else ""
        if not nome:
            return
        if not (PLAYLISTS / f"{nome}.m3u8").exists():
            grava_m3u(nome, [])
        self.poe_na_playlist(nome, self._escolha[0])
        self.fecha_escolha()

    def poe_na_playlist(self, nome, faixas):
        atuais = le_m3u(nome)
        novas = [f for f in faixas if f["arq"] not in atuais]
        existentes = [self.faixa_de_arquivo(a) for a in atuais]
        grava_m3u(nome, existentes + [self.faixa_de_arquivo(f["arq"]) for f in novas])
        if not novas:
            self.notify(f"Já estava em {escape(nome)}.")
        else:
            self.notify(f"{len(novas)} faixas em {escape(nome)}." if len(novas) > 1
                        else f"Adicionada a {escape(nome)}.")
        self.mostra_playlists(self.pl_nome or nome)

    def tira_da_playlist(self, k):
        if not self.pl_nome or k is None or k >= len(self.pl_faixas):
            return
        del self.pl_faixas[k]
        grava_m3u(self.pl_nome, self.pl_faixas)
        self.mostra_playlist(self.pl_nome, k)

    def move_na_playlist(self, k, passo):
        fx = self.pl_faixas
        if not self.pl_nome or k is None or not 0 <= k + passo < len(fx):
            return
        fx[k], fx[k + passo] = fx[k + passo], fx[k]
        grava_m3u(self.pl_nome, fx)
        self.mostra_playlist(self.pl_nome, k + passo)

    # ---------- teclas ----------

    def action_reler(self):
        if self.ocupado():
            return
        self.leitura += 1
        self.le_disco(self.leitura)
        self.le_deps()
        self.le_biblioteca()
        self.fichas = {k: f for k, f in self.fichas.items() if not f.get("falhou")}
        self.mostra_playlists()

    def action_ejetar(self):
        if not self.ocupado():
            if self.tocando_cd():
                self.para_musica()
            self.ejeta()

    @work(thread=True)
    def ejeta(self):
        r = subprocess.run(["eject", disco.DEV], capture_output=True, text=True)
        if r.returncode:
            self.call_from_thread(self.notify, escape(r.stderr.strip()) or "não consegui ejetar",
                                  severity="error")

    def action_cancelar(self):
        if self.proc:
            def resp(sim):
                if sim and self.proc:
                    self.proc.terminate()
            self.push_screen(Confirma("Cancelar a tarefa em andamento? O arquivo incompleto será "
                                      "apagado (no modo resgate ele fica, para retomar).",
                                      "Cancelar tarefa", "Continuar"), resp)

    def action_sair(self):
        if not self.proc:
            self.exit()
            return

        def resp(sim):
            if sim:
                if self.proc:
                    self.proc.terminate()
                self.exit()
        self.push_screen(Confirma("Há uma tarefa em andamento. Sair vai cancelá-la.", "Sair", "Continuar"),
                         resp)

    def ocupado(self):
        if self.proc:
            self.notify("Espere a tarefa terminar ou cancele com F9.", severity="warning")
        return bool(self.proc)

    # ---------- assistir ----------

    @on(Button.Pressed, "#b_tocar")
    def tocar(self):
        v = self.w("#t_origem", Select).value
        if not isinstance(v, str):
            return
        subprocess.run([DISCO, "tocar-dvd", v], stdin=subprocess.DEVNULL, capture_output=True)
        self.notify("Abrindo no VLC...")

    # ---------- tarefas ----------

    @on(Button.Pressed, "#b_todas")
    def todas(self):
        lista = self.w("#c_faixas")
        if len(lista.selected) == lista.option_count:
            lista.deselect_all()
        else:
            lista.select_all()

    @on(Button.Pressed, "#b_cd")
    def extrai_cd(self):
        faixas = sorted(self.w("#c_faixas").selected)
        if not faixas:
            self.notify("Marque pelo menos uma faixa.", severity="warning")
            return
        args = ["rip-cd", "--faixas", ",".join(map(str, faixas))]
        k = self.w("#c_edicao", Select).value
        if isinstance(k, int) and self.edicoes[k]["id"]:
            args += ["--edicao", str(k + 1)]
        for campo in ("artista", "album"):
            v = self.w(f"#c_{campo}").value.strip()
            if v:
                args.append(f"--{campo}={v}")
        if self.w("#c_ejetar").value:
            args.append("-e")
        self.inicia(f"Extraindo {len(faixas)} faixas", args)

    @on(Button.Pressed, "#b_iso")
    def cria_iso(self):
        nome = self.w("#i_nome").value.strip()
        args = ["iso"]
        if self.w("#i_resgate").value:
            args.append("-r")
        if self.w("#i_ejetar").value:
            args.append("-e")
        self.inicia(f"Copiando o disco para {disco.nome_seguro(nome)}.iso", args + ["--", nome])

    @on(Select.Changed, "#k_origem")
    @on(RadioSet.Changed, "#k_modo")
    def muda_mkv(self):
        menor = self.w("#k_menor").value
        self.w("#k_titulos").clear_options()
        self.w("#k_titulos").display = not menor
        self.w("#b_titulos").display = not menor
        tem = isinstance(self.w("#k_origem", Select).value, str)
        self.w("#b_mkv").disabled = not (menor and tem) or bool(self.proc)
        self.w("#k_aviso").update(
            "Converte só o título mais longo, com todos os áudios e legendas." if menor
            else "Aperte Ler títulos para ver o que há no disco.")

    def origem_mkv(self):
        v = self.w("#k_origem", Select).value
        if not isinstance(v, str):
            self.notify("Não há DVD no drive nem ISO na pasta de vídeos.", severity="warning")
            return None
        return [] if v == "drive" else ["--", v]

    @on(Button.Pressed, "#b_titulos")
    def le_titulos(self):
        origem = self.origem_mkv()
        if origem is None or self.ocupado():
            return
        self.w("#k_aviso").update("Lendo os títulos... uma ISO leva segundos; o disco, até um minuto.")
        self.w("#b_titulos").disabled = True
        self.busca_titulos(origem, self.w("#k_origem", Select).value)

    @work(thread=True, group="titulos", exclusive=True)
    def busca_titulos(self, origem, valor):
        ev, erro = roda_json("titulos", *origem)
        self.call_from_thread(self.mostra_titulos, ev, erro, valor)

    def mostra_titulos(self, ev, erro, valor):
        self.w("#b_titulos").disabled = False
        if valor != self.w("#k_origem", Select).value or self.w("#k_menor").value:
            return
        if not ev:
            self.w("#k_aviso").update(f"[red]{escape(erro)}[/]")
            return
        tits = ev["titulos"]
        maior = max(tits, key=lambda n: tits[n]["seg"])
        lista = self.w("#k_titulos")
        lista.clear_options()
        for n, t in tits.items():
            idi = lambda xs: ", ".join(dict.fromkeys(IDIOMAS.get(x, x) for x in xs)) or "nenhuma"
            extra = "  [green]filme[/]" if n == maior else ""
            lista.add_option((f"{t['duracao']}  {gb(t['bytes'])}  áudio: {escape(idi(t['audio']))}  "
                              f"legendas: {escape(idi(t['legendas']))}{extra}", int(n), n == maior))
        self.w("#k_aviso").update(f"{len(tits)} título(s) com 10 minutos ou mais. O mais longo já vem marcado.")
        self.w("#b_mkv").disabled = bool(self.proc)

    @on(Button.Pressed, "#b_mkv")
    def converte(self):
        origem = self.origem_mkv()
        if origem is None:
            return
        if self.w("#k_menor").value:
            args = ["mkv", "--menor"]
        else:
            tits = sorted(self.w("#k_titulos").selected)
            if not tits:
                self.notify("Marque pelo menos um título.", severity="warning")
                return
            args = ["mkv", "-t", ",".join(map(str, tits))]
        self.inicia("Convertendo para MKV", args + origem)

    def inicia(self, nome, args):
        if self.ocupado():
            return
        le_drive = args[0] in ("rip-cd", "iso") or (args[0] == "mkv" and "--" not in args)
        if self.tocando_cd() and le_drive:
            self.para_musica()
            self.notify("Parei o CD para liberar o drive.")
        self.proc = subprocess.Popen([DISCO, *args], env=AMBIENTE, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", start_new_session=True)
        self.args_tarefa = args
        self.trava(True)
        self.w("#tarefa").add_class("ativa")
        self.w("#nome_tarefa").update(f"[b]{escape(nome)}[/]")
        self.w("#resta").update("começando")
        self.w("#log").clear()
        for b in ("#p_total", "#p_item"):
            self.w(b, ProgressBar).update(progress=0)
        self.w("#linha_item").display = False
        self.nome_tarefa = nome
        self.le_tarefa(self.proc)

    def trava(self, sim):
        for b in ("#b_cd", "#b_iso", "#b_mkv"):
            self.w(b).disabled = sim

    @work(thread=True, group="tarefa")
    def le_tarefa(self, proc):
        final = None
        for linha in proc.stdout:
            try:
                d = json.loads(linha)
            except ValueError:
                d = {"ev": "msg", "texto": linha.rstrip()}
            if d.get("ev") in ("fim", "erro", "cancelado"):
                final = d
            self.call_from_thread(self.evento, d)
        proc.wait()
        self.call_from_thread(self.acabou, final or {"ev": "erro", "texto": "a tarefa parou de repente"})

    def evento(self, d):
        if d["ev"] == "prog":
            self.w("#p_total", ProgressBar).update(progress=d["frac"] * 100)
            tem = d.get("frac_item") is not None
            self.w("#linha_item").display = tem
            if tem:
                self.w("#p_item", ProgressBar).update(progress=d["frac_item"] * 100)
            item = f"  [dim]{escape(d['item'])}[/]" if d["item"] else ""
            self.w("#nome_tarefa").update(f"[b]{escape(self.nome_tarefa)}[/]{item}")
            self.w("#resta").update(f"passou {tempo(d['seg'])}, faltam {tempo(d['resta'])}")
        elif d["ev"] == "msg":
            self.w("#log").write(escape(d["texto"]))

    def acabou(self, d):
        self.proc = None
        cor, texto = {"fim": ("green", d.get("texto", "")), "cancelado": ("yellow", "Tarefa cancelada."),
                      "erro": ("red", d.get("texto", ""))}[d["ev"]]
        self.w("#log").write(f"[b {cor}]{escape(texto)}[/]"
                                     + (f"\n{escape(d['caminho'])}" if d.get("caminho") else ""))
        self.w("#resta").update({"fim": "concluído", "cancelado": "cancelado"}.get(d["ev"], "erro"))
        if d["ev"] == "fim":
            self.w("#p_total", ProgressBar).update(progress=100)
        self.notify(escape(texto), severity={"fim": "information", "cancelado": "warning"}.get(d["ev"], "error"),
                    timeout=10)
        if d["ev"] != "cancelado" and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-a", "Discos", self.nome_tarefa, texto],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if self.args_tarefa[:1] == ["rip-cd"]:  # o álbum novo (ou parcial) aparece em Álbuns
            self.le_biblioteca()
        # devolve os botões conforme o que há no drive e nas listas
        self.w("#b_cd").disabled = not self.edicoes
        self.w("#b_iso").disabled = self.info["tipo"] not in ("dvd", "dados")
        menor = self.w("#k_menor").value
        self.w("#b_mkv").disabled = not (menor or self.w("#k_titulos").option_count)
        self.atualiza_origens()
        self.vigia()

    # ---------- programas ----------

    @on(Button.Pressed, "#b_deps")
    @work(thread=True, group="deps", exclusive=True)
    def le_deps(self):
        ev, erro = roda_json("deps")
        linhas = [f"[green]✔[/] [b]{i['nome']}[/]  {i['para']}" if i["ok"] else
                  f"[red]✘[/] [b]{i['nome']}[/]  {i['para']}\n     [cyan]{i['como']}[/]"
                  for i in ev.get("itens", [])]
        self.call_from_thread(self.w("#d_lista").update, "\n\n".join(linhas) or escape(erro))


if __name__ == "__main__":
    Discos().run()
