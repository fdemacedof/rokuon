"""Interface de terminal do disco. Cada tarefa roda o script `disco` em modo JSON."""
import fcntl
import importlib.machinery
import importlib.util
import json
import os
import random
import re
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
from textual.message import Message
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
    ("reproduzir", "reproduzir", [("disco", "◉", "disco no drive")]),
    ("biblioteca", "catálogo", [("albuns", "♫", "álbuns"), ("assistir", "▶", "videoteca")]),  # + as playlists e "Nova playlist"
    ("ferramentas", "ferramentas", [("cd", "♪", "CD → FLAC"), ("iso", "◉", "disco → ISO"),
                                    ("mkv", "▦", "DVD → MKV"), ("deps", "⚙", "programas")]),
    ("config", "configurações", [("cores", "◐", "cores"), ("fonte", "A", "fonte")]),
]
SOLTOS = [("ajuda", "?", "ajuda")]

LOGO = next((s for s in (Path(__file__).resolve().parent / "debian" / "rokuon.svg",
                         Path("/usr/share/icons/hicolor/scalable/apps/rokuon.svg")) if s.exists()), None)
# (id, nome, família no fontconfig, pacote): as duas primeiras vêm com o ROKUON, as outras são recomendadas
FONTES = [("glasstty", "Glass TTY VT220", "Glass TTY VT220", "fonts-glasstty"),
          ("3270", "IBM 3270", "IBM 3270", "fonts-3270"),
          ("spleen", "Spleen", "Spleen 8x16", "fonts-spleen"),
          ("unifont", "GNU Unifont", "Unifont", "fonts-unifont"),
          ("ocra", "OCR-A", "OCRA", "fonts-ocr-a"),
          ("plex", "IBM Plex Mono", "IBM Plex Mono", "fonts-ibm-plex")]


def familias_instaladas():
    try:
        r = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return {f.strip() for linha in r.stdout.splitlines() for f in linha.split(",")}
ACOES_MENU = ("nova_pl", "importar", "importar_iso", "importar_mus")  # itens que fazem algo, sem página
GRAVADO = "[bold #ffffff on #2a5db0]主[/] "  # 主 (dono): gravado por você com o ROKUON, um ícone azul reduzido
VISUAIS = [("barras", "barras do áudio"), ("logo", "disco girando"), ("nada", "nenhuma")]

# painéis que se recolhem e mudam de largura (arrastando as divisórias); fica salvo na configuração
LAYOUT = {"menu": None, "menu_oculto": False, "lista": None, "lista_oculta": False,
          "capa": None, "capa_oculta": False}

# paletas completas, todas em cores sólidas: (id, nome, fundo, borda, texto, destaque)
PALETAS = [
    ("3270", "mainframe", "#151515", "#00c0c0", "#00e000", "#0050c0"),
    ("padrao", "padrão", "#121212", "#0178d4", "#e0e0e0", "#0178d4"),
    ("grafite", "grafite", "#1d1f21", "#6b6b6b", "#d8d8d8", "#5a6b7d"),
    ("ambar", "âmbar", "#14100a", "#e0a526", "#f2c66d", "#9c6a0e"),
    ("vt220", "VT220 âmbar", "#0d0800", "#ffb000", "#ffb000", "#b37a00"),
    ("fosforo", "fósforo", "#0a120c", "#3fae6b", "#9be3b0", "#2e7d4f"),
    ("p1", "fósforo P1", "#020a04", "#33ff66", "#33ff66", "#1f9e40"),
    ("ciano_crt", "ciano CRT", "#03121a", "#00e5ff", "#7df9ff", "#008ba3"),
    ("artico", "ártico", "#2e3440", "#88c0d0", "#e5e9f0", "#5e81ac"),
    ("terra", "terra", "#282828", "#d79921", "#ebdbb2", "#98694a"),
    ("petroleo", "petróleo", "#002b36", "#268bd2", "#93a1a1", "#2aa198"),
    ("noturno", "noturno", "#1e1b2e", "#bd93f9", "#f8f8f2", "#7c5cc4"),
    ("vinho", "vinho", "#1c1014", "#d4638f", "#f0dce3", "#a33b62"),
    ("oceano", "oceano", "#0e1525", "#2bb3c0", "#cfe3f0", "#1f6f9e"),
    ("ameixa", "ameixa", "#1e1428", "#c07ad6", "#eadcf2", "#8a4fa8"),
    ("cafe", "café", "#241a12", "#c8955c", "#efe0c8", "#8a5a2e"),
    ("mono", "preto e branco", "#000000", "#ffffff", "#ffffff", "#5a5a5a"),
    ("papel", "papel", "#f2efe8", "#8a7f6a", "#2b2620", "#8c3b2e"),
    ("neve", "neve", "#fafafa", "#9a9a9a", "#1e1e1e", "#0178d4"),
    ("creme", "creme", "#fbf3dc", "#b08a3e", "#3b2a1e", "#a0522d"),
]
# ajustes avulsos: (nome, cor)
BORDAS = [("azul", "#0178d4"), ("azul-claro", "#5aa9e6"), ("anil", "#3f51b5"), ("ciano", "#2bb3c0"),
          ("ciano CRT", "#00e5ff"), ("turquesa", "#1abc9c"), ("verde-água", "#5fd3b4"), ("verde", "#3fae6b"),
          ("fósforo verde", "#33ff66"), ("limão", "#a5d63f"), ("oliva", "#8a9a3b"), ("âmbar", "#e0a526"),
          ("fósforo âmbar", "#ffb000"), ("ouro", "#d4af37"), ("laranja", "#f28c28"), ("coral", "#f27059"),
          ("vermelho", "#d9534f"), ("carmim", "#a4161a"), ("rosa", "#d4638f"), ("magenta", "#c2185b"),
          ("lilás", "#9b7fd4"), ("violeta", "#7e57c2"), ("gelo", "#88c0d0"), ("branco", "#d8d8d8"),
          ("prata", "#a8a8a8"), ("cinza", "#6b6b6b"), ("chumbo", "#3c3c3c"), ("areia", "#8a7f6a"),
          ("bronze", "#a97142"), ("ferrugem", "#b7410e")]
FUNDOS = [("grafite", "#121212"), ("fumaça", "#151515"), ("quase preto", "#0c0c0c"), ("preto", "#000000"), ("carvão", "#1d1f21"), ("chumbo", "#2a2a2a"),
          ("ardósia", "#2e3440"), ("azul-noite", "#0e1525"), ("marinho", "#0b1a33"), ("petróleo", "#002b36"),
          ("ciano escuro", "#03121a"), ("musgo", "#111a14"), ("floresta", "#0f1f17"), ("fósforo", "#020a04"),
          ("oliva escuro", "#1a1c10"), ("âmbar escuro", "#14100a"), ("sépia", "#1e1912"), ("café", "#241a12"),
          ("ferrugem escura", "#2a160f"), ("vinho", "#1c1014"), ("ameixa", "#1e1428"), ("berinjela", "#24142b"),
          ("terra", "#282828"), ("papel", "#f2efe8"), ("creme", "#fbf3dc"), ("areia", "#ece4d4"),
          ("gelo", "#eef3f7"), ("cinza claro", "#dcdcdc"), ("neve", "#fafafa")]
TEXTOS = [("claro", "#e0e0e0"), ("branco", "#ffffff"), ("gelo", "#e5e9f0"), ("prata", "#c0c0c0"),
          ("creme", "#ebdbb2"), ("âmbar", "#f2c66d"), ("fósforo âmbar", "#ffb000"), ("ouro", "#e8c547"),
          ("salmão", "#f4a582"), ("rosa", "#f0dce3"), ("lilás", "#c9b6f2"), ("azul-claro", "#9ecbff"),
          ("ciano", "#a6e3f0"), ("ciano CRT", "#7df9ff"), ("verde", "#9be3b0"), ("fósforo verde", "#33ff66"),
          ("cinza", "#93a1a1"), ("sépia", "#2b2620"), ("café", "#3b2a1e"), ("marinho", "#10243e"),
          ("escuro", "#1e1e1e")]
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
VERSAO = "1.1"
README = "https://github.com/fdemacedof/rokuon"
# o manual, no estilo dos detonados antigos: texto puro, até 78 colunas
AJUDA = r"""
==============================================================================
     .-''''''-.
   .'  .----.  '.       ____    ___   _  __ _   _   ___   _   _
  /   /  ()  \   \     |  _ \  / _ \ | |/ /| | | | / _ \ | \ | |
 |   |  録音  |   |    | |_) || | | || ' / | | | || | | ||  \| |
  \   \      /   /     |  _ < | |_| || . \ | |_| || |_| || |\  |
   '.  '----'  .'      |_| \_\ \___/ |_|\_\ \___/  \___/ |_| \_|
     '-......-'
                                 toca · grava · cataloga CDs e DVDs
==============================================================================
  MANUAL DE USO                                              versão {VERSAO}
  録音 (rokuon) = gravação
==============================================================================

  ÍNDICE
  ------
  [01] INTRODUÇÃO
  [02] A TELA
  [03] CATÁLOGO
  [04] PLAYER
  [05] REPRODUZIR
  [06] GRAVAR E CONVERTER
  [07] CONFIGURAÇÕES
  [08] TECLAS
  [09] PROGRAMAS EXTERNOS
  [10] QUAL FORMATO ESCOLHER?
  [11] MAIS INFORMAÇÕES

==============================================================================
  [01] INTRODUÇÃO
==============================================================================

  O ROKUON lê, grava e cataloga CDs e DVDs. Toca CDs e os álbuns já
  gravados, grava CDs em FLAC, copia discos para ISO e converte DVDs
  para MKV. A coleção mora na sua pasta de músicas; as ISOs, na pasta
  de vídeos.

  Duas formas de abrir:
    rokuon   janela própria, com as capas em imagem e a tela de CRT
    disco    a mesma interface direto no terminal, capas em blocos

==============================================================================
  [02] A TELA
==============================================================================

  ESQUERDA   o menu, em grupos: Reproduzir, Catálogo, Ferramentas,
             Configurações e Ajuda. Enter abre um grupo e fecha o outro.
  CANTO      a caixinha do drive (a bolinha fica vermelha sem drive):
               drive 入 ON     drive ligado, sem disco
               drive 切 OFF    drive não detectado
               drive │ título  com disco (o título rola se não couber)
  CENTRO     a página escolhida no menu.
  EMBAIXO    a faixa tocando e, durante uma tarefa, o progresso.
  RODAPÉ     as teclas que valem onde o cursor está.

  Arrumar a tela: arraste as divisórias entre o menu, a lista de álbuns
  e a capa. Arrastar até o fim (ou clique duplo na divisória) recolhe o
  painel. F2, F3 e F4 fazem o mesmo pelo teclado. Fica salvo.

  Com um CD ou DVD no drive, o ROKUON abre em Reproduzir; sem disco,
  abre no Catálogo. Itens que precisam de disco ficam apagados no menu.

==============================================================================
  [03] CATÁLOGO
==============================================================================

  --- Álbuns ---
  Cada disco da pasta de músicas aparece num cartão: título, artista e
  ano · faixas · duração. 主 (dono) marca o que você gravou com o ROKUON.
  Ao entrar num álbum, a lista se recolhe para dar espaço; Esc traz de
  volta.

  No álbum: Tocar, Ficha técnica, + Playlist e Remover (Del no cartão),
  que manda a pasta do álbum para a lixeira. A ficha junta o MusicBrainz
  (achado pelo id gravado no FLAC ou, num álbum importado, pelo nome),
  outras edições do mesmo disco e as tags dos arquivos (COMPOSER...).

  --- Ficha dos seus discos ---
  Nos discos que você gravou (主), a ficha tem "editar ficha": escolha o
  disco inteiro ou uma faixa, escreva o papel (composição, piano...) e os
  nomes. Vale na frente do MusicBrainz e fica guardado, um arquivo por
  disco, em ~/.local/share/rokuon/fichas/ - o começo de uma base própria.
  Enter numa faixa toca a partir dela; s toca só ela; + põe numa
  playlist. A faixa tocando fica num retângulo com scan de TV antiga.

  --- Capas ---
  Clique na capa (ou c) para ver a imagem inteira. Sem capa, a caixa
  mostra "↑ inserir capa": clique e escolha um JPEG ou PNG. C troca.
  A capa vai para a pasta do álbum.

  --- Importar ---
  "↑ Importar álbum", no grupo Catálogo do menu (ou "↑ importar", com o
  catálogo vazio), copia a pasta de um álbum em FLAC para a pasta de
  músicas. Os nomes vêm das tags, quando existem:
      Músicas/<artista>/<álbum> (<ano>)/07 - <título>.flac
  Sem capa na pasta, usa a que estiver embutida nos FLACs. O que já
  existe é pulado. Só FLAC, por ora. "↑ Importar ISO", embaixo de Álbuns,
  faz o mesmo com os FLACs de dentro de uma ISO (disco de dados).

  --- Videoteca ---
  As ISOs e MKVs da pasta de vídeos, em cartões como os álbuns: título e
  ano tirados do nome do arquivo, tipo e tamanho, e a capa: o pôster vem
  da Wikipedia pelo título e ano (sem ano, só se não houver dúvida); dá
  para clicar nela e escolher, e uma imagem com o nome do vídeo também vale.
  Enter (ou [ ▶ assistir ]) assiste; "↑ importar" copia um de outro
  lugar; remover (ou Del) manda para a lixeira. 主 nas ISOs gravadas aqui.

  --- Playlists ---
  Arquivos .m3u8 comuns, que qualquer tocador lê. "+ Nova playlist" no
  menu cria uma; o + ao lado de cada faixa põe nela. Na playlist: Tocar,
  random, Renomear e Remover (ou Del sobre ela no menu), que manda a
  playlist para a lixeira; as músicas ficam. Del numa faixa tira ela da
  playlist; Alt+↑↓ muda a ordem.

==============================================================================
  [04] PLAYER
==============================================================================

  Ao tocar algo, o menu se recolhe e o player ocupa a tela. Esc volta;
  t (ou "Tocando agora" no menu, ou clicar na faixa embaixo) abre de novo.

  O visor do videocassete:
      ╔══════════════════════════════════╗
      ║ ▶ 再生        07   01:07 / 04:05 ║      ▶ 再生     tocando
      ╚══════════════════════════════════╝      ▮▮ 一時停止 pausado
      [ ◀◀ ]  [ ▶ ]  [ ▮▮ ]  [ ■ ]  [ ▶▶ ]

  A barra embaixo do visor é clicável: pula para aquele ponto.
  Créditos da faixa vêm do MusicBrainz. v troca a visualização: barras
  do áudio, o disco do ROKUON girando ou nenhuma.

  A fila (もうすぐ, "logo mais") mostra o que vem e quanto falta.
  再生中 marca a faixa que está tocando; Enter em outra pula para ela.
  Álbuns tocam na ordem; random existe só nas playlists (tecla a).

==============================================================================
  [05] REPRODUZIR
==============================================================================

  Com um CD ou DVD no drive, Reproduzir mostra o disco; enquanto algo
  toca, "Tocando agora" abre o player.

  --- Disco no drive ---
  CD: vira um álbum como os do catálogo, tocado direto do disco.
  DVD: [ ▶ ] assiste; [ ↓ gravar ] oferece ISO, MKV ou ISO + MKV.
       Clique na capa (ou Enter nela) para escolher uma imagem.
  Disco de dados (⊟): [ ↓ gravar ] faz a ISO, que vai para a Videoteca.

==============================================================================
  [06] GRAVAR E CONVERTER
==============================================================================

  --- CD → FLAC ---
  Escolha a edição (o MusicBrainz pode ter várias), confira artista e
  álbum, marque as faixas e ↓ gravar. Cada faixa é conferida com o
  índice do CD. Se parar no meio, rode de novo: o que existe é pulado.

  --- Disco → ISO ---
  Cópia exata do disco, com menus e extras. "Ignorar falhas" pula os
  trechos riscados, volta neles no fim e retoma se parar (mais lento).

  --- DVD → MKV ---
  Sem perda (MakeMKV): mantém vídeo, áudios, legendas e capítulos dos
  títulos marcados; leia os títulos antes. Menor (HandBrake): recomprime
  só o filme principal em H.265.

  --- O painel de tarefa ---
      Gravando 11 faixas  03 Tiruliruli                         3/11
      Total  ━━━━━━━━━━━━━━━━━━──────────────────────  42%  5:30
      Etapa  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━──────  78%  0:40
  Uma tarefa por vez; dá para navegar enquanto ela roda. F9 cancela.

==============================================================================
  [07] CONFIGURAÇÕES
==============================================================================

  --- Cores ---
  Temas prontos (VT220 âmbar, Fósforo P1, Ciano CRT...) ou cada parte
  ajustada: bordas, fundo e texto. "# hex" aceita qualquer cor; no tema,
  as quatro de uma vez: fundo borda texto destaque. "+ salvar tema
  atual" guarda a combinação; Del remove um tema salvo.

  --- Fonte ---
  Glass TTY VT220 ou IBM 3270 (as duas vêm junto); Spleen, GNU Unifont,
  OCR-A e IBM Plex Mono, se instaladas (o pacote recomenda). Vale para a
  janela do ROKUON; no terminal vale a fonte do terminal.

==============================================================================
  [08] TECLAS
==============================================================================

  TOCADOR                          LISTAS DE FAIXAS
  p        ▶ / ▮▮                  enter    toca a partir daqui
  [  ]     faixa anterior/próxima  s        só esta faixa
  shift ←→ volta/avança 10 s       +        põe numa playlist
  x        para                    c  C     abre/troca a capa
  a        random (playlist)       del      remove da playlist
  t        abre o player           alt+↑↓   muda a ordem
  v        visualização (player)

  TELA                             GERAL
  esc      menu / volta            f5       relê disco e pastas
  f2       menu lateral            f8       ejeta
  f3       lista de álbuns         f9       cancela a tarefa
  f4       capa
  ← → ↑ ↓  anda pela tela (painéis, botões, listas); clique também vale
  tab      muda de campo           ctrl+q   sai

==============================================================================
  [09] PROGRAMAS EXTERNOS
==============================================================================

  Ferramentas → Programas mostra o que falta (⚠). Para instalar:

    VLC         sudo apt install vlc
    MakeMKV     flatpak install --user flathub com.makemkv.MakeMKV
    HandBrake   sudo apt install handbrake-cli
    ddrescue    sudo apt install gddrescue

  DVDs comerciais costumam ser criptografados (CSS). Para tocá-los:
    sudo apt install libdvd-pkg

==============================================================================
  [10] QUAL FORMATO ESCOLHER?
==============================================================================

  FLAC           áudio do CD sem perda. Cerca de 250 a 350 MB por disco.
  ISO            cópia exata do disco, com menus e extras. 4 a 8 GB.
  MKV sem perda  só os títulos escolhidos, sem recomprimir. Rápido.
  MKV menor      recomprime em H.265. Demora mais, perde um pouco.

  DICA: para DVD, faça a ISO primeiro e converta a partir dela
  (ou use "↓ gravar → ISO + MKV"): o drive lê o disco uma vez só.

==============================================================================
  [11] MAIS INFORMAÇÕES
==============================================================================

  Código, instalação e novidades: {README}
  Licença GPL-3.0 ou posterior. Dados de discos e créditos: MusicBrainz.
  Capas: Cover Art Archive. Kanji do ícone: Noto Sans CJK JP (OFL).

==============================================================================
                                                          録音 ROKUON  EOF
==============================================================================
"""


FILHOS = set()  # consultas em andamento (ficha, títulos...): ao sair, são encerradas


def roda_json(*args):
    """Roda o disco e devolve (último evento útil, mensagem de erro)."""
    proc = subprocess.Popen([DISCO, *args], env=AMBIENTE, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    FILHOS.add(proc)
    try:
        saida, err = proc.communicate()
    finally:
        FILHOS.discard(proc)
    r = subprocess.CompletedProcess(proc.args, proc.returncode, saida, err)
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


def mmss2(seg):
    """Tempo no visor do videocassete: 01:07 (ou 1:02:07)."""
    seg = int(seg or 0)
    return f"{seg // 3600}:{seg % 3600 // 60:02d}:{seg % 60:02d}" if seg >= 3600 else f"{seg // 60:02d}:{seg % 60:02d}"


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
        pid, _, fundo, borda, texto, destaque = PALETAS[0]  # o tema padrão: Mainframe
        fundo = ANTIGOS.get(cfg.pop("fundo", None), fundo)
        borda = ANTIGOS.get(cfg.pop("borda", None), borda)
        if Color.parse(fundo).brightness > 0.5:
            texto = "#1e1e1e"
        cfg["cores"] = {"fundo": fundo, "borda": borda, "texto": texto, "destaque": destaque}
        cfg.setdefault("paleta", pid if (fundo, borda) == PALETAS[0][2:4] else "")
    pronto = next((x for x in PALETAS if x[0] == cfg.get("paleta")), None)
    if pronto:  # tema pronto vale pela definição atual (o Mainframe ganhou um fundo menos preto)
        cfg["cores"] = dict(zip(("fundo", "borda", "texto", "destaque"), pronto[2:]))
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
        Binding("enter", "select", "abrir", show=False),
        Binding("right", "direita", show=False),
        Binding("left", "esquerda", show=False),
        Binding("delete", "remove", "remover", show=False),
    ]

    def __init__(self, **kw):
        super().__init__(**kw)
        self.aberto, self.ids, self.apagados, self.playlists = "biblioteca", [], {"disco", "cd", "iso"}, []
        self.bloqueados = {"cd", "iso"}  # sem o disco certo no drive, nem abrem

    def grupo_de(self, pagina):
        if pagina.startswith("pl:") or pagina in ("nova_pl", "playlists", "importar", "importar_iso", "importar_mus"):
            return "biblioteca"
        if pagina == "agora":
            return "reproduzir"
        return next((g for g, _, itens in GRUPOS if any(p == pagina for p, _, _ in itens)), None)

    def itens(self, g, itens):
        """Itens de um grupo: (id, ícone, texto, nível). No Catálogo, cada ação fica recuada
        embaixo da sua coisa, e Playlists aparece sempre, mesmo sem nenhuma."""
        saida = [(pid, icone, f"[dim]{rotulo}[/]" if pid in self.apagados else rotulo, 0)
                 for pid, icone, rotulo in itens]
        if g == "reproduzir" and self.app.fila:
            saida.insert(0, ("agora", "♪", "tocando agora", 0))
        if g == "biblioteca":
            saida = [("albuns", "♫", "álbuns", 0), ("importar", "↑", "[dim]importar[/]", 1),
                     ("assistir", "▶", "videoteca", 0), ("importar_iso", "↑", "[dim]importar[/]", 1),
                     ("playlists", "≡", "playlists", 0)]
            for nome in self.playlists:
                curto = nome if cell_len(nome) <= 24 else set_cell_size(nome, 23) + "…"
                saida.append((f"pl:{nome}", "≡", escape(curto), 1))
            saida.append(("nova_pl", "+", "[dim]criar[/]", 1))
        return saida

    def largura_ideal(self):
        """Colunas para nenhum item ficar cortado, com qualquer grupo aberto (borda incluída)."""
        maior = 0
        for g, nome, itens in GRUPOS:
            maior = max(maior, cell_len(f"▾ {nome}"))
            for _, icone, texto, nivel in self.itens(g, itens):
                maior = max(maior, cell_len(f"  {'   ' * nivel}{icone}  {Text.from_markup(texto).plain}"))
        return maior + 4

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
                for pid, icone, texto, nivel in self.itens(g, itens):
                    self.add_option(f"  {'   ' * nivel}{icone}  {texto}")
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

    def on_mouse_down(self, e):
        """A borda direita do menu é alça: arrastar muda a largura, como a divisória."""
        if e.x >= self.outer_size.width - 1:
            e.stop()
            e.prevent_default()
            self.app.w("#div_menu", Divisor).comeca()

    def action_remove(self):
        """Del sobre uma playlist no menu remove a playlist."""
        i = self.atual()
        if i and i.startswith("pl:"):
            self.app.apaga_playlist(i[3:])

    def action_esquerda(self):
        i = self.atual()
        if i and i.startswith("g:"):
            self.alterna(i[2:], False)
        elif i and self.grupo_de(i):
            self.highlighted = self.ids.index(f"g:{self.grupo_de(i)}")


class Capa(Static, can_focus=True):
    """Caixa da capa. No terminal, a imagem é desenhada com blocos; na janela do ROKUON a
    caixa fica lisa e a janela põe a imagem de verdade por cima. `alvo` é o álbum ou DVD.
    Recebe foco (Tab): enter faz o mesmo que o clique."""
    alvo = None

    def mostra(self, celulas):
        self.set_class(not celulas, "vazia")
        if not celulas:
            self.update("[dim]↑ inserir capa[/]")
            return
        self.update(texto_celulas(celulas))

    def lisa(self):
        self.set_class(False, "vazia")
        self.update("")

    troca = False  # a do DVD: clique (ou enter) escolhe outra capa em vez de abrir a imagem

    def on_click(self):
        if self.alvo and self.alvo.get("capa") and not self.troca:
            self.app.ver_capa(self.alvo)
        else:
            self.app.escolhe_capa(self.alvo)

    def on_key(self, e):
        if e.key == "enter":
            e.stop()
            self.on_click()


class Divisor(Widget):
    """Divisória entre dois painéis: arrastar muda a largura; clique duplo recolhe ou abre.
    `alvo` é "menu", "lista" ou "capa". Sem `linha`, só aparece com o mouse em cima."""

    def __init__(self, alvo, linha=False, **kw):
        super().__init__(**kw)
        self.alvo, self.linha = alvo, linha
        self.arrastando, self.em_cima = False, False

    def render(self):
        car = "┃" if (self.arrastando or self.em_cima or self.linha) else " "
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
        self.comeca()

    def comeca(self):
        """Começa a arrastar (também chamado pela borda da caixa vizinha, que serve de alça)."""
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
    com as barras caindo devagar (e descendo até o chão quando a música pausa). A cor vai
    do destaque, embaixo, até perto da cor do texto, no alto."""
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
        cores = self.app.cfg["cores"]
        base, topo = Color.parse(cores["destaque"]), Color.parse(cores["texto"])
        saida = Text(no_wrap=True)
        for r in range(alt):
            if r:
                saida.append("\n")
            altura = alt - 1 - r  # 0 é o chão
            cor = base.blend(topo, 0.65 * altura / max(alt - 1, 1)).hex
            chao = altura == 0
            saida.append(" ".join(self.BLOCOS[max(1 if chao else 0, min(8, round(v * alt * 8) - altura * 8))]
                                  for v in vals), style=cor)
        return saida


def texto_celulas(celulas):
    """Células [caractere, frente, fundo] (capa ou logo em blocos) num texto do Rich."""
    t = Text(no_wrap=True)
    for n, linha in enumerate(celulas):
        if n:
            t.append("\n")
        for car, frente, fundo in linha:
            t.append(car, style=f"#{frente} on #{fundo}")
    return t


class Letreiro(Static):
    """Texto numa largura fixa; se não couber, rola devagar, como um letreiro."""

    def __init__(self, texto="", **kw):
        super().__init__(**kw)
        self.texto, self.pos = texto, 0

    def on_mount(self):
        self.set_interval(0.35, self._anda)

    def muda(self, texto):
        if texto != self.texto:
            self.texto, self.pos = texto, 0
            self.refresh()

    def _anda(self):
        if cell_len(self.texto) > self.size.width > 0:
            self.pos += 1
            self.refresh()

    def render(self):
        larg = self.size.width
        if not larg or cell_len(self.texto) <= larg:
            return Text(self.texto, no_wrap=True)
        volta = self.texto + "   ·   "
        k = self.pos % len(volta)
        return Text(set_cell_size(volta[k:] + volta[:k], larg), no_wrap=True)


class CaixaDrive(Horizontal):
    """O drive, no canto de baixo do menu: 入 ON, 切 OFF ou o título do disco rolando."""

    def compose(self) -> ComposeResult:
        yield Label("●", id="cx_led")
        yield Label("drive", id="cx_rotulo")
        yield Label("┃", id="cx_sep")
        yield Letreiro("…", id="cx_texto")

    def mostra(self, texto, disco=False, led="on"):
        """`led`: "on" (verde, drive ligado), "off" (vermelho, sem drive) ou "nada" (ainda lendo)."""
        self.query_one("#cx_sep").display = disco
        luz = self.query_one("#cx_led")
        luz.set_class(led == "off", "off")
        luz.set_class(led == "nada", "nada")
        self.query_one(Letreiro).muda(texto)

    def on_click(self, e):
        if e.x < self.outer_size.width - 1:
            self.app.vai_para("disco")
            self.app.entra_pagina("disco")

    def on_mouse_down(self, e):
        if e.x >= self.outer_size.width - 1:  # a borda direita também é alça do menu
            e.stop()
            self.app.w("#div_menu", Divisor).comeca()


class LogoDisco(Static):
    """O disco do ROKUON girando. Na janela fica liso e a janela desenha por cima; no
    terminal mostra os quadros em blocos que o motor prepara."""


class ListaTemas(OptionList):
    """Os temas: Del remove um tema salvo."""
    BINDINGS = [Binding("delete", "remove", "remover")]

    def action_remove(self):
        self.app.remove_tema(self.highlighted)


class BarraTocando(Horizontal):
    """A faixa tocando, embaixo. Clique abre o player."""

    def on_click(self):
        self.app.abre_tela_tocando()


class BarraTempo(ProgressBar):
    """Barra de tempo do player: clicar pula para aquele ponto da faixa."""

    def on_click(self, e):
        larg = self.size.width
        if larg:
            self.app.busca_fracao((e.screen_x - self.region.x) / larg)


class PaginaTocando(Vertical):
    """O player: capa grande, a faixa, controles, créditos, a visualização e a fila inteira.
    Abre no lugar das páginas, com o menu recolhido; Esc devolve tudo como estava."""
    BINDINGS = [
        Binding("escape", "app.fecha_tela_tocando", "voltar"),
        Binding("left_square_bracket", "app.anterior", "anterior"),
        Binding("right_square_bracket", "app.proxima", "próxima"),
        Binding("x", "app.parar", "parar"),
        Binding("v", "app.troca_visual", "visualização"),
    ]

    def on_resize(self):
        self.app.ajusta_np()

    def compose(self) -> ComposeResult:
        with Horizontal(id="np"):
            yield Capa(id="np_capa", classes="capa")
            with Vertical(id="np_lado"):
                yield Static(id="np_titulo", classes="titulo")
                yield Static(id="np_album", classes="nota")
                yield Static(id="np_artista")
                yield Static(id="np_visor")  # o visor do videocassete
                yield BarraTempo(total=100, show_percentage=False, show_eta=False, id="np_prog")
                with Horizontal(id="np_teclas"):
                    yield Button("[ ◀◀ ]", id="np_ant")
                    yield Button("[ ▶ ]", id="np_play")
                    yield Button("[ ▮▮ ]", id="np_pausa")
                    yield Button("[ ■ ]", id="np_stop")
                    yield Button("[ ▶▶ ]", id="np_prox")
                    yield Button("random", id="np_alea")
                yield Static(id="np_creditos")
                with Container(id="np_visual"):
                    yield Espectro(id="np_esp")
                    yield LogoDisco(id="np_logo")
                yield Label(id="np_fila_t", classes="nota")
                yield OptionList(id="np_fila", classes="lista")


class Abertura(Screen):
    """A arte do ROKUON ao abrir, nas cores do tema. Some sozinha, ou com qualquer tecla ou clique."""

    def __init__(self, arte):
        super().__init__()
        self.arte, self.fechada = arte, False

    def compose(self) -> ComposeResult:
        yield Static(self.arte, id="abertura_arte")

    def on_mount(self):
        self.set_timer(2.5, self.fecha)

    def on_key(self, e):
        e.stop()
        self.fecha()

    def on_click(self):
        self.fecha()

    def fecha(self):
        if not self.fechada and self.is_current:
            self.fechada = True
            self.app.pop_screen()


def arte_abertura(cores):
    """O logo do manual (disco + ROKUON), com o disco na cor da borda, as letras na de destaque
    e o kanji 録音 em vermelho, mais a versão e a autoria."""
    linhas = AJUDA.lstrip("\n").splitlines()[1:9]
    t = Text(no_wrap=True)
    for k, linha in enumerate(linhas):
        if k:
            t.append("\n")
        corte, larg = 0, 0  # 22 colunas de disco (os kanji ocupam duas cada)
        while corte < len(linha) and larg + cell_len(linha[corte]) <= 22:
            larg += cell_len(linha[corte])
            corte += 1
        disco, letras = linha[:corte], linha[corte:]
        if "録音" in disco:
            a, b = disco.split("録音")
            t.append(a, style=cores["borda"])
            t.append("録音", style="bold #ba3c5b")
            t.append(b, style=cores["borda"])
        else:
            t.append(disco, style=cores["borda"])
        t.append(letras, style=f"bold {cores['texto']}" if k < 7 else cores["borda"])
    t.append("\n\n")
    t.append(f"versão {VERSAO}".rjust(40) + "  ·  ", style=cores["texto"])
    t.append("by フェリペ・フェレイラ", style=f"bold {cores['texto']}")  # felipe ferreira
    return t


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


# setas que andam pela tela: nas páginas que rolam, as setas iriam para a rolagem
SETAS = [Binding(k, f"app.navega('{k}')", show=False) for k in ("left", "right")]


class Rolagem(VerticalScroll):
    """Página que rola: as setas andam entre os campos (a rolagem segue o foco). Com a própria
    página em foco (o manual), ↑ ↓ rolam."""
    BINDINGS = SETAS


class Cartao(Vertical):
    """Um disco da coleção numa caixinha fina: título em negrito, autor, o resto mais fraco."""

    def __init__(self, k, textos):
        super().__init__(classes="cartao")
        self.k, self.textos = k, textos

    def compose(self) -> ComposeResult:
        titulo, autor, resto = self.textos
        yield Static(titulo, classes="c_titulo")
        if autor:  # um vídeo sem ano no nome não deixa linha em branco
            yield Static(autor, classes="c_autor")
        yield Static(resto, classes="c_resto")

    def on_click(self):
        self.parent.destaca(self.k)
        self.parent.post_message(Colecao.Escolhido(self.parent, self.k))


class Colecao(VerticalScroll):
    """A coleção: um cartão por disco. ↑ ↓ escolhem; Enter (ou clique) entra no álbum."""
    BINDINGS = [
        Binding("up", "anda(-1)", show=False), Binding("down", "anda(1)", show=False),
        Binding("pageup", "anda(-5)", show=False), Binding("pagedown", "anda(5)", show=False),
        Binding("home", "vai(0)", show=False), Binding("end", "vai(-1)", show=False),
        Binding("enter", "escolhe", "abrir", key_display="enter"),
        Binding("delete", "remove", "remover"),
        Binding("left", "app.navega('left')", show=False), Binding("right", "app.navega('right')", show=False),
    ]

    class _Mensagem(Message):
        def __init__(self, colecao, k):
            super().__init__()
            self.colecao, self.k = colecao, k

        @property
        def control(self):  # deixa o @on escolher a coleção pelo id (#lista_albuns, #lista_videos)
            return self.colecao

    class Destacado(_Mensagem):
        pass

    class Escolhido(_Mensagem):
        pass

    class Remover(_Mensagem):
        pass

    highlighted = None

    def mostra(self, textos, k):
        self.remove_children()
        self.mount(*[Cartao(n, x) for n, x in enumerate(textos)])
        self.highlighted = None
        if textos:
            self.call_after_refresh(self.destaca, k, False)

    def destaca(self, k, avisa=True):
        cartoes = list(self.query(Cartao))
        if not cartoes:
            return
        k = max(0, min(k, len(cartoes) - 1))
        for c in cartoes:
            c.set_class(c.k == k, "ativo")
        self.scroll_to_widget(cartoes[k], animate=False)
        if k != self.highlighted:
            self.highlighted = k
            if avisa:
                self.post_message(self.Destacado(self, k))

    def action_anda(self, passo):
        self.destaca((self.highlighted or 0) + passo)

    def action_vai(self, k):
        self.destaca(k if k >= 0 else len(self.query(Cartao)) - 1)

    def action_escolhe(self):
        if self.highlighted is not None:
            self.post_message(self.Escolhido(self, self.highlighted))

    def action_remove(self):
        if self.highlighted is not None:
            self.post_message(self.Remover(self, self.highlighted))


class FaixasAlbum(OptionList):
    BINDINGS = [
        Binding("enter", "select", "tocar daqui", key_display="enter"),
        Binding("s", "so_esta", "só esta"),
        Binding("plus", "adiciona", "playlist"),
        Binding("c", "capa", "capa"),
        Binding("C", "troca_capa", "trocar capa", show=False),
        Binding("escape", "volta", "voltar"),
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
        Binding("c", "capa", "capa", show=False),
        Binding("C", "troca_capa", "trocar capa", show=False),
        Binding("delete", "tira", "remover"),
        Binding("alt+up", "move(-1)", "subir", show=False),
        Binding("alt+down", "move(1)", "descer", show=False),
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
                    yield Button("tocar", variant="primary", classes="b_tocar")
                    yield Button("ficha técnica", classes="b_ficha")
                    yield Button("+ playlist", classes="b_pl")
                    yield Button("remover", classes="b_remover")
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

    @on(Button.Pressed, ".b_remover")
    def _remover(self, e):
        e.stop()
        self.app.remove_album(self.album)

    @on(OptionList.OptionSelected, ".faixas")
    def _daqui(self, e):
        e.stop()
        self.app.toca_album_daqui(self, e.option_index)


class EditaFicha(ModalScreen):
    """Créditos escritos por quem gravou o disco: do disco inteiro ou de uma faixa."""
    BINDINGS = [Binding("escape", "dismiss(None)", "voltar"), Binding("delete", "tira", "remover", show=False)]

    def __init__(self, alb):
        super().__init__()
        self.alb = alb

    def compose(self) -> ComposeResult:
        alb = self.alb
        onde = [("disco inteiro", "geral")] + [(f"{x['n']:02d}  {x['titulo']}", f"{x['n']:02d}") for x in alb["faixas"]]
        with Vertical(id="caixa", classes="neutra editor"):
            yield Static(f"{GRAVADO}[b]ficha de {escape(alb['album'])}[/b]")
            yield Static("o que você escrever aparece na ficha e no player, na frente do MusicBrainz.", classes="nota")
            yield Select(onde, value="geral", allow_blank=False, id="ed_onde", classes="compacto")
            with Horizontal(classes="ed_linha"):
                yield Input(placeholder="papel (composição, piano, produção...)", id="ed_papel", classes="compacto")
                yield Input(placeholder="nomes", id="ed_nomes", classes="compacto")
            with Horizontal(classes="botoes"):
                yield Button("voltar", id="nao")
                yield Button("adicionar", variant="primary", id="ed_add")
            yield OptionList(id="ed_lista", classes="lista")

    def on_mount(self):
        self.mostra()
        self.query_one("#ed_papel").focus()

    def mostra(self):
        lista = self.query_one("#ed_lista", OptionList)
        lista.clear_options()
        self.itens = self.app.creditos_usuario_lista(self.alb)
        for onde, papel, nomes in self.itens:
            lista.add_option(f"[dim]{'disco' if onde == 'geral' else 'faixa ' + onde}[/]  {escape(papel)}  {escape(nomes)}")

    @on(Button.Pressed, "#ed_add")
    @on(Input.Submitted, "#ed_nomes")
    def adiciona(self):
        papel = self.query_one("#ed_papel", Input).value.strip()
        nomes = self.query_one("#ed_nomes", Input).value.strip()
        if not papel or not nomes:
            self.app.notify("escreva o papel e os nomes.", severity="warning")
            return
        onde = self.query_one("#ed_onde", Select).value
        self.app.grava_credito_usuario(self.alb, onde, papel, nomes)
        self.query_one("#ed_papel", Input).value = self.query_one("#ed_nomes", Input).value = ""
        self.query_one("#ed_papel").focus()
        self.mostra()

    @on(Input.Submitted, "#ed_papel")
    def _proximo(self):
        self.query_one("#ed_nomes").focus()

    def action_tira(self):
        lista = self.query_one("#ed_lista", OptionList)
        k = lista.highlighted
        if self.focused is lista and k is not None and k < len(self.itens):
            self.app.tira_credito_usuario(self.alb, *self.itens[k][:2])
            self.mostra()

    @on(Button.Pressed, "#nao")
    def _volta(self):
        self.dismiss(None)


class PainelVideo(Vertical):
    """Um vídeo da videoteca: a capa (pôster), o título, ano, tipo e tamanho, e os botões."""
    video = None

    def compose(self) -> ComposeResult:
        with Horizontal(classes="esq"):
            yield Capa(classes="capa")
            with Vertical(classes="info"):
                yield Static(classes="titulo nome")
                yield Static(classes="nota meta")
                yield Static(classes="nota arquivo")
                with Horizontal(classes="acoes"):
                    yield Button("▶ assistir", variant="primary", id="b_tocar")
                    yield Button("remover", id="b_remover_video")


class Confirma(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "dismiss(False)", "voltar")]

    def __init__(self, texto, sim, nao="voltar"):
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


class Pergunta(ModalScreen):
    """Escolha entre algumas opções (botões); esc ou voltar devolvem None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "voltar")]

    def __init__(self, texto, opcoes):
        super().__init__()
        self.texto, self.opcoes = texto, opcoes  # [(rótulo, valor)]

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa", classes="neutra"):
            yield Static(self.texto)
            with Horizontal(classes="botoes"):
                yield Button("voltar", id="nao")
                for k, (rotulo, _) in enumerate(self.opcoes):
                    yield Button(rotulo, variant="primary" if k == 0 else "default", id=f"op{k}")

    @on(Button.Pressed)
    def resposta(self, e):
        k = e.button.id[2:] if e.button.id.startswith("op") else None
        self.dismiss(self.opcoes[int(k)][1] if k is not None else None)


class PedeNome(ModalScreen):
    BINDINGS = [Binding("escape", "dismiss(None)", "voltar")]

    def __init__(self, texto, valor=""):
        super().__init__()
        self.texto, self.valor = texto, valor

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa", classes="neutra"):
            yield Static(self.texto)
            yield Input(self.valor, id="nome_novo")
            with Horizontal(classes="botoes"):
                yield Button("voltar", id="nao")
                yield Button("ok", variant="primary", id="sim")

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
    BINDINGS = [Binding("escape", "fecha", "fechar")]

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
    BINDINGS = [Binding("escape", "dismiss(None)", "fechar")]

    def __init__(self, texto, editavel=False):
        super().__init__()
        self.texto, self.editavel = texto, editavel

    def compose(self) -> ComposeResult:
        with Vertical(id="ficha"):
            with VerticalScroll(id="ficha_texto"):
                yield Static(self.texto)
            if self.editavel:  # só nos discos gravados aqui: a base própria começa por eles
                yield Static(f"{GRAVADO}você gravou este disco: complete a ficha com o que souber.")
                with Horizontal(classes="acoes"):
                    yield Button("editar ficha", variant="primary", id="b_editar_ficha")
            yield Static("[dim]fontes: você, MusicBrainz e as tags dos arquivos   esc fecha[/]")

    @on(Button.Pressed, "#b_editar_ficha")
    def _editar(self):
        self.dismiss("editar")

    def on_mount(self):
        self.query_one("#ficha_texto").focus()


def minuscula(s):
    """Primeira letra em minúscula (a interface é toda assim), menos em siglas como CD ou VT220."""
    w = s.split(" ", 1)[0]
    if not s or sum(c.isupper() for c in w) >= 2 or any(c.isdigit() for c in w):
        return s
    return s[:1].lower() + s[1:]


def texto_ficha(f):
    def linhas(pares):
        return [f"[dim]{escape(minuscula(p)).ljust(19)}[/]{escape(v)}" for p, v in pares]
    t = ["[b]ficha técnica[/b]", f"{escape(f.get('titulo', ''))}  [dim]{escape(f.get('artista', ''))}[/]", ""]
    t += linhas(f.get("dados", []))
    if f.get("geral"):
        t += ["", "[b]em todas as faixas[/b]"] + linhas(f["geral"])
    if f.get("faixas"):
        t += ["", "[b]faixa a faixa[/b]"]
        for x in f["faixas"]:
            t += [f"{x['n']}  {escape(x['titulo'])}"] + ["    " + l for l in linhas(x["creditos"])]
    return "\n".join(t)


class Discos(App):
    TITLE = "録音 ROKUON"  # rokuon: gravação
    SUB_TITLE = ""
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("p", "pausa", "▶ ▮▮"),
        Binding("left_square_bracket", "anterior", "anterior", show=False),
        Binding("right_square_bracket", "proxima", "próxima", show=False),
        Binding("shift+left", "busca(-10)", "volta 10 s", show=False),
        Binding("shift+right", "busca(10)", "avança 10 s", show=False),
        Binding("left", "navega('left')", show=False),
        Binding("right", "navega('right')", show=False),
        Binding("up", "vertical('up')", show=False, priority=True),
        Binding("down", "vertical('down')", show=False, priority=True),
        Binding("x", "parar", "parar", show=False),
        Binding("a", "aleatorio", "aleatório", show=False),
        Binding("f5", "reler", "reler"),
        Binding("f8", "ejetar", "ejetar"),
        Binding("f9", "cancelar", "cancelar tarefa"),
        Binding("escape", "menu", "menu"),
        Binding("t", "tela_tocando", "tocando", show=False),
        Binding("f2", "painel('menu')", "menu lateral", show=False),
        Binding("f3", "painel('lista')", "lista de álbuns", show=False),
        Binding("f4", "painel('capa')", "capa", show=False),
        Binding("ctrl+q", "sair", "sair", priority=True),
    ]
    CSS = """
    Screen { background: $background; layers: base flutuante; }
    ModalScreen { background: $background 60%; }  /* diálogos deixam o app à vista, escurecido */
    #lateral { width: 24; height: 1fr; background: $background; }
    #lateral > #menu { width: 100%; }
    #caixa_drive { height: 3; border: heavy $borda-suave; padding: 0 1; }
    #cx_led { width: auto; color: $success; margin-right: 1; }
    #cx_led.off { color: #d9534f; }
    #cx_led.nada { color: $text-muted; }
    #cx_rotulo { width: auto; color: $text-muted; margin-right: 1; }
    #cx_sep { width: auto; color: $borda-suave; margin-right: 1; }
    #cx_texto { width: 1fr; }
    #disco_nada .acoes { margin-top: 1; }
    #dvd_formatos { display: none; }
    #dvd_formatos.ativa { display: block; }
    #painel_video { padding-left: 2; height: 1fr; }
    PainelVideo > .esq { layout: horizontal; height: auto; }
    PainelVideo .info { width: 1fr; height: auto; margin-left: 3; }
    PainelVideo .acoes { margin-top: 1; }
    Divisor { width: 1; height: 1fr; color: $borda-suave; }
    Divisor.ativo { color: $borda; }
    .aviso { color: $warning; margin-bottom: 1; }
    #meio { height: 1fr; }
    #menu { height: 1fr; border: heavy $borda-suave; background: $background; padding: 0; }
    #menu:focus { border: heavy $borda; }
    #paginas { width: 1fr; height: 1fr; border: heavy $borda-suave; }
    .pagina { padding: 0 2; height: 100%; }
    .explica { color: $text-muted; margin-bottom: 1; }
    HeaderIcon { display: none; }
    .linha { height: 1; }
    .linha > Label { width: 10; }
    .linha > Input, .linha > Select { width: 1fr; }
    .opcao { height: 1; }
    .opcao Checkbox { width: auto; }
    .dica_lado { width: 1fr; margin-left: 2; display: none; }
    .dica_lado.ativa { display: block; }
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
    #tarefa { height: auto; max-height: 11; border: heavy $success; padding: 0 1; display: none; }
    #tarefa.ativa { display: block; }
    #topo { height: 1; }
    #nome_tarefa { width: 1fr; }
    #resta { width: auto; color: $text-muted; }
    .barra { height: 1; }
    .barra Label { width: 8; }
    .barra ProgressBar { width: 1fr; }
    .barra .t_barra { width: 7; color: $text-muted; text-align: right; }
    .barra Bar { width: 1fr; }
    #log { height: 4; }
    Confirma, Pergunta, PedeNome, Ficha, EditaFicha { align: center middle; }
    #caixa.editor { width: 90; max-width: 95%; }
    .editor .ed_linha { height: 1; margin-top: 1; }
    .editor #ed_papel { width: 2fr; margin-right: 2; }
    .editor #ed_nomes { width: 3fr; }
    .editor #ed_onde { margin-top: 1; }
    .editor #ed_lista { height: auto; max-height: 12; margin-top: 1; }
    #caixa { width: 60; max-width: 90%; height: auto; padding: 1 2; background: $surface; border: thick $error; }
    #caixa.neutra { border: heavy $borda; }
    #nome_novo { margin-top: 1; }
    #escolha { layer: flutuante; position: absolute; width: 34; height: auto; display: none;
               background: $surface; border: heavy $borda; padding: 0 1; }
    #escolha_lista { height: auto; max-height: 12; }
    #escolha_nome { display: none; height: 1; border: none; padding: 0 1; margin-top: 1; }

    .lista { border: none; background: $background; padding: 0; scrollbar-size-vertical: 1; }
    .lista:focus { border: none; }
    .faixas, #pl_faixas { text-wrap: nowrap; text-overflow: ellipsis; }
    .corpo { height: 1fr; }
    .lado { width: 30; height: 1fr; padding-right: 1; }
    .lado > .lista { height: 1fr; }
    Colecao { height: 1fr; background: $background; scrollbar-size-vertical: 1; padding-right: 1; }
    Colecao:focus { background-tint: transparent; }
    .cartao { height: auto; border: heavy $borda-suave; padding: 0 1; margin-bottom: 1; }
    .cartao.ativo { border: heavy $borda; }
    Colecao:focus .cartao.ativo { border: heavy $primary; }
    .cartao Static { height: auto; }
    .c_titulo { text-style: bold; }
    .c_resto { color: $foreground 72%; }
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
    .capa.vazia { border: heavy $borda-suave; content-align: center middle; text-align: center; }
    .capa.vazia:hover, .capa.vazia:focus { border: heavy $borda; color: $text; }
    .capa:focus { outline: tall $borda; }
    #painel_bib { padding-left: 2; }
    .vazio { display: none; width: 1fr; height: 1fr; align: center middle; }
    .vazio > * { width: auto; }
    .vazio .acoes { height: 1; margin-top: 1; }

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
    #cores_hex_linha { height: 1; margin-top: 1; display: none; }
    #cores_hex_linha.ativa { display: block; }
    #cores_hex_rotulo { width: auto; margin-right: 1; color: $text-muted; }
    #cores_hex { width: 1fr; }

    #tocando { height: 3; border: heavy $borda; padding: 0 1; display: none; }
    #tocando.ativa { display: block; }
    #bt_nome { width: 34; text-style: bold; }
    #bt_comp { width: 26; margin-left: 2; color: $text-muted; }
    #np_tempo { width: auto; margin: 0 2; }
    #np_barra { width: 30; }
    #np_barra Bar { width: 1fr; }
    #ficha { width: 90; max-width: 95%; height: auto; max-height: 90%; padding: 1 2; background: $surface; border: heavy $borda; }
    #ficha_texto { height: auto; max-height: 75vh; margin-bottom: 1; }
    Abertura { align: center middle; background: $background; }
    #abertura_arte { width: auto; height: auto; }

    #agora { padding: 1 2 0 2; }
    #np { height: 1fr; }
    #np_capa { margin-right: 4; }
    #np_lado { width: 1fr; height: 1fr; }
    #np_album { margin-top: 1; }
    #np_visor { height: 3; border: double $borda; padding: 0 1; margin-top: 1; text-style: bold; }
    #np_prog { width: 1fr; margin-top: 1; }
    #np_prog Bar { width: 1fr; }
    #np_teclas { height: 1; margin-top: 1; }
    #np_teclas Button { height: 1; min-width: 0; width: auto; border: none; padding: 0; margin-right: 2;
                        background: $background; color: $text; text-style: bold; }
    #np_teclas Button:hover { background: $surface; }
    #np_teclas Button.ativa { background: $primary; color: $background; }
    #np_teclas Button:focus { text-style: bold reverse; }
    #np_creditos { height: auto; margin-top: 1; }
    #np_visual { height: 8; margin-top: 1; }
    #np_esp { width: 1fr; height: 100%; }
    #np_logo { width: 16; height: 100%; }
    #np_fila_t { margin-top: 1; }
    #np_fila { height: 1fr; min-height: 3; text-wrap: nowrap; text-overflow: ellipsis; }
    #menu { text-wrap: nowrap; text-overflow: ellipsis; }
    #fonte_lista { height: auto; max-height: 8; margin-bottom: 1; }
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
        self.videoteca = []
        self.visual = self.cfg.get("visual") if self.cfg.get("visual") in dict(VISUAIS) else "barras"
        self.np_aberto, self.np_tam, self.np_antes, self.np_faixa = False, None, None, None
        self._esp = (None, None)  # (motor, ligado): o que foi pedido ao motor
        self.logo_tam, self.logo_quadros, self.logo_k, self._logo_enviado = None, {}, 0, None
        self._logo_mostrado, self._menu_com_fila, self._larg_fila = None, False, 0
        self.fase_scan, self.np_titulo_txt = 0, ""
        self.lista_auto = False  # lista de álbuns recolhida sozinha (fora dela, dentro de um álbum)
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
        with Horizontal(id="meio"):
            with Vertical(id="lateral"):
                yield Menu(id="menu")
                yield CaixaDrive(id="caixa_drive")
            yield Divisor("menu", id="div_menu")
            with ContentSwitcher(initial="albuns", id="paginas"):
                with Vertical(id="disco", classes="pagina"):
                    with ContentSwitcher(initial="disco_nada", id="disco_sw"):
                        with Vertical(id="disco_nada"):
                            yield Static("…", id="disco_msg")
                            with Horizontal(classes="acoes", id="dados_acoes"):
                                yield Button("↓ gravar", variant="primary", id="b_dados_gravar")
                        yield PainelAlbum(id="painel_cd")
                        with Horizontal(id="disco_dvd"):
                            yield Capa(id="dvd_capa", classes="capa")
                            with Vertical(id="dvd_info"):
                                yield Static(id="dvd_titulo", classes="titulo")
                                yield Static(id="dvd_meta", classes="nota")
                                with Horizontal(classes="acoes"):
                                    yield Button("▶", variant="primary", id="b_dvd_ver")
                                    yield Button("↓ gravar", id="b_dvd_gravar")
                                with Horizontal(classes="acoes", id="dvd_formatos"):
                                    yield Button("ISO", id="b_dvd_iso")
                                    yield Button("MKV", id="b_dvd_mkv")
                                    yield Button("ISO + MKV", id="b_dvd_ambos")
                with Horizontal(id="assistir", classes="pagina corpo"):
                    with Vertical(classes="lado", id="lado_videos"):
                        yield Colecao(id="lista_videos")
                    yield Divisor("lista", linha=True, id="div_videos")
                    yield PainelVideo(id="painel_video")
                    with Vertical(id="vt_vazia", classes="vazio"):
                        yield Static("videoteca vazia", classes="titulo")
                        yield Static("insira um disco para gravar ↓", classes="nota")
                        with Horizontal(classes="acoes"):
                            yield Button("↑ importar", id="b_importar_iso2")
                with Horizontal(id="albuns", classes="pagina corpo"):
                    with Vertical(classes="lado"):
                        yield Colecao(id="lista_albuns")
                    yield Divisor("lista", linha=True, id="div_lista")
                    yield PainelAlbum(id="painel_bib")
                    with Vertical(id="cat_vazio", classes="vazio"):
                        yield Static("catálogo vazio", classes="titulo")
                        with Horizontal(classes="acoes"):
                            yield Button("↑ importar", id="b_importar")
                with Vertical(id="playlists", classes="pagina"):
                    with Vertical(classes="detalhe sem_lado"):
                        yield Static(id="pl_titulo", classes="titulo")
                        yield Static(id="pl_meta", classes="nota")
                        with Horizontal(classes="acoes"):
                            yield Button("+ criar", id="b_pl_criar")
                            yield Button("tocar", variant="primary", id="b_pl_tocar")
                            yield Button("random", id="b_pl_aleatorio")
                            yield Button("renomear", id="b_pl_renomear")
                            yield Button("remover", id="b_pl_apagar")
                        yield FaixasPlaylist(id="pl_faixas", classes="lista")
                with Rolagem(id="cd", classes="pagina"):
                    with Horizontal(classes="linha"):
                        yield Label("edição")
                        yield Select([], classes="compacto", prompt="coloque um CD de áudio", id="c_edicao")
                    with Horizontal(classes="linha"):
                        yield Label("artista")
                        yield Input(classes="compacto", id="c_artista")
                    with Horizontal(classes="linha"):
                        yield Label("álbum")
                        yield Input(classes="compacto", id="c_album")
                    yield Checkbox("ejetar no fim", id="c_ejetar", classes="compacto")
                    with Horizontal(classes="botoes"):
                        yield Button("↓ gravar", variant="primary", id="b_cd", disabled=True)
                        yield Button("todas / nenhuma", id="b_todas")
                    yield SelectionList(id="c_faixas")
                with Rolagem(id="iso", classes="pagina"):
                    yield Static(id="i_disco", classes="titulo")
                    with Horizontal(classes="opcao"):
                        yield Checkbox("ignorar falhas", id="i_resgate", classes="compacto")
                        yield Static("pula os trechos riscados, volta neles no fim e retoma se parar; mais lento",
                                     id="i_resgate_dica", classes="nota dica_lado")
                    yield Checkbox("ejetar no fim", id="i_ejetar", classes="compacto")
                    yield Static(id="i_espaco", classes="nota")
                    with Horizontal(classes="botoes"):
                        yield Button("↓ gravar", variant="primary", id="b_iso", disabled=True)
                with Rolagem(id="mkv", classes="pagina"):
                    with Horizontal(classes="linha"):
                        yield Label("origem")
                        yield Select([], classes="compacto", prompt="nenhum DVD ou ISO", id="k_origem")
                    with RadioSet(id="k_modo", classes="compacto"):
                        yield RadioButton("sem perda (MakeMKV)", value=True, id="k_semperda")
                        yield RadioButton("menor, H.265 (HandBrake)", id="k_menor")
                    with Horizontal(classes="botoes"):
                        yield Button("converter", variant="primary", id="b_mkv", disabled=True)
                        yield Button("ler títulos", id="b_titulos")
                    yield Static("escolha a origem e leia os títulos.", id="k_aviso", classes="nota")
                    yield SelectionList(id="k_titulos")
                with Rolagem(id="deps", classes="pagina"):
                    yield Static(id="d_lista")
                    with Horizontal(classes="botoes"):
                        yield Button("verificar de novo", id="b_deps")
                with Vertical(id="cores", classes="pagina"):
                    with Horizontal(id="cores_corpo"):
                        with Vertical(classes="paleta larga"):
                            yield Label("temas", classes="titulo")
                            yield ListaTemas(id="cores_paleta", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label("bordas", classes="titulo")
                            yield OptionList(id="cores_borda", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label("fundo", classes="titulo")
                            yield OptionList(id="cores_fundo", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label("texto", classes="titulo")
                            yield OptionList(id="cores_texto", classes="lista")
                    with Horizontal(id="cores_hex_linha"):
                        yield Label(id="cores_hex_rotulo")
                        yield Input(id="cores_hex", classes="compacto")
                with Vertical(id="fonte", classes="pagina"):
                    yield OptionList(id="fonte_lista", classes="lista")
                    yield Static(id="fonte_nota", classes="nota")
                with Rolagem(id="ajuda", classes="pagina"):
                    yield Static(escape(AJUDA.lstrip("\n")).replace("{VERSAO}", VERSAO).replace(
                        "{README}", "[@click=app.abre_readme]github.com/fdemacedof/rokuon[/]"), id="manual")
                yield PaginaTocando(id="agora", classes="pagina")
        with BarraTocando(id="tocando"):
            yield Letreiro(id="bt_nome")
            yield Letreiro(id="bt_comp")
            yield Label("", id="np_tempo")
            yield ProgressBar(total=100, show_percentage=False, show_eta=False, id="np_barra")
        with Vertical(id="tarefa"):
            with Horizontal(id="topo"):
                yield Label("", id="nome_tarefa")
                yield Label("", id="resta")
            with Horizontal(classes="barra"):
                yield Label("total")
                yield ProgressBar(total=100, show_eta=False, id="p_total")
                yield Label("", id="t_total", classes="t_barra")
            with Horizontal(classes="barra", id="linha_item"):
                yield Label("etapa")
                yield ProgressBar(total=100, show_eta=False, id="p_item")
                yield Label("", id="t_item", classes="t_barra")
            yield RichLog(id="log", wrap=True, markup=True, max_lines=200)
        yield Footer()
        yield EscolhaPlaylist(id="escolha")

    def on_mount(self):
        if os.environ.get("ROKUON_JANELA"):
            try:
                self.ponte = Ponte(os.environ["ROKUON_JANELA"],
                                   lambda d: self.call_from_thread(self.msg_janela, d))
                self.set_interval(0.15, self.sincroniza_capa)
                cores = self.cfg["cores"]  # a janela abriu com a configuração gravada: acerta já
                self.ponte.manda(fundo=cores["fundo"], texto=cores["texto"])
            except OSError:
                self.ponte = None
        if self.ponte:  # a barra da janela já mostra o nome: sem repetir logo abaixo
            self.screen_stack[0].query_one(Header).display = False
        self.set_interval(0.12, self.gira_logo)
        self.set_interval(0.08, self.anda_scan)
        try:  # título da aba do terminal (na janela própria, o GTK já cuida disso)
            self._driver.write(f"\x1b]2;{self.TITLE}\x07")
        except Exception:
            pass
        menu = self.w("#menu", Menu)
        menu.monta("albuns")
        menu.focus()
        capa_dvd = self.w("#dvd_capa", Capa)
        capa_dvd.troca = True
        self.atualiza_caixa_drive()
        self.videos = disco.pasta_xdg("VIDEOS")
        self.musicas = disco.pasta_xdg("MUSIC")
        self.monta_cores()
        self.monta_fontes()
        self.ajusta_layout()
        for p in self.paineis():
            self.mostra_album(p, None)
        self.mostra_playlists()
        self.atualiza_origens()
        self.le_deps()
        self.le_biblioteca()
        self.vigia()
        self.set_interval(3, self.vigia)
        if not self.is_headless:  # nos testes automáticos (sem tela) não há abertura
            self.push_screen(Abertura(arte_abertura(self.cfg["cores"])))

    def on_unmount(self):
        if self.motor and self.motor.poll() is None:
            self.motor.terminate()
        for proc in list(FILHOS):  # uma busca de ficha pode levar meio minuto: não segura a saída
            proc.kill()

    def on_resize(self, e):
        self.ajusta_layout(e.size)  # self.size ainda pode ser o tamanho antigo aqui

    def ajusta_layout(self, tamanho=None):
        """Distribui o espaço: menu e lista do tamanho escolhido (ou recolhidos), capa do tamanho
        certo para a fonte, painel largo ou não."""
        W, H = tamanho or self.size
        lay = self.lay
        menu = self.w("#lateral")
        oculto = lay["menu_oculto"] or self.np_aberto
        menu.display = not oculto
        # sem largura escolhida (arrastando), a do item mais longo, até um quinto da janela;
        # 24 era o padrão antigo gravado na configuração e conta como "automático"
        auto = min(self.w("#menu", Menu).largura_ideal(), max(22, W // 5))
        escolhida = lay["menu"] if lay["menu"] not in (None, 24) and lay["menu"] >= 22 else None
        menu_w = 0 if oculto else max(22, min(escolhida or auto, W // 3))
        if menu_w:
            menu.styles.width = menu_w
        self.lado_w = lay["lista"] or max(24, min(40, round(W * 0.17)))  # cresce com a janela
        lado = self.w("#albuns .lado")
        sem_lista = lay["lista_oculta"] or self.lista_auto or (self.biblioteca_lida and not self.biblioteca)
        lado.display = not sem_lista
        lado.styles.width = self.lado_w
        lado_v = self.w("#lado_videos")
        lado_v.display = not lay["lista_oculta"] and bool(self.videoteca)
        lado_v.styles.width = self.lado_w
        base = W - menu_w - 1 - 2 - 4  # menu, divisória, borda das páginas, margem da página
        lista = 0 if sem_lista else self.lado_w
        self._larg_detalhe = base - lista - 3
        razao = self.razao or razao_celula()
        cab = 0 if self.ponte else 1
        alt = H - cab - 1 - 2 - 3  # cabeçalho, rodapé, bordas, tocador
        linhas = min(24, alt - 3)  # DVD: a caixa máxima é quadrada; a capa em pé ocupa a altura
        tam = (round(linhas * razao), linhas) if linhas >= 6 else None
        if tam != self.tam_dvd:
            self.tam_dvd = tam
            if self.dvd:
                self.mostra_capa(self.w("#dvd_capa", Capa), self.dvd, tam)
            pv = self.w("#painel_video", PainelVideo)
            if pv.video:
                self.mostra_capa(pv.query_one(Capa), pv.video, self.tam_poster())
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
                linhas = alt - 9  # do tamanho que a janela der (até 45% da largura, logo abaixo)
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
            # a coluna de dados tem a largura da capa, mas cabe ao menos os quatro botões
            p.query_one(".info").styles.width = max(cols if tam else 0, 56) if largo else "1fr"
            if tam != p.tam_capa:
                p.tam_capa = tam
                if p.album:
                    self.mostra_capa(p.query_one(".capa", Capa), p.album, tam)
        if self.w("#paginas").current == "agora":
            self.call_after_refresh(self.ajusta_np)
        self.call_after_refresh(self.marca_tocando)

    # ---------- painéis: recolher e mudar de largura ----------

    def arrasta(self, div, x):
        """Divisória arrastada até a coluna x da tela. Estreito demais recolhe o painel."""
        lay = self.lay
        if div.alvo == "menu":
            w = x - self.w("#meio").region.x
            if w < 12:
                lay["menu_oculto"] = True
            else:
                lay.update(menu_oculto=False, menu=max(22, min(w, 60)))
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

    def on_descendant_focus(self, _):
        """Fora da navegação da biblioteca (dentro de um álbum), a lista de álbuns se recolhe;
        volta ao voltar para ela ou para o menu."""
        f = self.focused
        if f is None or self.screen is not self.screen_stack[0]:
            return
        if any(isinstance(a, EscolhaPlaylist) for a in f.ancestors_with_self):
            return  # o menu flutuante do + não conta como sair do álbum
        self.w("#i_resgate_dica").set_class(f.id == "i_resgate", "ativa")
        painel = self.w("#painel_bib")
        dentro = f is not painel and any(a is painel for a in f.ancestors)
        auto = dentro and not self.lay["lista_oculta"]
        if auto != self.lista_auto:
            self.lista_auto = auto
            # depois do clique terminar: se o painel andasse entre apertar e soltar o botão, o
            # clique cairia em outro lugar (a capa vazia, por exemplo, não abria a escolha)
            self.set_timer(0.35, self.ajusta_layout)

    def action_vertical(self, direcao):
        """↑ ↓: dentro de uma lista, andam nela; na primeira (ou na última) linha, saem para o
        vizinho de cima (ou de baixo). Rolagens rolam; o resto anda pela tela."""
        f = self.focused
        sobe = direcao == "up"
        if isinstance(f, OptionList):
            k, n = f.highlighted, f.option_count
            na_borda = n == 0 or (sobe and (k is None or k == 0)) or (not sobe and k is not None and k >= n - 1)
            if not na_borda or isinstance(self.screen, ModalScreen) and not isinstance(f, Menu):
                (f.action_cursor_up if sobe else f.action_cursor_down)()
                return
        elif isinstance(f, Colecao):
            k = f.highlighted or 0
            if not ((sobe and k == 0) or (not sobe and k >= len(f.query(Cartao)) - 1)):
                f.action_anda(-1 if sobe else 1)
                return
        elif isinstance(f, RadioSet):
            (f.action_previous_button if sobe else f.action_next_button)()
            return
        elif isinstance(f, VerticalScroll) and not isinstance(f, Colecao):
            (f.scroll_up if sobe else f.scroll_down)()
            return
        self.action_navega(direcao)

    def action_navega(self, direcao):
        """Leva o foco ao vizinho mais próximo na direção da seta (menu, coleção, capa, botões,
        listas, campos), preferindo o que está alinhado. Com o manual em foco, ↑ ↓ rolam."""
        atual = self.focused
        if atual is None:
            self.w("#menu").focus()
            return
        if isinstance(atual, Rolagem) and direcao in ("up", "down"):
            (atual.scroll_up if direcao == "up" else atual.scroll_down)()
            return
        r = atual.region
        melhor, nota = None, None
        for w in self.screen.focus_chain:
            if w is atual or not w.region.area or not visivel(w) or atual in w.ancestors:
                continue
            s = w.region
            if direcao == "right":
                frente, lado = s.x - r.right, max(0, s.y - (r.bottom - 1), r.y - (s.bottom - 1))
            elif direcao == "left":
                frente, lado = r.x - s.right, max(0, s.y - (r.bottom - 1), r.y - (s.bottom - 1))
            elif direcao == "down":
                frente, lado = s.y - r.bottom, max(0, s.x - (r.right - 1), r.x - (s.right - 1))
            else:
                frente, lado = r.y - s.bottom, max(0, s.x - (r.right - 1), r.x - (s.right - 1))
            if frente < 0:  # não está naquela direção (ou está na mesma linha/coluna)
                continue
            n = max(frente, 0) + 3 * lado
            if nota is None or n < nota:
                melhor, nota = w, n
        if melhor is not None:
            melhor.focus()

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
        if self.np_aberto or not 0 <= e.option_index < len(menu.ids):
            return  # com o player aberto, o menu (recolhido) não troca a página
        i = menu.ids[e.option_index]
        if i == "playlists":
            self.w("#paginas").current = "playlists"
            primeira = menu.playlists[0] if menu.playlists else None
            if self.pl_nome not in menu.playlists or self.pl_nome is None:
                self.mostra_playlist(primeira)
        elif i.startswith("pl:"):
            self.w("#paginas").current = "playlists"
            if i[3:] != self.pl_nome:
                self.mostra_playlist(i[3:])
        elif not i.startswith("g:") and i not in ACOES_MENU and i not in menu.bloqueados:
            self.w("#paginas").current = i
            if i == "agora":
                self.call_after_refresh(self.ajusta_np)
                self.atualiza_tela(tudo=True)
        self.atualiza_espectro()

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
        if pagina == "importar":
            def escolheu(de):
                if de == "pasta":
                    self.importa()
                elif de == "iso":
                    self.importa_iso_musica()
            self.push_screen(Pergunta("importar de onde?", [("pasta", "pasta"), ("ISO", "iso")]), escolheu)
            return
        if pagina == "importar_iso":
            self.importa_iso()
            return
        if pagina == "importar_mus":
            self.importa_iso_musica()
            return
        if pagina == "nova_pl":
            self.nova_playlist()
            return
        if pagina == "agora":
            self.abre_tela_tocando()
            return
        if pagina.startswith("pl:"):
            pagina = "playlists"
        if pagina in self.w("#menu", Menu).bloqueados:
            return
        alvo = {
            "assistir": "#lista_videos" if self.videoteca else "#b_importar_iso2",
            "albuns": "#b_importar" if self.biblioteca_lida and not self.biblioteca else
                      "#painel_bib .faixas" if self.lay["lista_oculta"] else "#lista_albuns",
            "playlists": "#pl_faixas" if self.pl_faixas else None if self.pl_nome else "#b_pl_criar",
            "cores": "#cores_paleta",
            "fonte": "#fonte_lista",
            "ajuda": "#ajuda",
        }.get(pagina)
        if pagina == "disco":
            atual = self.w("#disco_sw").current
            alvo = "#painel_cd .faixas" if atual == "painel_cd" else "#b_dvd_ver" if atual == "disco_dvd" \
                else "#b_dados_gravar" if self.info.get("tipo") == "dados" else None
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
        if self.w("#cores_hex_linha").has_class("ativa"):
            self.fecha_hex()
            return
        if self.np_aberto:
            self.fecha_tela_tocando()
            return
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

    def temas(self):
        """Linhas da coluna Temas: os prontos, os salvos, a de colar em hex e a de salvar."""
        linhas = [("tema", pid, nome, (f, b, x, d)) for pid, nome, f, b, x, d in PALETAS]
        linhas += [("salvo", f"salvo:{s['nome']}", s["nome"], (s["fundo"], s["borda"], s["texto"], s["destaque"]))
                   for s in self.cfg.get("temas", [])]
        return linhas + [("hex", None, None, None), ("salvar", None, None, None)]

    def monta_cores(self):
        cores = self.cfg["cores"]
        lista = self.w("#cores_paleta", OptionList)
        lista.clear_options()
        self._temas = self.temas()
        for tipo, _, nome, cs in self._temas:
            if tipo == "hex":
                lista.add_option("[dim]#[/] hex")
            elif tipo == "salvar":
                lista.add_option("[b]+[/b] salvar tema atual")
            else:
                fundo, borda, texto, destaque = cs
                lista.add_option(f"[{texto} on {fundo}] Aa [/][{borda} on {fundo}]▌[/][{destaque} on {fundo}]██[/]"
                                 f"[on {fundo}] [/] {escape(nome)}")
        ids = [x[1] for x in self._temas]
        lista.highlighted = ids.index(self.cfg.get("paleta")) if self.cfg.get("paleta") in ids else None
        for chave, opcoes, id_ in COLUNAS_COR:
            lista = self.w(id_, OptionList)
            lista.clear_options()
            if chave == "texto":  # amostra de letra sobre o fundo atual
                lista.add_options([f"[{cor} on {cores['fundo']}]Aa[/]  {nome}" for nome, cor in opcoes])
            else:
                lista.add_options([f"[{cor}]████[/]  {nome}" for nome, cor in opcoes])
            lista.add_option("[dim]#[/] hex")
            self.marca_cor(chave)

    def marca_cor(self, chave):
        """Destaca na coluna a cor em uso (ou nada, se ela veio de um tema e não está na lista)."""
        _, opcoes, id_ = next(c for c in COLUNAS_COR if c[0] == chave)
        cores = [c.lower() for _, c in opcoes]
        atual = self.cfg["cores"][chave].lower()
        self.w(id_, OptionList).highlighted = cores.index(atual) if atual in cores else None

    def usa_cores(self, fundo, borda, texto, destaque, tema=""):
        self.cfg["paleta"] = tema
        self.cfg["cores"] = {"fundo": fundo, "borda": borda, "texto": texto, "destaque": destaque}
        self.aplica_cores()
        self.monta_amostras_texto()
        for chave, _, _ in COLUNAS_COR:
            self.marca_cor(chave)

    @on(OptionList.OptionHighlighted, "#cores_paleta")
    def escolhe_paleta(self, e):
        if e.option_index >= len(self._temas):
            return
        tipo, pid, _, cs = self._temas[e.option_index]
        if tipo in ("hex", "salvar") or pid == self.cfg.get("paleta"):
            return
        self.usa_cores(*cs, tema=pid)

    @on(OptionList.OptionSelected, "#cores_paleta")
    def acao_tema(self, e):
        tipo = self._temas[e.option_index][0]
        if tipo == "hex":
            self.pede_hex("tema", "fundo borda texto destaque:", " ".join(self.cfg["cores"][k] for k in
                                                                         ("fundo", "borda", "texto", "destaque")))
        elif tipo == "salvar":
            self.salva_tema()

    def salva_tema(self):
        def nomeado(nome):
            nome = (nome or "").strip()
            if not nome:
                return
            salvos = [s for s in self.cfg.get("temas", []) if s["nome"] != nome]
            self.cfg["temas"] = salvos + [{"nome": nome, **self.cfg["cores"]}]
            self.cfg["paleta"] = f"salvo:{nome}"
            grava_config(self.cfg)
            self.monta_cores()
            self.notify(f"tema {escape(nome)} salvo.")
        self.push_screen(PedeNome("nome:"), nomeado)

    def remove_tema(self, k):
        if k is None or k >= len(self._temas) or self._temas[k][0] != "salvo":
            return
        nome = self._temas[k][2]

        def resp(sim):
            if sim:
                self.cfg["temas"] = [s for s in self.cfg.get("temas", []) if s["nome"] != nome]
                if self.cfg.get("paleta") == f"salvo:{nome}":
                    self.cfg["paleta"] = ""
                grava_config(self.cfg)
                self.monta_cores()
        self.push_screen(Confirma(f"remover tema {escape(nome)}?", "remover"), resp)

    def pede_hex(self, alvo, rotulo, valor):
        """A linha de digitar cores em hex, embaixo das colunas: uma cor, ou as quatro de um tema."""
        self._hex_alvo = alvo
        self.w("#cores_hex_rotulo").update(rotulo)
        entrada = self.w("#cores_hex", Input)
        entrada.value = valor
        self.w("#cores_hex_linha").add_class("ativa")
        entrada.focus()

    @on(Input.Submitted, "#cores_hex")
    def recebe_hex(self, e):
        partes = e.value.replace(",", " ").split()
        try:
            cores = [Color.parse(x if x.startswith("#") else f"#{x}").hex for x in partes]
        except Exception:
            self.notify(f"erro: cor inválida ({escape(e.value)}); use #rrggbb.", severity="error")
            return
        alvo = self._hex_alvo
        if alvo == "tema":
            if len(cores) != 4:
                self.notify("erro: um tema tem quatro cores (fundo, borda, texto, destaque).", severity="error")
                return
            self.usa_cores(*cores)
            self.w("#cores_paleta", OptionList).highlighted = None
        else:
            if len(cores) != 1:
                self.notify("erro: uma cor só, como #e0a526.", severity="error")
                return
            self.cfg["cores"][alvo] = cores[0]
            self.cfg["paleta"] = ""
            self.w("#cores_paleta", OptionList).highlighted = None
            self.aplica_cores()
            if alvo == "fundo":
                self.monta_amostras_texto()
            self.marca_cor(alvo)
        self.fecha_hex()

    def fecha_hex(self):
        linha = self.w("#cores_hex_linha")
        if linha.has_class("ativa"):
            linha.remove_class("ativa")
            volta = {"tema": "#cores_paleta"}.get(getattr(self, "_hex_alvo", None),
                                                  f"#cores_{getattr(self, '_hex_alvo', 'borda')}")
            self.w(volta).focus()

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
        if e.option_index >= len(opcoes):
            return  # a linha "# hex"
        cor = opcoes[e.option_index][1]
        if cor.lower() == self.cfg["cores"][chave].lower():
            return  # é só a lista acompanhando o tema
        self.cfg["cores"][chave] = cor
        self.cfg["paleta"] = ""  # personalizada
        self.w("#cores_paleta", OptionList).highlighted = None
        self.aplica_cores()
        if chave == "fundo":
            self.monta_amostras_texto()

    @on(OptionList.OptionSelected, "#cores_borda")
    @on(OptionList.OptionSelected, "#cores_fundo")
    @on(OptionList.OptionSelected, "#cores_texto")
    def hex_da_coluna(self, e):
        chave, opcoes, _ = next(c for c in COLUNAS_COR if c[2] == f"#{e.option_list.id}")
        if e.option_index == len(opcoes):
            self.pede_hex(chave, f"{chave}:", self.cfg["cores"][chave])

    def action_abre_readme(self):
        try:
            subprocess.Popen(["xdg-open", README], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.notify("erro: xdg-open não encontrado.", severity="error")

    # ---------- fonte ----------

    def monta_fontes(self):
        lista = self.w("#fonte_lista", OptionList)
        lista.clear_options()
        instaladas = familias_instaladas()
        lista.add_options([nome if instaladas is None or familia in instaladas
                           else f"{nome}  [dim](não instalada: sudo apt install {pacote})[/]"
                           for _, nome, familia, pacote in FONTES])
        ids = [f[0] for f in FONTES]
        atual = self.cfg.get("fonte", "glasstty")
        lista.highlighted = ids.index(atual) if atual in ids else 0
        self.w("#fonte_nota").update("" if self.ponte else
                                     "rodando no terminal, vale a fonte do terminal: esta escolha muda a janela "
                                     "do ROKUON (atalho ROKUON ou comando rokuon).")
        self.w("#fonte_nota").display = not self.ponte

    @on(OptionList.OptionHighlighted, "#fonte_lista")
    def escolhe_fonte(self, e):
        escolha = FONTES[e.option_index][0]
        if escolha == self.cfg.get("fonte", "glasstty"):
            return
        self.cfg["fonte"] = escolha
        grava_config(self.cfg)
        if self.ponte:
            self.ponte.manda(fonte=escolha)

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
        self.atualiza_caixa_drive()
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
            self.w("#dvd_formatos").remove_class("ativa")
            sw.current = "disco_dvd"
        else:
            self.dvd = None
            self.w("#dvd_capa", Capa).alvo = None
            sw.current = "disco_nada"
            self.w("#disco_msg").update({
                "cd": f"♪ CD de áudio, {info.get('faixas')} faixas. Identificando no MusicBrainz...",
                "dados": f"disco: {escape(rotulo)}",
                "aberto": "bandeja aberta.",
                "lendo": "lendo",
                "sem drive": "drive não detectado.",
                "?": "…",
            }.get(tipo, "drive vazio. coloque um CD ou DVD para tocar."))
            self.w("#dados_acoes").display = tipo == "dados"
        menu = self.w("#menu", Menu)
        menu.bloqueados = ({"cd"} if tipo != "cd" else set()) | ({"iso"} if tipo not in ("dvd", "dados") else set())
        menu.apagados = menu.bloqueados | (set() if tipo in ("cd", "dvd") else {"disco"})
        menu.monta()
        if self.w("#paginas").current in menu.bloqueados:  # o disco saiu com a página aberta
            self.vai_para("disco")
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
                self.notify("o CD saiu do drive.")
            if self.album_cd:
                self.album_cd = None
                self.mostra_album(self.w("#painel_cd", PainelAlbum), None)
        copiavel = tipo in ("dvd", "dados")
        self.w("#b_iso").disabled = not copiavel
        self.w("#i_disco").update(f"{'DVD' if tipo == 'dvd' else 'disco'}  {escape(rotulo)}" if copiavel else "")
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
            self.w("#disco_msg").update(f"erro: {escape(erro)}")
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
        self.monta_album_cd(x)
        self.atualiza_caixa_drive()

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

    def atualiza_caixa_drive(self):
        """入 ON com o drive vazio (ou a bandeja aberta), 切 OFF sem drive; com disco, o título."""
        tipo, info = self.info.get("tipo"), self.info
        rotulo = info.get("rotulo") or "sem rótulo"
        caixa = self.w("#caixa_drive", CaixaDrive)
        if tipo == "cd":
            alb = self.album_cd
            titulo = f"{alb['artista']} - {alb['album']}" if alb else "CD de áudio"
            caixa.mostra(f"♪ {titulo}", disco=True)
        elif tipo == "dvd":
            caixa.mostra(f"◉ {rotulo}", disco=True)
        elif tipo == "dados":
            caixa.mostra(f"⊟ {rotulo}", disco=True)
        elif tipo == "lendo":
            caixa.mostra("lendo", disco=True)
        elif tipo == "sem drive":
            caixa.mostra("切 OFF", led="off")
        elif tipo == "?":
            caixa.mostra("…", led="nada")
        else:
            caixa.mostra("入 ON")

    @on(Button.Pressed, "#b_dados_gravar")
    def grava_dados(self):
        self.vai_para("iso")
        self.entra_pagina("iso")

    @on(Button.Pressed, "#b_dvd_gravar")
    def formatos_dvd(self):
        caixa = self.w("#dvd_formatos")
        caixa.toggle_class("ativa")
        if caixa.has_class("ativa"):
            self.w("#b_dvd_iso").focus()

    @on(Button.Pressed, "#b_dvd_iso")
    def dvd_iso(self):
        self.w("#dvd_formatos").remove_class("ativa")
        self.cria_iso()

    @on(Button.Pressed, "#b_dvd_mkv")
    def dvd_mkv(self):
        self.w("#dvd_formatos").remove_class("ativa")
        self.vai_para("mkv")
        self.atualiza_origens()
        self.w("#k_origem", Select).value = "drive"
        self.le_titulos()

    @on(Button.Pressed, "#b_dvd_ambos")
    def dvd_ambos(self):
        """ISO primeiro (o drive lê o disco uma vez só) e depois o MKV a partir dela."""
        self.w("#dvd_formatos").remove_class("ativa")
        self.depois_da_iso = "mkv"
        self.cria_iso()

    @on(Button.Pressed, "#b_dvd_ver")
    def assiste_dvd(self):
        if not self.ocupado():
            subprocess.run([DISCO, "tocar-dvd"], stdin=subprocess.DEVNULL, capture_output=True)
            self.notify("abrindo no VLC...")

    def atualiza_origens(self):
        """ISOs da pasta de vídeos (e o DVD, na conversão) nas listas de origem."""
        isos = sorted(self.videos.glob("*.iso"))
        arquivos = [(f"{f.name}  ({gb(f.stat().st_size)})", str(f)) for f in isos]  # origens do MKV
        videos = sorted([*isos, *self.videos.glob("*.mkv")], key=lambda f: f.name.casefold())
        gravados = disco.gravados()
        self.monta_videoteca(videos, gravados)
        dvd = [(f"DVD no drive: {self.info.get('rotulo') or 'sem rótulo'}", "drive")] \
            if self.info["tipo"] == "dvd" else []
        for id_, ops in (("#k_origem", arquivos + dvd),):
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

    def monta_videoteca(self, videos, gravados):
        """Os vídeos como os álbuns: um cartão por vídeo (título e ano tirados do nome do
        arquivo, tipo e tamanho) e o painel com a capa, que se escolhe clicando nela."""
        lista = []
        for f in videos:
            nome = f.stem if " " in f.stem else re.sub(r"[._]+", " ", f.stem)
            m = re.search(r"\b(19|20)\d{2}\b", nome)
            titulo = (nome[:m.start()].strip(" -([") if m else nome).strip() or nome
            base = CAPAS / f"video-{disco.nome_seguro(f.stem)}"
            capa = next((c for c in (f.with_suffix(".jpg"), f.with_suffix(".png"),
                                     base.with_name(base.name + ".jpg"), base.with_name(base.name + ".png"))
                         if c.exists()), None)
            lista.append({"arq": str(f), "nome": f.name, "album": titulo, "ano": m.group(0) if m else "",
                          "tipo": f.suffix[1:].upper(), "bytes": f.stat().st_size, "gravado": f.name in gravados,
                          "capa": str(capa) if capa else None, "destino": str(base)})
        chave = [(v["arq"], v["capa"], v["gravado"]) for v in lista]
        if chave == getattr(self, "_videoteca_chave", None):
            return
        self._videoteca_chave = chave
        atual = self.w("#painel_video", PainelVideo).video
        self.videoteca = lista
        textos = [((GRAVADO if v["gravado"] else "") + escape(v["album"]), v["ano"],
                   f"{v['tipo']} · {gb(v['bytes'])}") for v in lista]
        arqs = [v["arq"] for v in lista]
        k = arqs.index(atual["arq"]) if atual and atual["arq"] in arqs else 0
        self.w("#lista_videos", Colecao).mostra(textos, k)
        vazia = not lista
        self.w("#vt_vazia").display = vazia
        self.w("#painel_video").display = self.w("#div_videos").display = not vazia
        self.mostra_video(lista[k] if lista else None)
        self.ajusta_layout()
        faltam = [v for v in lista if not v["capa"]]
        if faltam:
            self.busca_capas_videos(faltam)

    @work(thread=True, group="capas_video", exclusive=True)
    def busca_capas_videos(self, videos):
        """Pôsteres dos filmes pela Wikipedia (título + ano do nome do arquivo). Quando não acha,
        anota e só tenta de novo depois de uma semana."""
        for v in videos:
            nada = Path(v["destino"] + ".sem")
            try:
                if nada.exists() and time.time() - nada.stat().st_mtime < 7 * 86400:
                    continue
            except OSError:
                pass
            achada = disco.capa_filme(v["album"], v["ano"], v["destino"])
            if achada:
                self.call_from_thread(self.capa_do_video, v, str(achada))
            else:
                try:
                    nada.parent.mkdir(parents=True, exist_ok=True)
                    nada.touch()
                except OSError:
                    pass

    def capa_do_video(self, v, arq):
        v["capa"] = arq
        self.redesenha_capas(v)

    def mostra_video(self, v):
        painel = self.w("#painel_video", PainelVideo)
        painel.video = v
        if not v:
            return
        q = painel.query_one
        q(".nome").update((GRAVADO if v["gravado"] else "") + escape(v["album"]))
        q(".meta").update(" · ".join(filter(None, [v["ano"], v["tipo"], gb(v["bytes"])])))
        q(".arquivo").update(escape(v["nome"]))
        self.mostra_capa(q(Capa), v, self.tam_poster())

    def tam_poster(self):
        """Caixa da capa de um vídeo: em pé, 2:3, como um pôster (o DVD também é assim)."""
        return (max(6, round(self.tam_dvd[0] * 2 / 3)), self.tam_dvd[1]) if self.tam_dvd else None

    @on(Colecao.Destacado, "#lista_videos")
    def video_destacado(self, e):
        if 0 <= e.k < len(self.videoteca):
            self.mostra_video(self.videoteca[e.k])

    @on(Colecao.Escolhido, "#lista_videos")
    def video_escolhido(self, e):
        if 0 <= e.k < len(self.videoteca):
            self.mostra_video(self.videoteca[e.k])
            self.tocar()

    @on(Colecao.Remover, "#lista_videos")
    def video_a_remover(self, e):
        if 0 <= e.k < len(self.videoteca):
            self.remove_video(self.videoteca[e.k])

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
        lista = self.w("#lista_albuns", Colecao)
        painel = self.w("#painel_bib", PainelAlbum)
        antes = painel.album["chave"] if painel.album else None
        novo = getattr(self, "importado", None)
        if novo:
            self.importado = None
            antes = next((a["chave"] for a in self.biblioteca if a["pasta"] == novo or
                          a["pasta"].startswith(novo + os.sep)), antes)
        textos = []
        for a in self.biblioteca:
            fx = a["faixas"]
            resto = " · ".join(filter(None, [a["ano"], f"{len(fx)} faixa{'s' * (len(fx) != 1)}",
                                             tempo(sum(f["dur"] for f in fx))]))
            textos.append(((GRAVADO if a.get("gravado") else "") + escape(a["album"]), escape(a["artista"]), resto))
        chaves = [a["chave"] for a in self.biblioteca]
        k = chaves.index(antes) if antes in chaves else 0
        lista.mostra(textos, k)
        vazio = not self.biblioteca
        self.w("#cat_vazio").display = vazio
        painel.display = self.w("#div_lista").display = not vazio
        self.ajusta_layout()
        if vazio:
            self.mostra_album(painel, None)
            return
        self.mostra_album(painel, self.biblioteca[k])

    @on(Button.Pressed, "#b_importar")
    def importa(self):
        def recebeu(pasta):
            if pasta:
                self.copia_pasta(Path(pasta))
        self.pede_arquivo("importar álbum", recebeu, pasta=True)

    @work(thread=True, group="importar", exclusive=True)
    def copia_pasta(self, origem):
        """Copia os FLACs (e as capas) da pasta escolhida para a pasta de músicas, com os nomes
        tirados das tags (veja disco.plano_importacao). O que já existe é pulado."""
        aviso = lambda texto, **kw: self.call_from_thread(self.notify, texto, **kw)
        try:
            if origem.resolve().is_relative_to(self.musicas.resolve()):
                aviso("essa pasta já está no catálogo.")
                return
            copias, embutidas = disco.plano_importacao(origem, self.musicas)
        except OSError as e:
            aviso(f"erro: {escape(e.strerror or e)}", severity="error")
            return
        flacs = sum(a.suffix.lower() == ".flac" for a, _ in copias)
        if not flacs:
            aviso(f"nenhum FLAC em {escape(origem.name)}.", severity="warning")
            return
        aviso(f"importando {flacs} faixa{'s' * (flacs != 1)}...")
        try:
            for de, para in copias:
                if not para.exists():
                    para.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(de, para)
            for dados, para in embutidas:  # capa que só existia dentro dos FLACs
                if not para.exists():
                    para.write_bytes(dados)
        except OSError as e:
            aviso(f"erro: {escape(e.strerror or e)}", severity="error")
        else:
            aviso(f"{flacs} faixa{'s' * (flacs != 1)} no catálogo.")
            self.importado = str(copias[0][1].parent)  # o álbum novo já aparece escolhido
        self.call_from_thread(self.le_biblioteca)

    @on(Colecao.Remover, "#lista_albuns")
    def album_a_remover(self, e):
        if 0 <= e.k < len(self.biblioteca):
            self.remove_album(self.biblioteca[e.k])

    @on(Colecao.Destacado, "#lista_albuns")
    def album_destacado(self, e):
        painel = self.w("#painel_bib", PainelAlbum)
        if 0 <= e.k < len(self.biblioteca) and self.biblioteca[e.k] is not painel.album:
            self.mostra_album(painel, self.biblioteca[e.k])

    @on(Colecao.Escolhido, "#lista_albuns")
    def entra_album(self, e):
        if 0 <= e.k < len(self.biblioteca):
            if self.biblioteca[e.k] is not self.w("#painel_bib", PainelAlbum).album:
                self.mostra_album(self.w("#painel_bib", PainelAlbum), self.biblioteca[e.k])
            self.w("#painel_bib .faixas").focus()

    def volta_lista(self, lista):
        if lista.id == "pl_faixas":
            self.w("#menu").focus()
        elif lista.parent.id == "painel_bib" and not self.lay["lista_oculta"]:
            self.lista_auto = False  # a lista volta antes de receber o foco
            self.ajusta_layout()
            self.w("#lista_albuns").focus()
        else:
            self.w("#menu").focus()

    def mostra_album(self, painel, alb):
        painel.album = alb
        q = painel.query_one
        for b in (".b_tocar", ".b_pl", ".b_ficha", ".b_remover"):
            q(b).display = bool(alb)
        if not alb:
            vazio = painel.id == "painel_bib"
            q(".nome").update("nenhum álbum ainda" if vazio else "")
            q(".artista").update("")
            q(".meta").update(f"os FLACs de {escape(self.musicas)} aparecem aqui. Extraia um CD em "
                              f"Ferramentas → CD → FLAC." if vazio else "")
            q(".selo").update("")
            q(".faixas", OptionList).clear_options()
            q(".capa").display = False
            return
        fx = alb["faixas"]
        q(".nome").update((GRAVADO if alb.get("gravado") else "") + escape(alb["album"]))
        q(".artista").update(escape(alb["artista"]))
        origem = "no drive" if alb["chave"] == "cd" else ""
        q(".meta").update(" · ".join(filter(None, [
            alb["ano"], f"{len(fx)} faixa{'s' * (len(fx) != 1)}", tempo(sum(f["dur"] for f in fx)), origem])))
        q(".b_pl").display = q(".b_remover").display = alb["chave"] != "cd"  # o CD no drive não sai
        lista = q(".faixas", OptionList)
        lista.clear_options()
        larg = self.coluna(fx, lista)
        lista.add_options([self.prompt_faixa(f, alb, larg=larg) for f in fx])
        lista.col_mais = self.col_mais(fx, alb, larg)
        lista.highlighted = 0 if fx else None
        self.mostra_capa(painel.query_one(".capa", Capa), alb, painel.tam_capa)
        self.prepara_ficha(painel)

    def coluna(self, faixas, lista=None):
        """Largura dos títulos, para alinhar as durações (conta caracteres largos, como os japoneses).
        Com a lista à vista, cabe na largura dela: número, duração e o + ficam na mesma linha."""
        larg = lista.scrollable_content_region.width if lista is not None else 0
        teto = max(min(48, (larg - 16) if larg else self._larg_detalhe - 12), 12)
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
        num = f"[b]{num}[/b]" if self.faixa_tocando(f) else f"[dim]{num}[/]"
        t = f["titulo"]
        t = set_cell_size(t, larg - 1) + "…" if cell_len(t) > larg else t + " " * (larg - cell_len(t))
        titulo = escape(t)
        if f.get("falta"):
            return f"{num}  [dim strike]{titulo}[/]  [dim]arquivo não encontrado[/]"
        mais = "  [b]+[/b]" if f.get("arq") else ""  # clique no + para pôr numa playlist
        extra = ""
        if alb is None:  # na playlist, como numa coletânea: o artista de cada faixa
            extra = f["artista"]
        elif f.get("artista") and f["artista"] != alb["artista"]:
            extra = f["artista"]
        cabe = self._larg_detalhe - larg - 15  # o que sobra para o artista
        extra = f"   [dim]{escape(extra)}[/]" if extra and cabe >= min(cell_len(extra), 24) else ""
        return f"{num}  {titulo}  [dim]{tempo(f['dur']).rjust(5)}[/]{mais}{extra}"

    def faixa_tocando(self, f):
        return bool(self.fila) and f.get("uri") == self.fila.atual().get("uri")

    def com_scan(self, conteudo, larg, no_cursor=False):
        """A faixa tocando: um retângulo de fundo próprio com uma faixa de luz passando, como o
        scan de uma TV antiga. No cursor, o fundo é a cor de destaque, como nas outras linhas."""
        t = Text.from_markup(conteudo) if isinstance(conteudo, str) else conteudo.copy()
        t.no_wrap = True
        if t.cell_len > larg:
            t.truncate(larg, overflow="ellipsis")
        t.pad_right(max(0, larg - t.cell_len))
        cores = self.cfg["cores"]
        fundo, dest, texto = (Color.parse(cores[k]) for k in ("fundo", "destaque", "texto"))
        base = dest if no_cursor else fundo.blend(dest, 0.28)
        brilho = dest.blend(texto, 0.4) if no_cursor else fundo.blend(dest, 0.62)
        n = len(t.plain)
        pos = (self.fase_scan * 2) % (n + 30) - 15  # a faixa de luz entra pela esquerda e sai pela direita
        for i in range(n):
            t.stylize(f"on {base.blend(brilho, max(0.0, 1 - abs(i - pos) / 9)).hex}", i, i + 1)
        return t

    def anda_scan(self, passo=1):
        """Move a faixa de luz nas linhas da faixa tocando que estão à vista."""
        if not self.fila:
            return
        self.fase_scan += passo
        atual = self.fila.atual()
        if self.w("#paginas").current == "agora" and self.np_titulo_txt:
            tit = self.w("#np_titulo")
            if tit.size.width:
                tit.update(self.com_scan(self.np_titulo_txt, tit.size.width))
            fila = self.w("#np_fila", OptionList)
            if fila.option_count and fila.scrollable_content_region.width:
                k = self.fila.pos
                x = self.fila.faixas[self.fila.ordem[k]]
                larg = max(12, fila.size.width - 12)
                tit_f = escape(x["titulo"] if cell_len(x["titulo"]) <= larg else set_cell_size(x["titulo"], larg - 1) + "…")
                fila.replace_option_prompt_at_index(0, self.com_scan(f"[b]再生中  {tit_f}[/b]   {tempo(x['dur'])}",
                                                                      fila.scrollable_content_region.width,
                                                                      fila.highlighted == 0))
        listas = [(p.query_one(".faixas", OptionList), p.album["faixas"], p.album) for p in self.paineis() if p.album]
        listas.append((self.w("#pl_faixas", OptionList), self.pl_faixas, None))
        for lista, faixas, alb in listas:
            if not visivel(lista) or not lista.scrollable_content_region.width:
                continue
            k = next((k for k, f in enumerate(faixas[:lista.option_count]) if f.get("uri") == atual.get("uri")), None)
            if k is not None:
                larg = self.coluna(faixas, lista)
                prompt = self.prompt_faixa(faixas[k], alb, None if alb else k, larg)
                lista.replace_option_prompt_at_index(k, self.com_scan(prompt, lista.scrollable_content_region.width,
                                                                       lista.highlighted == k))

    def marca_tocando(self):
        """Redesenha as listas de faixas (a tocando ganha o scan) sem perder a posição do cursor."""
        for p in self.paineis():
            if not p.album:
                continue
            lista = p.query_one(".faixas", OptionList)
            larg = self.coluna(p.album["faixas"], lista)
            for k, f in enumerate(p.album["faixas"][:lista.option_count]):
                lista.replace_option_prompt_at_index(k, self.prompt_faixa(f, p.album, larg=larg))
        lista = self.w("#pl_faixas", OptionList)
        larg = self.coluna(self.pl_faixas, lista)
        for k, f in enumerate(self.pl_faixas[:lista.option_count]):
            lista.replace_option_prompt_at_index(k, self.prompt_faixa(f, None, k, larg))
        self.anda_scan(passo=0)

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
        pv = self.w("#painel_video", PainelVideo)
        if pv.video is alvo:
            self.mostra_capa(pv.query_one(Capa), alvo, self.tam_poster())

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
        logo = None
        lw = self.w("#np_logo")
        if tela is self.screen_stack[0] and self.visual == "logo" and visivel(lw):
            r = lw.content_region
            if r.width and r.height:
                logo = {"x": r.x, "y": r.y, "w": r.width, "h": r.height, "gira": bool(self.fila) and self.tocando}
        if logo != self._logo_enviado:
            self._logo_enviado = logo
            self.ponte.manda(logo=logo)

    def msg_janela(self, d):
        if "celula" in d:
            cw, ch = d["celula"]
            if cw and ch:
                self.razao = ch / cw
                self.tam_dvd = None
                for p in self.paineis():
                    p.tam_capa = None
                self.np_tam = self.logo_tam = None
                self.ajusta_layout()
        if "arquivo" in d:
            resposta = self.pedidos.pop(d["arquivo"].get("id"), None)
            if resposta:
                resposta(d["arquivo"].get("caminho"))

    def ver_capa(self, alvo):
        """Abre a capa inteira no visualizador de imagens do sistema."""
        arq = (alvo or {}).get("capa")
        if not arq:
            self.escolhe_capa(alvo)
            return
        try:
            subprocess.Popen(["xdg-open", arq], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.notify("erro: xdg-open não encontrado.", severity="error")

    # ---------- escolher capa ----------

    def pede_arquivo(self, titulo, resposta, pasta=False, tipos=None):
        """Escolha de imagem, pasta ou arquivo de `tipos` (extensões, como ["iso", "mkv"]): o
        diálogo da janela, o zenity, ou digitar o caminho."""
        if self.ponte:
            self.n_capa += 1
            self.pedidos[self.n_capa] = resposta
            self.ponte.manda(escolhe_arquivo={"id": self.n_capa, "titulo": titulo, "pasta": pasta,
                                              "tipos": tipos or []})
        elif shutil.which("zenity") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
            self.zenity(titulo, resposta, pasta, tipos)
        else:
            oque = "caminho da pasta" if pasta else f"caminho do arquivo ({', '.join(tipos).upper()})" if tipos \
                else "caminho da imagem (JPEG ou PNG)"
            self.push_screen(PedeNome(f"{escape(titulo)}: {oque}"),
                             lambda c: resposta(os.path.expanduser(c) if c else None))

    @work(thread=True, group="zenity")
    def zenity(self, titulo, resposta, pasta=False, tipos=None):
        padroes = " ".join(f"*.{x} *.{x.upper()}" for x in tipos or [])
        filtro = ["--directory"] if pasta else [f"--file-filter={'/'.join(tipos).upper()} | {padroes}"] if tipos \
            else ["--file-filter=Imagens | *.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"]
        r = subprocess.run(["zenity", "--file-selection", f"--title={titulo}", *filtro],
                           capture_output=True, text=True)
        self.call_from_thread(resposta, r.stdout.strip() or None)

    def escolhe_capa(self, alvo):
        if not alvo or not alvo.get("destino"):
            return

        def recebeu(caminho):
            if not caminho:
                return
            if not disco.dimensoes_imagem(caminho):
                self.notify("use uma imagem JPEG ou PNG.", severity="warning")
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
                self.notify(f"erro: {escape(e.strerror or e)}", severity="error")
                return
            # vale para todos que usam esta capa (o CD no drive e o mesmo álbum na biblioteca)
            for a in [self.album_cd, self.dvd, *self.biblioteca, *self.videoteca]:
                if a and a.get("destino") == alvo["destino"]:
                    a["capa"] = str(novo)
                    self.redesenha_capas(a)
            self.notify(f"capa salva em {escape(novo)}")
        self.pede_arquivo(f"capa de {alvo.get('album', '')}", recebeu)

    # ---------- ficha técnica ----------

    @staticmethod
    def chave_ficha(alb):
        """Id da ficha: o do MusicBrainz, o disc ID ou, sem nenhum (álbum importado), o nome."""
        if alb.get("mbid") or alb.get("discid"):
            return alb.get("mbid") or alb.get("discid")
        return f"busca-{alb['artista']}-{alb['album']}" if alb.get("artista") and alb.get("album") else None

    def arquivo_usuario(self, alb):
        """Onde ficam os créditos escritos por você para este disco (um JSON por disco)."""
        chave = alb.get("discid") or alb.get("mbid") or Path(alb.get("pasta") or alb.get("album", "disco")).name
        return disco.DADOS / "fichas" / f"{disco.nome_seguro(chave)}.json"

    def ficha_usuario(self, alb):
        try:
            return json.loads(self.arquivo_usuario(alb).read_text())
        except (OSError, ValueError):
            return {}

    def creditos_usuario_lista(self, alb):
        u = self.ficha_usuario(alb)
        itens = [("geral", p, v) for p, v in u.get("geral", [])]
        for n, pares in sorted(u.get("faixas", {}).items()):
            itens += [(n, p, v) for p, v in pares]
        return itens

    def grava_credito_usuario(self, alb, onde, papel, nomes):
        u = self.ficha_usuario(alb)
        u.update(versao=1, album=alb.get("album", ""), artista=alb.get("artista", ""), mbid=alb.get("mbid"),
                 discid=alb.get("discid"), atualizado=time.strftime("%Y-%m-%dT%H:%M:%S"))
        pares = u.setdefault("geral", []) if onde == "geral" else u.setdefault("faixas", {}).setdefault(onde, [])
        pares[:] = [x for x in pares if x[0].casefold() != papel.casefold()] + [[papel, nomes]]
        self.salva_usuario(alb, u)

    def tira_credito_usuario(self, alb, onde, papel):
        u = self.ficha_usuario(alb)
        if onde == "geral":
            u["geral"] = [x for x in u.get("geral", []) if x[0] != papel]
        else:
            u.setdefault("faixas", {})[onde] = [x for x in u["faixas"].get(onde, []) if x[0] != papel]
        self.salva_usuario(alb, u)

    def salva_usuario(self, alb, u):
        arq = self.arquivo_usuario(alb)
        try:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(u, ensure_ascii=False, indent=1))
        except OSError as e:
            self.notify(f"erro: {escape(e.strerror or e)}", severity="error")
        for p in self.paineis():
            if p.album is alb:
                self.prepara_ficha(p)

    def ficha_completa(self, alb):
        """A ficha do MusicBrainz somada ao que vem nas tags dos FLACs (compositor, selo...).
        Só com tags, já há ficha; o MusicBrainz vem na frente quando os dois têm o mesmo papel."""
        f = self.fichas.get(self.chave_ficha(alb)) or {}
        d = {"titulo": f.get("titulo") or alb.get("album", ""), "artista": f.get("artista") or alb.get("artista", ""),
             "dados": [list(x) for x in f.get("dados", [])], "geral": [list(x) for x in f.get("geral", [])],
             "faixas": [dict(x, creditos=[list(c) for c in x["creditos"]]) for x in f.get("faixas", [])],
             "mbid": f.get("mbid")}
        if not any(p == "Gravadora" for p, _ in d["dados"]):
            selo = "  ·  ".join(filter(None, [alb.get("selo", ""), alb.get("catalogo", "")]))
            if selo:
                d["dados"].insert(0, ["Gravadora", selo])
        por_n = {x["n"]: x for x in d["faixas"]}
        for fx in alb.get("faixas", []):
            if not fx.get("cred"):
                continue
            n = f"{fx.get('n') or 0:02d}"
            x = por_n.get(n) or por_n.get(f"{fx.get('disco', 1)}-{n}")
            if x is None:
                x = por_n[n] = {"n": n, "titulo": fx["titulo"], "creditos": []}
            for p, v in fx["cred"]:
                if not any(p == q for q, _ in x["creditos"]) and not any(p == q for q, _ in d["geral"]):
                    x["creditos"].append([p, v])
        d["faixas"] = sorted((x for x in por_n.values() if x["creditos"]), key=lambda x: x["n"])
        u = self.ficha_usuario(alb) if alb else {}  # o que você escreveu vem na frente de tudo
        for p, v in u.get("geral", []):
            d["geral"] = [x for x in d["geral"] if x[0].casefold() != p.casefold()] + [[p, v]]
        por_n = {x["n"]: x for x in d["faixas"]}
        for n, pares in u.get("faixas", {}).items():
            x = por_n.setdefault(n, {"n": n, "titulo": next((f["titulo"] for f in alb.get("faixas", [])
                                                             if f"{f.get('n') or 0:02d}" == n), ""), "creditos": []})
            for p, v in pares:
                x["creditos"] = [c for c in x["creditos"] if c[0].casefold() != p.casefold()] + [[p, v]]
        d["faixas"] = sorted((x for x in por_n.values() if x["creditos"]), key=lambda x: x["n"])
        d["tem"] = bool(f.get("tem") or d["geral"] or d["faixas"] or d["dados"])
        return d

    def prepara_ficha(self, painel):
        alb = painel.album
        b = painel.query_one(".b_ficha", Button)
        k = self.chave_ficha(alb)
        f = self.fichas.get(k)
        completa = self.ficha_completa(alb)
        b.display = (bool(k) and f is None) or completa["tem"] or bool(alb.get("gravado"))
        b.disabled = f is None and bool(k) and not completa["tem"] and not alb.get("gravado")
        selo = next((v for p, v in completa["dados"] if p == "Gravadora"), "")
        painel.query_one(".selo").update(escape(selo))
        if k and f is None and k not in self.fichas_pedidas:
            self.fichas_pedidas.add(k)
            self.busca_ficha(painel, alb, k)

    @work(thread=True, group="ficha")
    def busca_ficha(self, painel, alb, k):
        time.sleep(0.4)  # quem passa rápido pela lista não dispara consultas à toa
        if painel is not None and painel.album is not alb:
            self.fichas_pedidas.discard(k)
            return
        with self.trava_mb:
            args = ["ficha", f"--album={alb['album']}"]
            args += [f"--mbid={alb['mbid']}"] if alb.get("mbid") else []
            args += [f"--discid={alb['discid']}"] if alb.get("discid") else []
            if not (alb.get("mbid") or alb.get("discid")):  # importado: busca pelo nome
                args += [f"--artista={alb['artista']}", f"--faixas={len(alb['faixas'])}"]
                args += [f"--ano={alb['ano']}"] if alb.get("ano") else []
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
        if self.fila and self.chave_ficha(self.album_de(self.fila.atual()) or {}) == k:
            self.atualiza_tela(tudo=True)

    def abre_ficha(self, painel):
        alb = painel.album or {}
        f = self.ficha_completa(alb)
        editavel = bool(alb.get("gravado"))
        if f["tem"] or editavel:
            def depois(acao):
                if acao == "editar":
                    self.push_screen(EditaFicha(alb), lambda _: self.abre_ficha(painel))
            self.push_screen(Ficha(texto_ficha(f), editavel), depois)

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
            self.notify("erro: tocador sem resposta.", severity="error")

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
            self.notify("erro: tocador parou; confira o GStreamer.", severity="error")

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
            self.notify(f"erro: {escape(d.get('texto', ''))} ({escape(self.fila.atual()['titulo'])})",
                        severity="error")
            if self.fila.proxima():
                self.fila.pos += 1
                self.toca_atual()
            else:
                self.fila = None
                self.depois_de_trocar()
        elif ev == "esp":
            if self.w("#paginas").current == "agora":
                self.w("#np_esp", Espectro).recebe(d.get("v") or [])
        elif ev == "logo":
            chave = self.logo_quadros.pop(("pedido", d.get("id")), None)
            if chave:
                self.logo_quadros[chave] = d.get("quadros") or []
        elif ev == "capa":
            chave, capa, alvo = self.capa_pedida.pop(d.get("id"), (None, None, None))
            if chave:
                self.capas[chave] = d.get("celulas")
                if capa.alvo is alvo and (capa.styles.width.value, capa.styles.height.value) == chave[2:]:
                    capa.mostra(d.get("celulas"))

    def toca(self, fila):
        if fila.atual()["uri"].startswith("cdda:") and self.proc:
            self.notify(f"drive em utilização; espere concluir a {self.tipo_tarefa()} para reproduzir.",
                        severity="warning")
            return
        self.fila = fila
        self.toca_atual()
        self.abre_tela_tocando()

    def toca_atual(self):
        f, prox = self.fila.atual(), self.fila.proxima()
        self.n_toca += 1
        self.motor_cmd(c="toca", n=self.n_toca, uri=f["uri"], prox=prox["uri"] if prox else None)
        self.atualiza_espectro()  # o motor pode ter sido reaberto
        self.seg, self.dur, self.tocando = 0.0, f["dur"], True
        self.depois_de_trocar()

    def depois_de_trocar(self):
        self.atualiza_tocando()
        self.marca_tocando()
        if bool(self.fila) != self._menu_com_fila:  # "Tocando agora" entra ou sai do menu
            self._menu_com_fila = bool(self.fila)
            self.w("#menu", Menu).monta()
        if not self.fila:
            self.fecha_tela_tocando()
            if self.w("#paginas").current == "agora":
                self.vai_para("albuns")
        self.atualiza_espectro()

    # ---------- player ----------

    def abre_tela_tocando(self):
        """Mostra o player no lugar das páginas, com o menu recolhido."""
        if not self.fila:
            return
        if not self.np_aberto:
            self.fecha_escolha(devolve_foco=False)
            atual = self.w("#paginas").current
            self.np_antes = (atual if atual != "agora" else "albuns", self.focused)
            self.np_aberto = True
            self.w("#paginas").current = "agora"
            self.atualiza_tocando()
            self.ajusta_layout()
            self.atualiza_tela(tudo=True)
            self.atualiza_espectro()
        self.w("#np_fila").focus()

    def action_tela_tocando(self):
        self.abre_tela_tocando()

    def fecha_tela_tocando(self):
        if not self.np_aberto:
            return
        self.np_aberto = False
        pagina, foco = self.np_antes or ("albuns", None)
        self.w("#paginas").current = pagina
        self.atualiza_tocando()
        self.ajusta_layout()
        self.atualiza_espectro()
        if foco is not None and foco.is_attached and visivel(foco):
            foco.focus()
        else:
            self.w("#menu").focus()

    def action_fecha_tela_tocando(self):
        self.fecha_tela_tocando()

    def atualiza_espectro(self):
        """O motor só mede o áudio com as barras à vista."""
        quer = bool(self.fila) and self.visual == "barras" and self.w("#paginas").current == "agora"
        if self.motor and self.motor.poll() is None and self._esp != (self.motor, quer):
            self._esp = (self.motor, quer)
            self.motor_cmd(c="espectro", liga=quer)

    def action_troca_visual(self):
        ids = [v for v, _ in VISUAIS]
        self.visual = ids[(ids.index(self.visual) + 1) % len(ids)]
        self.cfg["visual"] = self.visual
        grava_config(self.cfg)
        self.ajusta_np()
        self.atualiza_espectro()
        self.notify(f"visualização: {dict(VISUAIS)[self.visual]}. v troca.", timeout=3)

    def ajusta_np(self):
        """Capa do maior tamanho que cabe (até 45% da largura) e a caixa da visualização."""
        pag = self.w("#agora")
        if not visivel(pag):
            return
        r = pag.content_region
        W, H = r.width, r.height
        if W < 20 or H < 6:
            return
        razao = self.razao or razao_celula()
        linhas = min(H, 40)
        cols = round(linhas * razao)
        if cols > W * 0.45:
            cols = int(W * 0.45)
            linhas = round(cols / razao)
        tam = (cols, linhas) if linhas >= 6 and cols >= 10 else None
        alt_vis = max(3, min(10, H // 4))
        caixa = self.w("#np_visual")
        caixa.display = self.visual != "nada"
        caixa.styles.height = alt_vis
        self.w("#np_esp").display = self.visual == "barras"
        logo = self.w("#np_logo", LogoDisco)
        logo.display = self.visual == "logo"
        lado = (max(4, round(alt_vis * razao)), alt_vis)
        logo.styles.width, logo.styles.height = lado
        if lado != self.logo_tam:
            self.logo_tam = lado
            self.logo_k, self._logo_mostrado = 0, None
            logo.update("")
        larg_fila = self.w("#np_fila").size.width
        if tam != self.np_tam or larg_fila != self._larg_fila:
            self.np_tam, self._larg_fila = tam, larg_fila
            self.atualiza_tela(tudo=True)

    def gira_logo(self):
        """No terminal, o disco gira trocando os quadros em blocos que o motor desenhou."""
        if self.ponte or self.visual != "logo" or not self.logo_tam or not LOGO:
            return
        logo = self.w("#np_logo", LogoDisco)
        if not visivel(logo):
            return
        chave = (self.logo_tam, self.cfg["cores"]["fundo"])
        quadros = self.logo_quadros.get(chave)
        if quadros is None:
            if ("pedindo", chave) not in self.logo_quadros:
                self.n_capa += 1
                self.logo_quadros[("pedindo", chave)] = True
                self.logo_quadros[("pedido", self.n_capa)] = chave
                larg, alt = chave[0]
                self.motor_cmd(c="logo", id=self.n_capa, svg=str(LOGO), larg=larg, alt=alt,
                               fundo=chave[1], modo=MODO_CAPA)
            return
        if not quadros:
            return
        if self.tocando:  # pausado, o disco para onde estava
            self.logo_k = (self.logo_k + 1) % len(quadros)
        if self._logo_mostrado != (chave, self.logo_k):
            self._logo_mostrado = (chave, self.logo_k)
            logo.update(texto_celulas(quadros[self.logo_k % len(quadros)]))

    def busca_fracao(self, fr):
        if self.fila:
            dur = self.dur or self.fila.atual()["dur"]
            if dur:
                self.seg = max(0, min(fr, 1)) * dur
                self.motor_cmd(c="busca", seg=self.seg)
                self.atualiza_tocando()

    @on(Button.Pressed, "#np_ant")
    def _np_ant(self):
        self.action_anterior()

    @on(Button.Pressed, "#np_play")
    def _np_play(self):
        if not self.tocando:
            self.action_pausa()

    @on(Button.Pressed, "#np_pausa")
    def _np_pausa(self):
        if self.tocando:
            self.action_pausa()

    @on(Button.Pressed, "#np_stop")
    def _np_stop(self):
        self.action_parar()

    @on(Button.Pressed, "#np_prox")
    def _np_prox(self):
        self.action_proxima()

    @on(Button.Pressed, "#np_alea")
    def _np_alea(self):
        self.action_aleatorio()
        self.atualiza_tela(tudo=True)

    @on(OptionList.OptionSelected, "#np_fila")
    def pula_para(self, e):
        if self.fila and 0 < e.option_index < len(self.fila.ordem) - self.fila.pos:
            self.fila.pos += e.option_index
            self.toca_atual()

    def album_de(self, f):
        if f.get("arq") in self.indice:
            return self.indice[f["arq"]][0]
        if (f.get("uri") or "").startswith("cdda:"):
            return self.album_cd
        return None

    def creditos_faixa(self, f, alb):
        """Créditos da faixa (e os do disco inteiro) na ficha do MusicBrainz, se já chegou."""
        k = self.chave_ficha(alb) if alb else None
        if k and self.fichas.get(k) is None and k not in self.fichas_pedidas:
            self.fichas_pedidas.add(k)
            self.busca_ficha(None, alb, k)
        fi = self.ficha_completa(alb) if alb else {"tem": False}
        if not fi["tem"]:
            return list(f.get("cred", []))
        n = f.get("n") or 0
        nums = {f"{n:02d}", f"{f.get('disco', 1)}-{n:02d}"}
        da_faixa = next((x["creditos"] for x in fi.get("faixas", []) if x["n"] in nums), [])
        return da_faixa + fi.get("geral", [])

    def atualiza_tela(self, tudo=False):
        """Põe no player a faixa atual; `tudo` refaz a capa, os créditos e a fila."""
        if not self.fila or self.w("#paginas").current != "agora":
            return
        f = self.fila.atual()
        self.w("#np_play").set_class(self.tocando, "ativa")
        self.w("#np_pausa").set_class(not self.tocando, "ativa")
        if tudo or self.np_faixa is not f:
            self.np_faixa = f
            fila = self.fila
            self.w("#np_album").update(escape(" · ".join(filter(None, [f["album"], f.get("ano")]))))
            self.w("#np_artista").update(escape(f["artista"]))
            alb = self.album_de(f)
            capa = self.w("#np_capa", Capa)
            if alb:
                self.mostra_capa(capa, alb, self.np_tam)
            else:
                capa.alvo, capa.display = None, False
            cred = self.creditos_faixa(f, alb)[:5]
            self.w("#np_creditos").update("\n".join(f"[dim]{escape(minuscula(p)).ljust(14)}[/]{escape(v)}" for p, v in cred))
            self.w("#np_creditos").display = bool(cred)
            alea = self.w("#np_alea", Button)
            alea.display = fila.modo == "playlist"
            alea.label = "random 入" if fila.aleatorio else "random 切"
            lista = self.w("#np_fila", OptionList)
            larg = max(12, lista.size.width - 12)
            restam = fila.ordem[fila.pos:]
            lista.clear_options()
            for j, i in enumerate(restam):
                x = fila.faixas[i]
                tit = escape(x["titulo"] if cell_len(x["titulo"]) <= larg
                             else set_cell_size(x["titulo"], larg - 1) + "…")
                dur = tempo(x["dur"])
                lista.add_option(f"[b]再生中  {tit}[/b]   {dur}" if j == 0 else f"[dim]{j:>2}[/]  {tit}   [dim]{dur}[/]")
            lista.highlighted = 0
            resto = sum(fila.faixas[i]["dur"] for i in restam[1:])
            self.w("#np_fila_t").update(f"もうすぐ  {tempo(resto)}" if len(restam) > 1 else "")
            self.np_titulo_txt = f"[b]{escape(f['titulo'])}[/b]"
            self.anda_scan(passo=0)
        dur = self.dur or f["dur"]
        n = f.get("n") or self.fila.pos + 1
        estado = "▶ 再生" if self.tocando else "▮▮ 一時停止"
        estado += " " * (12 - cell_len(estado))  # o kanji ocupa duas colunas
        self.w("#np_visor").update(f"{estado}  {n:02d}   {mmss2(self.seg)} / {mmss2(dur)}")
        self.w("#np_prog", ProgressBar).update(progress=min(self.seg / dur, 1) * 100 if dur else 0)

    def atualiza_tocando(self):
        caixa = self.w("#tocando")
        if not self.fila or self.np_aberto:  # no player, a barra de baixo seria repetida
            caixa.remove_class("ativa")
            self.atualiza_tela()
            return
        caixa.add_class("ativa")
        f = self.fila.atual()
        self.w("#bt_nome", Letreiro).muda(f["titulo"])
        self.w("#bt_comp", Letreiro).muda(self.compositor(f))
        dur = self.dur or f["dur"]
        self.w("#np_barra", ProgressBar).update(progress=min(self.seg / dur, 1) * 100 if dur else 0)
        self.w("#np_tempo").update(tempo(self.seg))
        self.atualiza_tela()

    def compositor(self, f):
        """Quem compôs a faixa, pelos créditos do MusicBrainz; sem créditos, o artista."""
        for papel, nomes in self.creditos_faixa(f, self.album_de(f)):
            if papel in ("Composição", "Autoria", "Letra e música"):
                return nomes
        return f.get("artista", "")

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
            return
        self.fila.alterna_aleatorio()
        prox = self.fila.proxima()
        self.motor_cmd(c="prox", uri=prox["uri"] if prox else None)
        self.atualiza_tocando()
        self.notify("random 入 ON" if self.fila.aleatorio else "random 切 OFF")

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
            self.notify("o arquivo desta faixa não existe mais.", severity="warning")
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
        self.w("#b_pl_criar").display = not nome
        self.w("#pl_meta").display = bool(nome)
        lista = self.w("#pl_faixas", OptionList)
        lista.clear_options()
        if not nome:
            self.pl_faixas = []
            self.w("#pl_titulo").update("nenhuma playlist")
            return
        self.pl_faixas = [self.faixa_de_arquivo(a) for a in le_m3u(nome)]
        fx = self.pl_faixas
        self.w("#pl_titulo").update(escape(nome))
        faltam = sum(1 for f in fx if f.get("falta"))
        self.w("#pl_meta").update(" · ".join(filter(None, [
            f"{len(fx)} faixa{'s' * (len(fx) != 1)}",
            tempo(sum(f["dur"] for f in fx)) if fx else "",
            f"{faltam} faixa{'s' * (faltam != 1)} sem arquivo" if faltam else ""])))
        larg = self.coluna(fx, lista)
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
            self.notify("o arquivo desta faixa não existe mais.", severity="warning")
            return
        fx = self.tocaveis()
        self.toca(Fila(fx, "playlist", fx.index(escolhida), nome=self.pl_nome))

    def nova_playlist(self):
        def criada(nome):
            self.mostra_playlists(nome)
            self.vai_para(f"pl:{nome}")
        self.pede_nome_playlist(criada)

    def pede_nome_playlist(self, depois, texto="nome:", valor=""):
        def resp(nome):
            if not nome:
                return
            nome = disco.nome_seguro(nome)
            if nome != valor and (PLAYLISTS / f"{nome}.m3u8").exists():
                self.notify(f"já existe a playlist {escape(nome)}.", severity="warning")
                return
            if not valor:
                grava_m3u(nome, [])
            depois(nome)
        self.push_screen(PedeNome(texto, valor), resp)

    @on(Button.Pressed, "#b_pl_criar")
    def cria_playlist(self):
        self.nova_playlist()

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
        self.pede_nome_playlist(feito, "nome:", antigo)

    @on(Button.Pressed, "#b_pl_apagar")
    def _botao_remove_playlist(self):
        self.apaga_playlist()

    def apaga_playlist(self, nome=None):
        nome = nome or self.pl_nome
        if not nome:
            return

        def resp(sim):
            if sim:
                erro = self.lixeira(PLAYLISTS / f"{nome}.m3u8")  # como álbuns e vídeos: dá para desfazer
                if erro:
                    self.notify(f"erro: {escape(erro)}", severity="error")
                    return
                self.notify(f"{escape(nome)} foi para a lixeira.")
                if self.pl_nome == nome:
                    self.pl_nome = None
                self.mostra_playlists()
        self.push_screen(Confirma(f"remover playlist {escape(nome)}? (não deleta os arquivos fonte)",
                                  "remover"), resp)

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
            self.notify("faixas do CD entram em playlists depois de extraídas.", severity="warning")
            return
        nomes = nomes_playlists()
        self._escolha = (faixas, nomes, volta)
        caixa = self.w("#escolha")
        self.w("#escolha_titulo").update(f"adicionar {escape(oque)} a:")
        lista = self.w("#escolha_lista", OptionList)
        lista.clear_options()
        lista.add_options(["[b]+[/b] nova playlist"] +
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
            self.notify(f"já estava em {escape(nome)}.")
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
            self.call_from_thread(self.notify, f"erro: {escape(r.stderr.strip()) or 'ejeção falhou'}",
                                  severity="error")

    def action_cancelar(self):
        if self.proc:
            def resp(sim):
                if sim and self.proc:
                    self.proc.terminate()
            fica = "-r" in self.args_tarefa  # com "Ignorar falhas" o parcial fica para retomar
            self.push_screen(Confirma("você escolheu cancelar; arquivo incompleto " +
                                      ("fica guardado para retomar" if fica else "será apagado") + ", confirma?",
                                      "cancelar tarefa", "continuar"), resp)

    def action_sair(self):
        if not self.proc:
            self.exit()
            return

        def resp(sim):
            if sim:
                if self.proc:
                    self.proc.terminate()
                self.exit()
        self.push_screen(Confirma("tarefa em andamento; todo progresso será perdido.", "sair", "continuar"),
                         resp)

    def tipo_tarefa(self):
        return {"mkv": "conversão", "importa-iso": "importação", "importa-musica": "importação"}.get(self.args_tarefa[:1][0] if self.args_tarefa
                                                                    else "", "gravação")

    def ocupado(self):
        if self.proc:
            self.notify("espere a tarefa terminar ou cancele com F9.", severity="warning")
        return bool(self.proc)

    # ---------- assistir ----------

    @on(Button.Pressed, "#b_importar_iso")
    @on(Button.Pressed, "#b_importar_iso2")
    def importa_iso(self):
        def recebeu(arq):
            if arq:
                self.inicia(f"importando {Path(arq).name}", ["importa-iso", "--", arq])
        self.pede_arquivo("importar ISO ou MKV", recebeu, tipos=["iso", "mkv"])

    def importa_iso_musica(self):
        """Os FLACs de dentro de uma ISO (disco de dados) vão para o catálogo."""
        def recebeu(arq):
            if arq:
                self.inicia(f"importando {Path(arq).name}", ["importa-musica", "--", arq])
        self.pede_arquivo("importar ISO de música", recebeu, tipos=["iso"])

    def lixeira(self, caminho):
        """Manda para a lixeira (dá para desfazer pelo Arquivos). Devolve o erro, ou None."""
        try:
            r = subprocess.run(["gio", "trash", "--", str(caminho)], capture_output=True, text=True)
        except OSError:
            return "lixeira indisponível (falta o gio)"
        return (r.stderr.strip().splitlines() or ["não foi para a lixeira"])[-1] if r.returncode else None

    def remove_album(self, alb):
        if not alb or alb.get("chave") == "cd" or not alb.get("pasta"):
            return
        pasta = Path(alb["pasta"])

        def resp(sim):
            if not sim:
                return
            if self.fila and any((f.get("arq") or "").startswith(str(pasta) + os.sep) for f in self.fila.faixas):
                self.para_musica()
            erro = self.lixeira(pasta)
            if erro:
                self.notify(f"erro: {escape(erro)}", severity="error")
                return
            pai = pasta.parent  # a pasta do artista, se ficou vazia, vai junto
            try:
                if pai != self.musicas and pai.is_dir() and not any(pai.iterdir()):
                    pai.rmdir()
            except OSError:
                pass
            self.notify(f"{escape(alb['album'])} foi para a lixeira.")
            self.le_biblioteca()
        self.push_screen(Confirma(f"remover {escape(alb['album'])}? os arquivos vão para a lixeira.", "remover"), resp)

    @on(Button.Pressed, "#b_remover_video")
    def _botao_remove_video(self):
        self.remove_video(self.w("#painel_video", PainelVideo).video)

    def remove_video(self, v):
        if not v:
            return
        arq = Path(v["arq"])

        def resp(sim):
            if not sim:
                return
            erro = self.lixeira(arq)
            if erro:
                self.notify(f"erro: {escape(erro)}", severity="error")
                return
            self.notify(f"{escape(arq.name)} foi para a lixeira.")
            self.atualiza_origens()
        self.push_screen(Confirma(f"remover {escape(arq.name)}? o arquivo vai para a lixeira.", "remover"), resp)

    @on(Button.Pressed, "#b_tocar")
    def tocar(self):
        video = self.w("#painel_video", PainelVideo).video
        if not video:
            return
        v = video["arq"]
        subprocess.run([DISCO, "tocar-dvd", v], stdin=subprocess.DEVNULL, capture_output=True)
        self.notify("abrindo no VLC...")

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
            self.notify("escolha pelo menos uma faixa.", severity="warning")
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
        self.inicia(f"gravando {len(faixas)} faixa{'s' * (len(faixas) != 1)}", args)

    @on(Button.Pressed, "#b_iso")
    def cria_iso(self):
        nome = disco.nome_seguro(self.info.get("rotulo") or "disco")
        args = ["iso"]
        if self.w("#i_resgate").value:
            args.append("-r")
        if self.w("#i_ejetar").value:
            args.append("-e")
        self.inicia(f"gravando {nome}.iso", args + ["--", nome])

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
            "converte só o título mais longo, com todos os áudios e legendas." if menor
            else "aperte ler títulos para ver o que há no disco.")

    def origem_mkv(self):
        v = self.w("#k_origem", Select).value
        if not isinstance(v, str):
            vazios = (["drive vazio"] if self.info.get("tipo") != "dvd" else []) + \
                (["videoteca vazia"] if not any(self.videos.glob("*.iso")) else [])
            self.notify((("; ".join(vazios) + ".").capitalize() if vazios else "escolha uma origem."),
                        severity="warning")
            return None
        return [] if v == "drive" else ["--", v]

    @on(Button.Pressed, "#b_titulos")
    def le_titulos(self):
        origem = self.origem_mkv()
        if origem is None or self.ocupado():
            return
        self.w("#k_aviso").update("lendo os títulos... uma ISO leva segundos; o disco, até um minuto.")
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
                self.notify("escolha pelo menos um título.", severity="warning")
                return
            args = ["mkv", "-t", ",".join(map(str, tits))]
        self.inicia("convertendo para MKV", args + origem)

    def inicia(self, nome, args):
        if self.ocupado():
            return
        le_drive = args[0] in ("rip-cd", "iso") or (args[0] == "mkv" and "--" not in args)
        if self.tocando_cd() and le_drive:
            self.para_musica()
            self.notify("CD parado para liberar o drive.")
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

    def esconde_tarefa(self, n):
        """O painel some depois de terminar, se nenhuma outra tarefa começou nesse meio-tempo."""
        if not self.proc and n == getattr(self, "n_fim", 0):
            self.w("#tarefa").remove_class("ativa")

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
            self.w("#resta").update(f"{d['n']}/{d['de']}" if d.get("de", 0) > 1 else "")
            self.w("#t_total").update(tempo(d["resta"]) if d.get("resta") is not None else "")
            self.w("#t_item").update(tempo(d["resta_item"]) if d.get("resta_item") is not None else "")
        elif d["ev"] == "msg":
            self.w("#log").write(escape(d["texto"]))

    def acabou(self, d):
        self.proc = None
        d["texto"] = minuscula(d.get("texto", ""))
        cor, texto = {"fim": ("green", d.get("texto", "")), "cancelado": ("yellow", "tarefa cancelada."),
                      "erro": ("red", f"erro: {d.get('texto', '')}")}[d["ev"]]
        self.w("#log").write(f"[b {cor}]{escape(texto)}[/]"
                                     + (f"\n{escape(d['caminho'])}" if d.get("caminho") else ""))
        self.w("#resta").update({"fim": "完了 concluído", "cancelado": "中止 cancelado"}.get(d["ev"], "エラー erro"))
        self.n_fim = getattr(self, "n_fim", 0) + 1
        self.set_timer(20 if d["ev"] == "erro" else 6, lambda n=self.n_fim: self.esconde_tarefa(n))
        self.w("#t_total").update("")
        self.w("#t_item").update("")
        if d["ev"] == "fim":
            self.w("#p_total", ProgressBar).update(progress=100)
        self.notify(escape(texto), severity={"fim": "information", "cancelado": "warning"}.get(d["ev"], "error"),
                    timeout=10)
        if d["ev"] != "cancelado" and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-a", "ROKUON", self.nome_tarefa, texto],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if self.args_tarefa[:1] in (["rip-cd"], ["importa-musica"]):  # o álbum novo aparece em Álbuns
            if self.args_tarefa[0] == "importa-musica" and d.get("caminho"):
                self.importado = d["caminho"]
            self.le_biblioteca()
        if self.args_tarefa[:1] == ["iso"] and getattr(self, "depois_da_iso", None):
            self.depois_da_iso = None
            if d["ev"] == "fim" and d.get("caminho"):  # ISO + MKV: converte a partir da ISO gravada
                self.atualiza_origens()
                self.vai_para("mkv")
                self.w("#k_origem", Select).value = d["caminho"]
                self.call_after_refresh(self.le_titulos)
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
        sem = {"VLC": "DVDs não abrem", "MakeMKV": "sem MKV sem perda", "HandBrake": "sem MKV menor",
               "ddrescue": "sem “Ignorar falhas” na ISO"}
        linhas = [f"[green]✔[/] [b]{i['nome'].ljust(10)}[/] {i['para']}" if i["ok"] else
                  f"[yellow]⚠[/] [b]{i['nome'].ljust(10)}[/] não instalado: {sem.get(i['nome'], i['para'])}"
                  for i in ev.get("itens", [])]
        self.call_from_thread(self.w("#d_lista").update, "\n".join(linhas) or f"erro: {escape(erro)}")


if __name__ == "__main__":
    Discos().run()
