"""Interface de terminal do disco. Cada tarefa roda o script `disco` em modo JSON."""
import fcntl
import importlib.machinery
import importlib.util
import json
import os
import random
import re
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import termios
import threading
import time
import unicodedata
import urllib.parse
from pathlib import Path

from rich.cells import cell_len, set_cell_size
from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Color
from textual.css.query import NoMatches
from textual.filter import DimFilter
from textual.containers import Center, Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.theme import Theme
from textual.message import Message
from textual.widget import Widget
from textual.widgets import (Button, Checkbox, ContentSwitcher, Footer, Header, Input, Label,
                             OptionList, ProgressBar, RadioButton, RadioSet, RichLog, Select,
                             SelectionList, Static)

import idiomas  # noqa: E402  (fica ao lado; define o idioma ao ser importado)
import mpris  # noqa: E402
from idiomas import dado, msg, tr, trn  # noqa: E402


def escape(texto):
    """Escapa '[' para o markup do Textual. O escape do rich deixa passar coisas como '[Errno 2]'."""
    return str(texto).replace("[", "\\[")


DISCO = os.environ.get("DISCO_BACKEND") or str(Path(__file__).resolve().parent / "disco")
# no Mac, pelo mesmo Python da interface (o .venv do mac/instalar.sh): o "#!/usr/bin/python3" do
# script lá é o Python da Apple, sem o GStreamer do Homebrew (o tocador e o VLC falhavam calados)
CMD_DISCO = [sys.executable, DISCO] if sys.platform == "darwin" else [DISCO]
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
    ("reproduzir", tr("reproduzir"), [("disco", "◉", tr("disco no drive"))]),
    ("biblioteca", tr("catálogo"), [("albuns", "♫", tr("álbuns")), ("assistir", "▶", tr("videoteca"))]),  # + as playlists e "Nova playlist"
    ("ferramentas", tr("ferramentas"), [("cd", "♪", tr("CD → FLAC")), ("vinil", "◎", tr("vinil → FLAC")),
                                        ("iso", "◉", tr("disco → ISO")), ("mkv", "▦", tr("DVD → MKV")),
                                        ("deps", "⚙", tr("programas"))]),
    ("config", tr("configurações"), [("cores", "◐", tr("cores")), ("fonte", "A", tr("fonte")), ("idioma", "文", tr("idioma")),
                                              ("leitor", "◎", tr("busca por foto")),
                                              ("avisos", "!", tr("avisos"))]),
]
SOLTOS = [("ajuda", "?", tr("ajuda"))]

# avisos que o usuário pode ligar e desligar; os erros não estão aqui: aparecem sempre
AVISOS = [("player", tr("player: volume, ordem, aleatório")), ("acoes", tr("ações: link copiado, capa salva, lixeira")),
          ("busca", tr("buscas: o que o rokuon está procurando")), ("radio", tr("rádio: mensagens do chat")),
          ("avisos", tr("avisos: o que não pôde ser feito"))]
# a cor da caixa: "paleta" segue o tema; as outras são fixas (fundo, texto)
CORES_AVISO = [("paleta", tr("da paleta")), ("vermelho", tr("vermelho")), ("ambar", tr("âmbar")),
               ("verde", tr("verde")), ("azul", tr("azul"))]
FIXAS_AVISO = {"vermelho": ("#ba3c5b", "#ffffff"), "ambar": ("#ffa62b", "#1e1e1e"),
               "verde": ("#4ebf71", "#1e1e1e"), "azul": ("#3b82c4", "#ffffff")}


def config_avisos(cfg):
    """A escolha dos avisos, com os padrões: todos ligados, em caixa, na cor da paleta."""
    a = cfg.get("avisos") if isinstance(cfg.get("avisos"), dict) else {}
    tipos = a.get("tipos") if isinstance(a.get("tipos"), dict) else {}
    return {"modo": a.get("modo") if a.get("modo") in ("todos", "nenhum", "escolhidos") else "todos",
            "tipos": {k: bool(tipos.get(k, True)) for k, _ in AVISOS},
            "estilo": a.get("estilo") if a.get("estilo") in ("caixa", "barra") else "caixa",
            "cor": a.get("cor") if a.get("cor") in dict(CORES_AVISO) else "paleta"}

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
    return disco.plat.familias_fontes()
ACOES_MENU = ("nova_pl", "importar", "importar_iso", "importar_mus")  # itens que fazem algo, sem página
GRAVADO = "[bold #ffffff on #2a5db0]主[/] "  # 主 (dono): gravado por você com o ROKUON, um ícone azul reduzido
# o que o player mostra à direita: v troca, e cada tipo de disco lembra o seu
VISUAIS = [("capa", tr("capa")), ("disco", tr("disco girando")), ("barras", tr("barras do áudio")),
           ("cascata", tr("cascata")), ("notas", tr("créditos")), ("vu", tr("medidores VU")),
           ("fita", tr("fita")), ("nada", tr("nenhuma"))]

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
# os nomes das cores e dos temas no idioma da interface
PALETAS = [(pid, tr(nome), *cores) for pid, nome, *cores in PALETAS]
BORDAS, FUNDOS, TEXTOS = ([(tr(nome), cor) for nome, cor in lista] for lista in (BORDAS, FUNDOS, TEXTOS))
COLUNAS_COR = [("borda", BORDAS, "#cores_borda"), ("fundo", FUNDOS, "#cores_fundo"),
               ("texto", TEXTOS, "#cores_texto")]

IDIOMAS = {"Italian": "italiano", "Portuguese": "português", "English": "inglês",
           "Spanish": "espanhol", "French": "francês", "German": "alemão",
           "Japanese": "japonês", "?": "sem idioma"}
VERSAO = "1.3"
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
  [06] GRAVAR, CONVERTER E TRANSMITIR
  [07] CONFIGURAÇÕES
  [08] TECLAS
  [09] PROGRAMAS EXTERNOS
  [10] QUAL FORMATO ESCOLHER?
  [11] MAIS INFORMAÇÕES

==============================================================================
  [01] INTRODUÇÃO
==============================================================================

  O ROKUON lê, grava e cataloga CDs, vinis e DVDs. Toca CDs e os álbuns
  já gravados, grava CDs e vinis em FLAC, copia discos para ISO,
  converte DVDs para MKV e transmite o que toca para os amigos. A
  coleção mora na sua pasta de músicas; as ISOs, na pasta de vídeos.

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
             embaixo, a da rádio: ((·)) rádio OFF, ou no ar com quem
             está ouvindo. Um clique abre a rádio.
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
  Gravou e ficou sem dados ("Artista desconhecido")? "buscar por foto"
  aparece no álbum: escolha a edição achada, corrija artista, álbum, ano,
  títulos, artistas e compositores das faixas, e aplique. Coletânea: o
  artista do álbum é "Vários" e cada faixa leva o seu. "dados à mão" abre a mesma tela para
  escrever tudo (ou completar depois: fica em todo disco seu que não veio
  do MusicBrainz). As tags, os nomes das faixas e a pasta mudam; o áudio
  não.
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

  m (ou [ mini ]) deixa só o essencial numa janela pequena; m, Esc ou
  [ ▣ ] volta. Arraste por ele para mover a janela; o botão direito abre o
  menu da janela. Com a janela minimizada, os controles de mídia do sistema
  (no GNOME, na área de notificações) mostram a faixa e os botões.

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
      Fora do MusicBrainz? "buscar por foto": escolha (ou arraste para a
      janela) até 3 fotos da capa, contracapa, encarte ou do disco. Um
      modelo local (Ollama) lê o texto; as edições do MusicBrainz com as
      mesmas durações entram na frente, depois os álbuns da Wikipédia com
      a lista de faixas. Sem nenhum, a ficha fica com o que a foto mostra.
      "↗ MusicBrainz" associa o disco à edição no site: da próxima vez ele
      é reconhecido sozinho.
  DVD: [ ▶ ] assiste; [ ↓ gravar ] oferece ISO, MKV ou ISO + MKV.
       Clique na capa (ou Enter nela) para escolher uma imagem.
  Disco de dados (⊟): [ ↓ gravar ] faz a ISO, que vai para a Videoteca.

==============================================================================
  [06] GRAVAR, CONVERTER E TRANSMITIR
==============================================================================

  --- CD → FLAC ---
  Escolha a edição (o MusicBrainz pode ter várias), confira artista e
  álbum, marque as faixas e ↓ gravar. Cada faixa é conferida com o
  índice do CD. Se parar no meio, rode de novo: o que existe é pulado.

  --- Busca por nome ou foto ---
  No topo de CD → FLAC e de Vinil → FLAC, antes de gravar. Digite o
  álbum (e, se quiser, o artista e o código de barras ou o nº de
  catálogo), ou mande fotos: pelo celular (aponte a câmera para o QR)
  ou do computador (escolha ou arraste para a janela). Pela foto, um
  modelo de visão local (Ollama) lê o texto; o MusicBrainz, o Discogs e
  a Wikipédia trazem a edição, a capa e a ficha técnica.

  --- Vinil → FLAC ---
  Com uma interface de áudio USB ligada ao toca-discos.
  1. Diga quantos lados (2 num LP, 4 num álbum duplo) e busque o disco.
     O celular pede o selo de cada lado, na ordem (A, B, C...), e
     depois a capa, se quiser. O selo de cada lado gira no player.
  2. Acerte o ganho pelo medidor: a faixa amarela fica perto de 0 dB, e
     "testar o nível" diz se clipou.
  3. ● gravar lado X. O tempo conta quando a agulha toca o disco; as
     pausas entre as músicas não param nada: ■ parar, ou sozinho no
     tempo máximo de um LP (30 min).
  4. ✓ concluir monta Lado A.flac, Lado B.flac... sem o silêncio das
     pontas, com as músicas como marcas dentro de cada lado.
  No catálogo, num vinil: "cortar silêncio" refaz o corte, e "fotos dos
  selos" põe os selos num disco já gravado.

  --- Disco → ISO ---
  Cópia exata do disco, com menus e extras. "Ignorar falhas" pula os
  trechos riscados, volta neles no fim e retoma se parar (mais lento).

  --- DVD → MKV ---
  Sem perda (MakeMKV): mantém vídeo, áudios, legendas e capítulos dos
  títulos marcados; leia os títulos antes. Menor (HandBrake): recomprime
  só o filme principal em H.265.

  --- Rádio ---
  A caixinha ((·)) rádio abre a rádio. Fonte: o vinil (dá para gravar
  com a rádio no ar, e entrar no ar no meio de um lado) ou o que toca
  no computador (CD, catálogo). Cada amigo tem o próprio link: escreva
  o nome e "+ link novo" mostra o link e o QR, só dessa vez; "tirar"
  corta o amigo na hora. O link abre de qualquer lugar, pela Tailscale
  Funnel. A página mostra a capa, o que toca e um chat: as mensagens
  chegam aqui como aviso, e você responde na janela da rádio.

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
  "tamanho" aumenta ou diminui a letra na janela, de 80% a 200%; o mesmo
  com ctrl+= e ctrl+- (ctrl+0 volta a 100%).

  --- Idioma ---
  português, English, 日本語. Enter troca, e a interface reinicia.

  --- Busca por foto ---
  O modelo do Ollama que lê as fotos: rápido (4B), melhor (8B, o padrão)
  ou o mais forte (30B, roda na memória RAM e leva minutos).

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
  m        mini player

  TELA                             GERAL
  esc      menu / volta            f5       relê disco e pastas
  f2       menu lateral            f8       ejeta
  f3       lista de álbuns         f9       cancela a tarefa
  f4       capa
  ← → ↑ ↓  anda pela tela (painéis, botões, listas); clique também vale
  tab      muda de campo           ctrl+q   sai
  ctrl+= ctrl+-  letra maior/menor (na janela; ctrl+0 volta)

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


def erro_(texto):
    """Aviso de erro: "erro: ..." com a frase do backend (ou do sistema) no idioma da interface."""
    return tr("erro: {x}", x=escape(msg(str(texto))))


def ajusta(texto, n):
    """Como ljust, mas contando colunas: letras japonesas ocupam duas."""
    return texto + " " * max(0, n - cell_len(texto))


FILHOS = set()  # consultas em andamento (ficha, títulos...): ao sair, são encerradas


def roda_json(*args):
    """Roda o disco e devolve (último evento útil, mensagem de erro)."""
    proc = subprocess.Popen([*CMD_DISCO, *args], env=AMBIENTE, stdin=subprocess.DEVNULL,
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
        erro = (r.stderr.strip().splitlines() or [tr("sem resposta")])[-1]
    return ev, msg(erro)


def quantas(faixas):
    """'12 faixas', ou '4 lados' num vinil."""
    n = len(faixas)
    if any(f.get("lado") for f in faixas):
        return trn("1 lado", "{n} lados", n)
    return trn("1 faixa", "{n} faixas", n)


def gb(n):
    return f"{n/1e9:.2f} GB" if n >= 1e9 else f"{n/1e6:.0f} MB"


def tempo(seg):
    if seg is None:
        return tr("calculando")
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

# tamanho da fonte na janela (escala do VTE), em configurações → fonte ou Ctrl+= / Ctrl+- / Ctrl+0
TAMANHOS = (0.8, 0.9, 1.0, 1.1, 1.2, 1.35, 1.5, 1.7, 2.0)


def tamanho_fonte(cfg):
    t = cfg.get("tamanho", 1.0)
    return t if t in TAMANHOS else 1.0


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


def contraste(a, b):
    """A razão de contraste entre duas cores (WCAG): 4,5 é o mínimo para texto ler bem."""
    def luz(c):
        canais = [x / 255 for x in (c.r, c.g, c.b)]
        r, g, b = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in canais]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    claro, escuro = sorted((luz(a), luz(b)), reverse=True)
    return (claro + 0.05) / (escuro + 0.05)


def forca_dim(cores):
    """Quanto do texto sobra no [dim]: 72%, ou mais nos temas de pouco contraste, como o petróleo."""
    fundo, texto = Color.parse(cores["fundo"]), Color.parse(cores["texto"])
    return next((f for f in (0.72, 0.78, 0.84, 0.9) if contraste(fundo.blend(texto, f), fundo) >= 4.5), 0.95)


def tema(cores, cor_aviso="paleta"):
    """Tema do Textual com fundo, borda, texto e destaque escolhidos, tudo em cores sólidas.
    cor_aviso é a cor das caixas de aviso: a da paleta (destaque sobre o painel) ou uma fixa."""
    fundo, borda = Color.parse(cores["fundo"]), Color.parse(cores["borda"])
    texto, destaque = Color.parse(cores["texto"]), Color.parse(cores["destaque"])
    claro = fundo.brightness > 0.5
    mexe = fundo.darken if claro else fundo.lighten
    secundario = next((c for c in (texto.blend(fundo, f) for f in (0.25, 0.18, 0.1)) if contraste(c, fundo) >= 4.5), texto)
    nome = "rokuon-" + "".join(c.hex[1:] for c in (fundo, borda, texto, destaque))
    if cor_aviso in FIXAS_AVISO:
        aviso_f, aviso_t = (Color.parse(c) for c in FIXAS_AVISO[cor_aviso])
        nome += "-" + cor_aviso
    else:  # da paleta: o texto da cor do tema, sobre o painel, com a borda no destaque
        aviso_f, aviso_t = mexe(0.08), texto
    aviso_b = aviso_f if cor_aviso in FIXAS_AVISO else destaque
    return Theme(
        name=nome.lower(), primary=destaque.hex, secondary=destaque.darken(0.15).hex,
        accent="#ffa62b", warning="#ffa62b", error="#ba3c5b", success="#4ebf71",
        foreground=texto.hex, background=fundo.hex,
        surface=mexe(0.04).hex, panel=mexe(0.08).hex, dark=not claro,
        # o texto secundário fica legível na fonte fina e com a tela de tubo
        variables={"borda": borda.hex, "borda-suave": borda.blend(fundo, 0.55).hex,
                   "text-muted": secundario.hex,
                   "aviso-fundo": aviso_f.hex, "aviso-texto": aviso_t.hex, "aviso-borda": aviso_b.hex},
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


def sem_acento(texto):
    """Para buscar e ordenar: "Maré" e "mare" são a mesma coisa."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(texto)) if not unicodedata.combining(c)).casefold()


ORDENS = [("artista", "artista"), ("titulo", "título"), ("ano", "ano")]
ORDENS_VIDEOS = [("titulo", "título"), ("ano", "ano"), ("tamanho", "tamanho")]

# a busca aceita termos como ano:1970-1979 selo:imaginario -"ao vivo"; cada campo vale em qualquer idioma
# TODO: gênero. Os discos ainda não leem a tag GENRE; ela entraria aqui como mais um campo.
CAMPOS_BUSCA = {
    "album": "album", "álbum": "album", "アルバム": "album",
    "titulo": "album", "título": "album", "title": "album", "タイトル": "album",
    "artista": "artista", "artist": "artista", "アーティスト": "artista",
    "faixa": "faixa", "track": "faixa", "song": "faixa", "曲": "faixa",
    "ano": "ano", "year": "ano", "年": "ano",
    "selo": "selo", "label": "selo", "レーベル": "selo",
    "cat": "catalogo", "catalogo": "catalogo", "catálogo": "catalogo", "catalog": "catalogo",
    "comp": "comp", "compositor": "comp", "composer": "comp", "作曲": "comp",
    "cred": "cred", "credito": "cred", "crédito": "cred", "credit": "cred", "クレジット": "cred",
    "arquivo": "arquivo", "file": "arquivo", "ファイル": "arquivo",
    "tipo": "tipo", "type": "tipo", "formato": "tipo", "format": "tipo", "形式": "tipo",
    "tem": "tem", "has": "tem", "あり": "tem",
    "sem": "sem", "no": "sem", "without": "sem", "なし": "sem",
    "tam": "tam", "size": "tam", "サイズ": "tam",
}
VALORES_BUSCA = {  # o que tipo:, tem: e sem: aceitam
    "vinyl": "vinil", "lp": "vinil", "レコード": "vinil",
    "cover": "capa", "ジャケット": "capa", "poster": "capa", "pôster": "capa", "ポスター": "capa",
    "主": "gravado", "dono": "gravado", "ripped": "gravado", "owned": "gravado",
    "data": "dados", "データ": "dados",
}
UNIDADES_BUSCA = {"kb": 1e3, "mb": 1e6, "gb": 1e9}


def analisa_busca(texto):
    """O texto da busca em termos (campo, valor, nega). Palavra solta tem campo None; um "campo:"
    desconhecido (um título com dois-pontos, por exemplo) vale como palavra solta."""
    termos = []
    for nega, campo, aspas, valor in re.findall(r'(-?)(?:([^\s:"]+):)?(?:"([^"]*)"|(\S+))', texto):
        conhecido = CAMPOS_BUSCA.get(sem_acento(campo)) or CAMPOS_BUSCA.get(campo)
        v = aspas or valor
        if campo and not conhecido:
            v, conhecido = f"{campo}:{v}", None
        if v and v != "-":
            termos.append((conhecido, sem_acento(v), bool(nega)))
    return termos


def _ano_confere(ano, v):
    """ano:1979, ano:197 (a década) ou ano:1970-1979."""
    m = re.fullmatch(r"(\d{4})-(\d{4})", v)
    if m:
        return bool(ano) and m[1] <= ano <= m[2]
    return bool(ano) and ano.startswith(v)


def _tam_confere(bytes_, v):
    """tam:>1gb, tam:<700mb."""
    m = re.fullmatch(r"([<>])(\d+(?:[.,]\d+)?)(kb|mb|gb)?", v)
    if not m or bytes_ is None:
        return False
    limite = float(m[2].replace(",", ".")) * UNIDADES_BUSCA.get(m[3] or "mb")
    return bytes_ > limite if m[1] == ">" else bytes_ < limite


def confere_busca(termos, campos, tipos=(), tem=(), ano="", tamanho=None):
    """Se um disco passa em todos os termos. `campos`: {campo: texto sem acento}, com "tudo";
    `tipos`: o que tipo: aceita; `tem`: o que tem: acha (sem: é o contrário)."""
    for campo, v, nega in termos:
        v2 = VALORES_BUSCA.get(v, v)
        if campo is None:
            achou = v in campos.get("tudo", "")
        elif campo == "ano":
            achou = _ano_confere(ano, v)
        elif campo == "tipo":
            achou = v2 in tipos
        elif campo == "tem":
            achou = v2 in tem
        elif campo == "sem":
            achou = v2 not in tem
        elif campo == "tam":
            achou = _tam_confere(tamanho, v)
        else:
            achou = v in campos.get(campo, "")
        if achou == nega:
            return False
    return True


# ---------- widgets ----------

class Menu(OptionList):
    """Menu lateral em grupos que abrem e fecham. Só um grupo fica aberto por vez."""
    BINDINGS = [
        Binding("enter", "select", tr("abrir"), show=False),
        Binding("right", "direita", show=False),
        Binding("left", "esquerda", show=False),
        Binding("delete", "remove", tr("remover"), show=False),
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
            saida.insert(0, ("agora", "♪", tr("tocando agora"), 0))
        if g == "biblioteca":
            imp = f"[dim]{tr('importar')}[/]"
            saida = [("albuns", "♫", tr("álbuns"), 0), ("importar", "↑", imp, 1),
                     ("assistir", "▶", tr("videoteca"), 0), ("importar_iso", "↑", imp, 1),
                     ("playlists", "≡", tr("playlists"), 0)]
            for nome in self.playlists:
                curto = nome if cell_len(nome) <= 24 else set_cell_size(nome, 23) + "…"
                saida.append((f"pl:{nome}", "≡", escape(curto), 1))
            saida.append(("nova_pl", "+", f"[dim]{tr('criar')}[/]", 1))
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
            self.update(tr("[dim]↑ inserir capa[/]"))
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


class Cascata(Widget):
    """O som descendo pela tela: cada linha é um instante, cada coluna uma frequência, a cor é a
    força. Usa as mesmas medidas das barras; cada célula guarda dois instantes (meio-bloco)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.linhas, self.ultimo = [], 0.0

    def recebe(self, v):
        agora = time.monotonic()
        if agora - self.ultimo < 0.09:  # as medidas chegam a cada 50 ms: é rápido demais para ler
            return
        self.ultimo = agora
        self.linhas = [v] + self.linhas[:2 * max(self.size.height, 1) - 1]
        self.refresh()

    def render(self):
        larg, alt = self.size
        cores = self.app.cfg["cores"]
        fundo, dest, texto = (Color.parse(cores[k]) for k in ("fundo", "destaque", "texto"))
        tons = [fundo.blend(dest, k / 4).hex if k <= 4 else dest.blend(texto, (k - 4) / 4).hex for k in range(9)]

        def tom(linha, x):
            if not linha:
                return tons[0]
            return tons[min(8, round(linha[int(x * len(linha) / larg)] * 8))]
        saida = Text(no_wrap=True)
        for y in range(alt):
            if y:
                saida.append("\n")
            cima = self.linhas[2 * y] if 2 * y < len(self.linhas) else None
            baixo = self.linhas[2 * y + 1] if 2 * y + 1 < len(self.linhas) else None
            for x in range(larg):
                saida.append("▀", style=f"{tom(cima, x)} on {tom(baixo, x)}")
        return saida


class Medidores(Widget):
    """Os medidores de VU. Na janela, ela desenha os ponteiros por cima; no terminal, em barras."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.niveis = [0.0, 0.0]

    def recebe(self, niveis):
        self.niveis = niveis
        self.refresh()

    def render(self):
        if self.app.ponte:
            return Text("")
        larg, alt = self.size
        barra = max(8, larg - 8)
        vermelho = int(barra * 0.8)
        cores = self.app.cfg["cores"]
        saida = Text(no_wrap=True)
        saida.append("\n" * max(0, alt // 2 - 2))
        for nome, nivel in zip("LR", self.niveis):
            cheio = round(nivel * barra)
            saida.append(f" {nome} ", style=cores["texto"])
            saida.append("█" * min(cheio, vermelho), style=cores["texto"])
            saida.append("█" * max(0, cheio - vermelho), style="#e0523f")
            saida.append("░" * (barra - cheio) + "\n\n", style=cores["borda"])
        return saida


class Fita(Widget):
    """As bobinas de fita. Na janela, ela desenha; no terminal, em caracteres: a fita passa de uma
    bobina para a outra enquanto a faixa toca."""
    GIROS = "|/-\\"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.k = 0

    def on_mount(self):
        self.set_interval(0.25, self._gira)

    def _gira(self):
        if self.display and not self.app.ponte and self.app.tocando:
            self.k += 1
            self.refresh()

    def render(self):
        app = self.app
        if app.ponte:
            return Text("")
        larg, alt = self.size
        dur = app.dur or 1
        fr = min(app.seg / dur, 1) if dur else 0
        cores = app.cfg["cores"]
        giro = self.GIROS[self.k % 4]
        tira = max(4, larg - 26)
        andou = round(fr * tira)
        arte = ["   .-----.    " + " " * tira + "   .-----.   ",
                f"  /   {giro}   \\  " + " " * tira + f"  /   {giro}   \\  ",
                "  \\       /--" + "═" * andou + "─" * (tira - andou) + "--\\       /  ",
                "   '-----'    " + " " * tira + "   '-----'   "]
        saida = Text("\n" * max(0, (alt - len(arte)) // 2), no_wrap=True)
        saida.append("\n".join(x.center(larg) for x in arte), style=cores["texto"])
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
        yield Label(tr("drive"), id="cx_rotulo")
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


class CaixaRadio(Horizontal):
    """A rádio para os amigos, embaixo do drive: OFF, ou no ar com quem está ouvindo."""

    def compose(self) -> ComposeResult:
        yield Label("((·))", id="rd_icone")
        yield Label(tr("rádio"), id="rd_rotulo")
        yield Letreiro("OFF", id="rd_texto")

    def mostra(self, texto, no_ar=False):
        self.query_one("#rd_icone").set_class(no_ar, "ar")
        self.query_one(Letreiro).muda(texto)

    def on_click(self):
        self.app.push_screen(Radio())


MODOS_MIC = [("so_rokuon", tr("só o ROKUON")), ("misto", tr("ROKUON baixo + microfone")), ("so_mic", tr("só o microfone"))]


GRUPOS_RADIO = [
    ("som", tr("som"), [("vinil", tr("vinil")), ("cd", tr("CD")), ("tocando", tr("o que toca no ROKUON"))]),
    ("album", tr("álbum"), [("colecao", tr("na coleção")), ("buscar", tr("buscar por nome ou foto"))]),
    ("amigos", tr("amigos"), [("amigos", tr("links e QR"))]),
    ("modo", tr("modo do som"), MODOS_MIC),
    ("mic", tr("microfone"), []),  # os microfones do sistema, achados na hora
]


class MenuRadio(OptionList):
    """Os comandos da rádio, em grupos que abrem e fecham (um aberto por vez), como o menu principal."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.aberto, self.ids = "som", []

    def monta(self):
        app = self.app
        atual = {k: app.radio_fonte == k for k in ("tocando", "cd", "vinil")}
        antes = self.ids[self.highlighted] if self.highlighted is not None and self.highlighted < len(self.ids) else None
        self.clear_options()
        self.ids = []
        for g, nome, itens in GRUPOS_RADIO:
            if g == "album" and app.radio_fonte not in ("vinil", "cd"):
                continue
            if g == "mic" and not disco.RadioSaida.pode():
                continue
            self.add_option(f"[b]{'▾' if g == self.aberto else '▸'} {nome}[/b]")
            self.ids.append(("g", g))
            if g != self.aberto:
                continue
            if g == "mic":
                escolhido = app.cfg.get("radio_mic") or ""
                itens = [("", tr("padrão do sistema"))] + [(m["id"], m["nome"]) for m in app.radio_mics]
            for pid, rot in itens:
                if g == "som" and pid not in app.radio_fontes():
                    continue
                marca = atual.get(pid, g == "modo" and app.radio.get("modo", "so_rokuon") == pid)
                if g == "mic":
                    marca = pid == escolhido
                self.add_option(f"   {'✓' if marca else ' '} {rot}")
                self.ids.append((g, pid))
        if antes in self.ids:
            self.highlighted = self.ids.index(antes)
        elif self.ids:
            self.highlighted = 0


class Radio(Screen):
    """A rádio para os amigos, numa tela só: comandos à esquerda (em grupos), o que está no ar e a
    busca do álbum no meio, o chat à direita. Cada amigo tem o próprio link, que aparece com o QR
    só ao cadastrar."""
    BINDINGS = [Binding("escape", "app.pop_screen", tr("voltar")), Binding("m", "modo", tr("microfone"))]

    def compose(self) -> ComposeResult:
        app = self.app
        with Horizontal(id="rt"):
            with Vertical(id="rt_esq"):
                yield MenuRadio(id="rt_menu")
            with Vertical(id="rt_centro"):
                yield Static(id="rd_estado")
                with ContentSwitcher(initial="rt_agora", id="rt_paginas"):
                    with Vertical(id="rt_fonte"):
                        yield Static(tr("[b]o que vai tocar na rádio?[/b]"))
                        with Horizontal(classes="botoes"):
                            yield Button(tr("vinil"), variant="primary", id="rt_f_vinil")
                            yield Button(tr("CD"), variant="primary", id="rt_f_cd")
                            yield Button(tr("o que toca no ROKUON"), id="rt_f_tocando")
                    with Vertical(id="rt_agora"):
                        yield Static(id="rt_tocando")
                        with Horizontal(classes="botoes", id="rd_micbox"):
                            yield Button(id="rd_modo")
                            yield Static(id="rd_micnivel")
                        with Horizontal(classes="botoes"):
                            yield Button(tr("● entrar no ar"), variant="primary", id="rd_liga")
                    with Vertical(id="rt_pergunta"):
                        yield Static(tr("[b]este álbum está na sua coleção?[/b]"))
                        with Horizontal(classes="botoes"):
                            yield Button(tr("sim, escolher"), variant="primary", id="rt_sim")
                            yield Button(tr("não, buscar"), id="rt_nao")
                    with Vertical(id="rt_colecao"):
                        yield Input(placeholder=tr("buscar: álbum, artista"), id="rt_filtro", classes="compacto")
                        yield OptionList(id="rt_albuns", classes="lista")
                    with VerticalScroll(id="rt_amigos"):
                        yield Static(tr("cada amigo tem o próprio link; só quem tem um link ouve. o link vale até você tirar o amigo."),
                                     classes="nota")
                        yield Static("…", id="rd_amigos")
                        yield Input(placeholder=tr("nome do amigo"), id="rd_nome", classes="compacto")
                        with Horizontal(classes="botoes"):
                            yield Button(tr("tirar"), id="rd_tira")
                            yield Button(tr("copiar link"), id="rd_copia")
                            yield Button(tr("+ link novo"), variant="primary", id="rd_novo")
                        yield Static(id="rd_qr")
                        yield Static(id="rd_link", classes="nota")
            with Vertical(id="rt_dir"):
                yield Static(tr("[b]chat[/b]"))
                with VerticalScroll(id="rt_chat_rolagem"):
                    yield Static(id="rd_chat")
                yield Input(placeholder=tr("responder no chat…"), id="rd_msg", classes="compacto", max_length=300)
        yield Footer()

    def on_mount(self):
        self.link = None
        self.query_one("#rd_copia", Button).display = False
        self.app.radio_novas = 0
        if not self.app.vin["entradas"] and not self.app.vin.get("lendo"):
            self.app.vin["lendo"] = True
            self.app.le_entradas()
        self.query_one("#rt_menu", MenuRadio).monta()
        self.acha_microfones()
        if self.app.radio_fonte is None and not self.app.radio.get("proc"):
            self.pagina("rt_fonte")  # antes de tudo: o que vai tocar
        self.atualiza()
        self.le_amigos()

    @work(thread=True, group="radio_mics")
    def acha_microfones(self):
        ev, _ = roda_json("microfones")
        self.app.call_from_thread(self.mostra_microfones, (ev or {}).get("microfones") or [])

    def mostra_microfones(self, lista):
        self.app.radio_mics = lista
        self.query_one("#rt_menu", MenuRadio).monta()

    def on_screen_resume(self):
        self.app.radio_novas = 0
        self.atualiza()

    def pagina(self, nome):
        self.query_one("#rt_paginas", ContentSwitcher).current = nome

    @on(Button.Pressed, "#rd_copia")
    def copia_link(self):
        if not self.link:
            return
        for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"], ["pbcopy"]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.run(cmd, input=self.link.encode(), timeout=3, check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self.app.notify(tr("link copiado."))
                    return
                except (OSError, subprocess.SubprocessError):
                    continue
        self.app.copy_to_clipboard(self.link)
        self.app.notify(tr("link copiado."))

    def atualiza(self):
        app = self.app
        r = app.radio
        no_ar = r.get("proc") is not None
        self.query_one("#rd_liga", Button).label = tr("■ sair do ar") if no_ar else tr("● entrar no ar")
        fontes = app.radio_fontes()
        for k in ("vinil", "cd", "tocando"):
            self.query_one(f"#rt_f_{k}", Button).display = k in fontes
        if not no_ar and app.radio_fonte not in (None, *fontes):  # o drive ou a interface foram desligados
            app.radio_fonte, app.radio_alb = None, None
            self.pagina("rt_fonte")
        if r.get("erro"):
            txt = tr("[dim]erro: {x}[/]", x=escape(minuscula(r["erro"])))
        elif no_ar and not r.get("url"):
            txt = tr("abrindo…")
        elif no_ar:
            quem = r.get("nomes") or []
            txt = tr("[b]no ar[/b] · ouvindo: {x}", x=escape(", ".join(quem))) if quem else tr("[b]no ar[/b] · ninguém ouvindo ainda")
        else:
            txt = tr("fora do ar")
        self.query_one("#rd_estado", Static).update(txt)
        self.query_one("#rt_tocando", Static).update(app.radio_texto_agora())
        self.query_one("#rd_micbox").display = disco.RadioSaida.pode()
        modo = r.get("modo", "so_rokuon")
        self.query_one("#rd_modo", Button).label = tr("som: {x}  (m)", x=dict(MODOS_MIC)[modo])
        self.nivel_mic()
        conversa = r.get("chat") or []
        self.query_one("#rd_chat", Static).update("\n".join(
            f"[dim]{m['hora']}[/] [b]{escape(m['quem'])}{' ♪' if m['dono'] else ''}:[/b] {escape(m['texto'])}"
            for m in conversa[-100:]) or tr("[dim]chat: as mensagens dos amigos aparecem aqui.[/]"))
        self.query_one("#rt_chat_rolagem").scroll_end(animate=False)
        self.query_one("#rd_msg", Input).disabled = not no_ar
        self.query_one("#rt_menu", MenuRadio).monta()

    def escolhe_fonte(self, v):
        """vinil e CD perguntam logo se o álbum está na coleção; o que toca no ROKUON já sabe o que toca."""
        app = self.app
        if app.radio.get("proc"):
            app.notify(tr("saia do ar para trocar o som."), severity="warning")
            return
        if v not in app.radio_fontes():
            app.notify(tr("nenhuma entrada de áudio encontrada.") if v == "vinil" else tr("sem drive."),
                       severity="warning")
            return
        app.radio_fonte, app.radio_alb = v, None
        menu = self.query_one("#rt_menu", MenuRadio)
        menu.aberto = "album" if v in ("vinil", "cd") else "som"
        self.pagina("rt_pergunta" if v in ("vinil", "cd") else "rt_agora")
        self.atualiza()

    @on(Button.Pressed, "#rt_f_vinil")
    def f_vinil(self):
        self.escolhe_fonte("vinil")

    @on(Button.Pressed, "#rt_f_cd")
    def f_cd(self):
        self.escolhe_fonte("cd")

    @on(Button.Pressed, "#rt_f_tocando")
    def f_tocando(self):
        self.escolhe_fonte("tocando")

    @on(OptionList.OptionSelected, "#rt_menu")
    def escolhe_comando(self, e):
        menu, app = self.query_one("#rt_menu", MenuRadio), self.app
        tipo, v = menu.ids[e.option_index]
        if tipo == "g":
            menu.aberto = "" if menu.aberto == v else v
            menu.monta()
            return
        if tipo == "som":
            self.escolhe_fonte(v)
        elif tipo == "album":
            self.pagina("rt_colecao" if v == "colecao" else "rt_agora")
            if v == "colecao":
                self.lista_albuns()
                self.query_one("#rt_filtro", Input).focus()
            else:
                self.busca_album()
        elif tipo == "amigos":
            self.pagina("rt_amigos")
        elif tipo == "mic":
            app.radio_escolhe_mic(v)
        elif tipo == "modo":
            if app.radio.get("proc"):
                app.radio_modo(v)
            else:
                app.notify(tr("entre no ar para usar o microfone."), severity="warning")

    @on(Button.Pressed, "#rt_sim")
    def sim_na_colecao(self):
        self.pagina("rt_colecao")
        self.lista_albuns()
        self.query_one("#rt_filtro", Input).focus()

    @on(Button.Pressed, "#rt_nao")
    def nao_na_colecao(self):
        self.pagina("rt_agora")
        self.busca_album()

    def busca_album(self):
        """A busca por nome ou foto do vinil ou do CD: o que ela achar vai para a página dos amigos."""
        if self.app.radio_fonte == "cd":
            self.app.foto_cd()
        else:
            self.app.foto_vinil()

    @on(Input.Changed, "#rt_filtro")
    def filtra_albuns(self):
        self.lista_albuns()

    def lista_albuns(self):
        termo = unicodedata.normalize("NFKD", self.query_one("#rt_filtro", Input).value.lower())
        termo = "".join(c for c in termo if not unicodedata.combining(c))
        self.albuns = [a for a in self.app.biblioteca
                       if all(t in "".join(c for c in unicodedata.normalize("NFKD", f"{a['artista']} {a['album']}".lower())
                                           if not unicodedata.combining(c)) for t in termo.split())]
        lista = self.query_one("#rt_albuns", OptionList)
        lista.clear_options()
        lista.add_options([escape(f"{dado(a['artista'])} — {a['album']}") for a in self.albuns[:300]])

    @on(OptionList.OptionSelected, "#rt_albuns")
    def escolhe_album(self, e):
        a = self.albuns[e.option_index]
        self.app.radio_alb = {"titulo": a["album"], "artista": dado(a["artista"]), "capa": a.get("capa")}
        self.app.radio_info()
        self.pagina("rt_agora")
        self.atualiza()

    def nivel_mic(self):
        r = self.app.radio
        if r.get("modo", "so_rokuon") == "so_rokuon":
            self.query_one("#rd_micnivel", Static).update(tr("[dim]microfone desligado[/]"))
            return
        n = round(r.get("nivel_mic", 0) * 12)
        self.query_one("#rd_micnivel", Static).update(f"🎙 [b]{'█' * n}[/b][dim]{'░' * (12 - n)}[/]")

    @on(Button.Pressed, "#rd_modo")
    def action_modo(self):
        self.app.radio_modo()

    @on(Button.Pressed, "#rd_modo")
    def action_modo(self):
        self.app.radio_modo()

    @on(Input.Submitted, "#rd_msg")
    def responde(self):
        campo = self.query_one("#rd_msg", Input)
        if campo.value.strip():
            self.app.radio_chat(campo.value.strip())
            campo.value = ""

    @work(thread=True, group="radio_amigos")
    def le_amigos(self, *args):
        ev, erro = roda_json("radio-amigos", *args)
        self.app.call_from_thread(self.mostra_amigos, ev, erro)

    def mostra_amigos(self, ev, erro):
        if erro:
            self.query_one("#rd_link", Static).update(tr("[dim]erro: {x}[/]", x=escape(minuscula(erro))))
            return
        if ev.get("ev") == "amigo":
            self.query_one("#rd_nome", Input).value = ""
            self.link = ev.get("url") or None
            self.query_one("#rd_copia", Button).display = bool(self.link)
            if ev.get("url"):
                qr = qr_estilizado(ev["url"], self.app.cfg["cores"])
                self.query_one("#rd_qr", Static).update(qr or "")
                self.query_one("#rd_link", Static).update(
                    tr("link de {n} (só aparece agora; mande só para essa pessoa):\n{u}", n=escape(ev["nome"]), u=escape(ev["url"])))
            else:
                self.query_one("#rd_qr", Static).update("")
                self.query_one("#rd_link", Static).update(tr("o link de {n} não funciona mais.", n=escape(ev["nome"])))
            self.le_amigos()
            return
        nomes = ev.get("nomes") or []
        self.query_one("#rd_amigos", Static).update(
            escape(", ".join(nomes)) if nomes else tr("[dim]ninguém ainda: escreva um nome e gere o link.[/]"))

    @on(Button.Pressed, "#rd_novo")
    @on(Input.Submitted, "#rd_nome")
    def novo(self):
        nome = self.query_one("#rd_nome", Input).value.strip()
        if nome:
            self.le_amigos("--novo", nome)

    @on(Button.Pressed, "#rd_tira")
    def tira(self):
        nome = self.query_one("#rd_nome", Input).value.strip()
        if nome:
            self.le_amigos("--tira", nome)

    @on(Button.Pressed, "#rd_liga")
    def liga(self):
        if self.app.radio.get("proc"):
            self.app.desliga_radio()
        elif self.app.radio_fonte is None:
            self.pagina("rt_fonte")
            return
        else:
            self.app.liga_radio(self.app.radio_fonte)
        self.atualiza()


class MiniRadio(Static):
    """A rádio, fixa embaixo da tela enquanto está no ar: quem ouve, o que toca, o som e as últimas
    mensagens. Um clique abre a rádio inteira."""

    def on_click(self):
        self.app.push_screen(Radio())

    def atualiza(self):
        app = self.app
        r = app.radio
        no_ar = r.get("proc") is not None
        self.display = no_ar
        if not no_ar:
            return
        quem = r.get("nomes") or []
        ouve = trn("1 ouvindo", "{n} ouvindo", len(quem)) + (f" ({escape(', '.join(quem))})" if quem and len(quem) <= 4 else "")
        modo = r.get("modo", "so_rokuon")
        mic = ""
        if modo != "so_rokuon":
            n = round(r.get("nivel_mic", 0) * 8)
            mic = f"  🎙 [b]{'█' * n}[/b][dim]{'░' * (8 - n)}[/]"
        novas = f"  [b #ffffff on #d9534f] {app.radio_novas} [/]" if app.radio_novas else ""
        linhas = [f"[b #d9534f]((·)) {tr('no ar') if r.get('url') else tr('abrindo…')}[/] · {ouve} · "
                  f"{dict(MODOS_MIC)[modo]}{mic}{novas}"]
        if not app.mini:
            linhas.append(app.radio_texto_agora(curto=True))
        conversa = (r.get("chat") or [])[-(1 if app.mini else 2):]
        linhas += [f"[dim]{m['hora']}[/] [b]{escape(m['quem'])}{' ♪' if m['dono'] else ''}:[/b] {escape(m['texto'])}"
                   for m in conversa]
        t = Text.from_markup("\n".join(linhas))
        t.no_wrap, t.overflow = True, "ellipsis"
        self.update(t)


class LogoDisco(Static):
    """O disco do ROKUON girando. Na janela fica liso e a janela desenha por cima; no
    terminal mostra os quadros em blocos que o motor prepara."""


class ListaTemas(OptionList):
    """Os temas: Del remove um tema salvo."""
    BINDINGS = [Binding("delete", "remove", tr("remover"))]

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
        Binding("escape", "app.fecha_tela_tocando", tr("voltar")),
        Binding("left_square_bracket", "app.anterior", tr("anterior")),
        Binding("right_square_bracket", "app.proxima", tr("próxima")),
        Binding("x", "app.parar", tr("parar")),
        Binding("v", "app.troca_visual", tr("visualização")),
        Binding("m", "app.mini", tr("mini player")),
        Binding("minus", "app.volume(-5)", tr("volume"), key_display="- ="),
    ]

    def on_resize(self):
        self.app.ajusta_np()

    def compose(self) -> ComposeResult:
        with Vertical(id="np_esq"):
            yield Static(id="np_titulo", classes="titulo")
            yield Static(id="np_album", classes="nota")
            yield Static(id="np_artista")
            yield Label(id="np_fila_t", classes="nota")
            yield OptionList(id="np_fila", classes="lista")
            yield Static(id="np_creditos")
        with Container(id="np_dir"):  # o visual: só um aparece por vez (Discos.mostra_visual)
            yield Capa(id="np_capa", classes="capa")
            yield LogoDisco(id="np_vinil")
            yield Espectro(id="np_esp", classes="np_cheio")
            yield Cascata(id="np_cascata", classes="np_cheio")
            yield Medidores(id="np_vu", classes="np_cheio")
            yield Fita(id="np_fita", classes="np_cheio")
            with VerticalScroll(id="np_notas_caixa", classes="np_cheio"):
                yield Static(id="np_notas")
        with Vertical(id="np_deck"):  # a frente do aparelho: o visor, o tempo e as teclas
            with Horizontal(id="np_deck_linha"):
                yield Static(id="np_visor")  # o visor do videocassete
                yield BarraTempo(total=100, show_percentage=False, show_eta=False, id="np_prog")
            with Horizontal(id="np_mini_linha"):  # só no mini player: o que a fila e a tarefa diriam
                yield Static(id="np_a_seguir")
                yield Static(id="np_mini_tarefa")
            with Horizontal(id="np_teclas"):
                yield Button("[ ◀◀ ]", id="np_ant")
                yield Button("[ ▶ ]", id="np_play")
                yield Button("[ ▮▮ ]", id="np_pausa")
                yield Button("[ ■ ]", id="np_stop")
                yield Button("[ ▶▶ ]", id="np_prox")
                yield Button(tr("random"), id="np_alea")
                yield Button(tr("[ mini ]"), id="np_mini")


class LogoAbertura(Capa, can_focus=False):
    """O logo na abertura: mostra como uma capa, mas o clique só fecha a abertura."""

    def on_click(self, e):
        e.prevent_default()


class Abertura(Screen):
    """O logo do ROKUON ao abrir, com o nome, a versão e a autoria. Some sozinha, ou com qualquer
    tecla ou clique. Na janela, o logo é a imagem de verdade; no terminal, em blocos."""

    def __init__(self, cores):
        super().__init__()
        self.cores, self.fechada = cores, False

    def compose(self) -> ComposeResult:
        cores = self.cores
        t = Text(no_wrap=True)
        t.append("ROKUON\n", style=f"bold {cores['texto']}")
        t.append(tr("versão {v}", v=VERSAO) + "  ·  ", style=cores["texto"])
        t.append("by フェリペ・フェレイラ", style=f"bold {cores['texto']}")  # felipe ferreira
        with Vertical(id="abertura_caixa"):
            if LOGO:
                with Center():
                    yield LogoAbertura(id="abertura_logo", classes="capa")
            yield Static(t, id="abertura_texto")

    def on_mount(self):
        self.set_timer(2.5, self.fecha)
        self.call_after_refresh(self.ajusta)

    def on_resize(self):
        self.ajusta()

    def ajusta(self):
        """O logo é quadrado: em células, depende da proporção da letra (que a janela informa)."""
        if not LOGO or not self.size.height:
            return
        app, W, H = self.app, self.size.width, self.size.height
        razao = app.razao or razao_celula()
        linhas = max(6, min(24, H - 6))
        cols = round(linhas * razao)
        if cols > W - 4:
            cols = max(10, W - 4)
            linhas = max(4, round(cols / razao))
        capa = self.query_one(LogoAbertura)
        capa.styles.width, capa.styles.height = cols, linhas
        capa.alvo = {"capa": str(LOGO)}  # na janela, a sincroniza_capa põe a imagem por cima
        if app.ponte:
            capa.lisa()
            return
        chave = ("abertura", cols, linhas, self.cores["fundo"])
        quadros = app.logo_quadros.get(chave)
        if quadros:
            capa.update(texto_celulas(quadros[0]))  # o primeiro quadro é o disco sem girar
        elif quadros is None and ("pedindo", chave) not in app.logo_quadros:
            app.n_capa += 1
            app.logo_quadros[("pedindo", chave)] = True
            app.logo_quadros[("pedido", app.n_capa)] = chave
            app.motor_cmd(c="logo", id=app.n_capa, svg=str(LOGO), larg=cols, alt=linhas, fundo=chave[3], modo=MODO_CAPA)

    def on_key(self, e):
        e.stop()
        self.fecha()

    def on_click(self):
        self.fecha()

    def fecha(self):
        if not self.fechada and self.is_current:
            self.fechada = True
            self.app.pop_screen()


def manual():
    """O texto do manual no idioma da interface."""
    return idiomas.MANUAL.get(idiomas.atual(), AJUDA)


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


class BuscaColecao(Input):
    """O campo de busca em cima da coleção: filtra enquanto digita; Esc limpa e fecha."""
    BINDINGS = [Binding("escape", "app.fecha_busca", tr("fechar"))]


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
        Binding("enter", "escolhe", tr("abrir"), key_display="enter"),
        Binding("delete", "remove", tr("remover")),
        Binding("slash", "app.procura", tr("buscar"), key_display="/"),
        Binding("f", "app.filtra", tr("filtrar")),
        Binding("o", "app.ordena", tr("ordenar")),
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
        Binding("enter", "select", tr("tocar daqui"), key_display="enter"),
        Binding("s", "so_esta", tr("só esta")),
        Binding("plus", "adiciona", tr("playlist")),
        Binding("c", "capa", tr("capa")),
        Binding("C", "troca_capa", tr("trocar capa"), show=False),
        Binding("escape", "volta", tr("voltar")),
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
        Binding("c", "capa", tr("capa"), show=False),
        Binding("C", "troca_capa", tr("trocar capa"), show=False),
        Binding("delete", "tira", tr("remover")),
        Binding("alt+up", "move(-1)", tr("subir"), show=False),
        Binding("alt+down", "move(1)", tr("descer"), show=False),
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

    def on_resize(self):
        self.call_after_refresh(self.arruma_acoes)

    def arruma_acoes(self):
        """Os botões do álbum em quantas colunas couberem; o que sobra desce para outra linha."""
        acoes = self.query_one(".acoes")
        larg = acoes.size.width
        botoes = [b for b in acoes.query(Button) if b.display]
        if not larg or not botoes:
            return
        tams = [cell_len(str(b.label)) + 4 for b in botoes]  # o texto, o padding e as pontas do botão
        cols = len(botoes)
        while cols > 1 and sum(max(tams[c::cols]) for c in range(cols)) + 2 * (cols - 1) > larg:
            cols -= 1
        if acoes.styles.grid_size_columns != cols:
            acoes.styles.grid_size_columns = cols

    def compose(self) -> ComposeResult:
        with Container(classes="esq"):
            yield Capa(classes="capa")
            with Vertical(classes="info"):
                yield Static(classes="titulo nome")
                yield Static(classes="artista")
                yield Static(classes="nota meta")
                yield Static(classes="nota selo")
                with Horizontal(classes="acoes"):
                    yield Button(tr("tocar"), variant="primary", classes="b_tocar")
                    yield Button(tr("ficha técnica"), classes="b_ficha")
                    yield Button(tr("+ playlist"), classes="b_pl")
                    yield Button(tr("remover"), classes="b_remover")
                    yield Button(tr("buscar por nome ou foto"), classes="b_foto")
                    yield Button(tr("dados à mão"), classes="b_manual")
                    yield Button(tr("↗ MusicBrainz"), classes="b_associar")
                    yield Button(tr("cortar silêncio"), classes="b_cortar")
                    yield Button(tr("fotos dos selos"), classes="b_selos")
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

    @on(Button.Pressed, ".b_foto")
    def _foto(self, e):
        e.stop()
        self.app.pede_fotos(self.album)

    @on(Button.Pressed, ".b_manual")
    def _manual(self, e):
        e.stop()
        self.app.dados_a_mao(self.album)

    @on(Button.Pressed, ".b_associar")
    def _associar(self, e):
        e.stop()
        self.app.associa_mb()

    @on(Button.Pressed, ".b_cortar")
    def _cortar(self, e):
        e.stop()
        self.app.corta_silencio(self.album)

    @on(Button.Pressed, ".b_selos")
    def _selos(self, e):
        e.stop()
        self.app.pede_selos(self.album)

    @on(OptionList.OptionSelected, ".faixas")
    def _daqui(self, e):
        e.stop()
        self.app.toca_album_daqui(self, e.option_index)


class EditaFicha(ModalScreen):
    """Créditos escritos por quem gravou o disco: do disco inteiro ou de uma faixa."""
    BINDINGS = [Binding("escape", "dismiss(None)", tr("voltar")), Binding("delete", "tira", tr("remover"), show=False)]

    def __init__(self, alb):
        super().__init__()
        self.alb = alb

    def compose(self) -> ComposeResult:
        alb = self.alb
        onde = [(tr("disco inteiro"), "geral")] + [(f"{x['n']:02d}  {x['titulo']}", f"{x['n']:02d}") for x in alb["faixas"]]
        with Vertical(id="caixa", classes="neutra editor"):
            yield Static(GRAVADO + "[b]" + tr("ficha de {x}", x=escape(alb['album'])) + "[/b]")
            yield Static(tr("o que você escrever aparece na ficha e no player, na frente do MusicBrainz."), classes="nota")
            yield Select(onde, value="geral", allow_blank=False, id="ed_onde", classes="compacto")
            with Horizontal(classes="ed_linha"):
                yield Input(placeholder=tr("papel (composição, piano, produção...)"), id="ed_papel", classes="compacto")
                yield Input(placeholder=tr("nomes"), id="ed_nomes", classes="compacto")
            with Horizontal(classes="botoes"):
                yield Button(tr("voltar"), id="nao")
                yield Button(tr("adicionar"), variant="primary", id="ed_add")
            yield OptionList(id="ed_lista", classes="lista")

    def on_mount(self):
        self.mostra()
        self.query_one("#ed_papel").focus()

    def mostra(self):
        lista = self.query_one("#ed_lista", OptionList)
        lista.clear_options()
        self.itens = self.app.creditos_usuario_lista(self.alb)
        for onde, papel, nomes in self.itens:
            lista.add_option(f"[dim]{tr('disco') if onde == 'geral' else tr('faixa {n}', n=onde)}[/]  {escape(papel)}  {escape(nomes)}")

    @on(Button.Pressed, "#ed_add")
    @on(Input.Submitted, "#ed_nomes")
    def adiciona(self):
        papel = self.query_one("#ed_papel", Input).value.strip()
        nomes = self.query_one("#ed_nomes", Input).value.strip()
        if not papel or not nomes:
            self.app.notify(tr("escreva o papel e os nomes."), severity="warning")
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
                    yield Button(tr("▶ assistir"), variant="primary", id="b_tocar")
                    yield Button(tr("remover"), id="b_remover_video")


ORIGEM_EDICAO = {"musicbrainz": tr("MusicBrainz"), "wikipedia": tr("Wikipédia"), "discogs": tr("Discogs"),
                 "lida": tr("lido da foto"), "digitada": tr("digitado"), "manual": tr("à mão")}


def sem_dados(alb):
    """CD gravado sem achar o disco: o artista desconhecido ou só "Faixa N" nos títulos."""
    return bool(alb) and alb.get("chave") != "cd" and bool(alb.get("gravado")) and not alb.get("vinil") and (
        alb.get("artista") == "Artista desconhecido"
        or all(re.fullmatch(r"Faixa \d+", f["titulo"]) for f in alb["faixas"]))


def editavel(alb):
    """CD gravado aqui cujos dados não vieram do MusicBrainz (foto, Wikipédia, à mão ou nenhum):
    dá para escrever ou completar os dados à mão."""
    return bool(alb) and alb.get("chave") != "cd" and bool(alb.get("gravado")) and not alb.get("vinil") \
        and not alb.get("mbid")


class DadosDaFoto(ModalScreen):
    """Dados para um CD já gravado: as edições que a busca por foto achou, ou uma em branco para
    escrever à mão. Tudo dá para corrigir (artista, álbum, ano, títulos e compositores) antes de
    aplicar; as tags e os nomes mudam, o áudio fica igual."""
    BINDINGS = [Binding("escape", "dismiss(None)", tr("voltar"))]

    def __init__(self, alb, edicoes):
        super().__init__()
        self.alb, self.edicoes = alb, edicoes
        self.durs = [f["dur"] for f in sorted(alb["faixas"], key=lambda f: (f.get("disco", 1), f["n"]))]

    def compose(self) -> ComposeResult:
        opcoes = [(" ".join(f"{x['artista']} - {x['album']} {x.get('data', '')[:4]}".split())
                   + f" · {ORIGEM_EDICAO.get(x.get('foto'), '')}", k) for k, x in enumerate(self.edicoes)]
        with Vertical(id="caixa", classes="neutra editor"):
            yield Static(GRAVADO + "[b]" + tr("dados para {x}", x=escape(self.alb['album'])) + "[/b]")
            yield Static(tr("as tags e os nomes dos arquivos mudam; o áudio fica igual. a pasta passa a ser "
                            "artista/álbum (ano)."), classes="nota")
            sel = Select(opcoes, value=0, allow_blank=False, id="fd_edicao", classes="compacto")
            sel.display = len(self.edicoes) > 1
            yield sel
            with Horizontal(classes="ed_linha"):
                yield Input(placeholder=tr("artista"), id="fd_artista", classes="compacto")
                yield Input(placeholder=tr("álbum"), id="fd_album", classes="compacto")
                yield Input(placeholder=tr("ano"), id="fd_ano", classes="compacto", max_length=4)
            yield Static(classes="nota", id="fd_origem")
            with VerticalScroll(id="fd_faixas"):
                for k, dur in enumerate(self.durs, 1):
                    with Horizontal(classes="fd_faixa"):
                        yield Static(f"{k:02d}", classes="fd_n")
                        yield Input(placeholder=tr("Faixa {k}", k=k), id=f"fd_t{k}", classes="compacto fd_titulo")
                        yield Input(placeholder=tr("artista"), id=f"fd_a{k}", classes="compacto fd_art")
                        yield Input(placeholder=tr("compositores"), id=f"fd_c{k}", classes="compacto fd_autor")
                        yield Static(tempo(dur), classes="fd_dur")
            with Horizontal(classes="botoes"):
                yield Button(tr("voltar"), id="nao")
                yield Button(tr("aplicar"), variant="primary", id="fd_aplicar")

    def on_mount(self):
        self.mostra(0)
        self.query_one("#fd_artista").focus()

    @on(Select.Changed, "#fd_edicao")
    def _troca(self, e):
        if isinstance(e.value, int):
            self.mostra(e.value)

    def mostra(self, k):
        x = self.edicoes[k]
        self.query_one("#fd_artista", Input).value = x["artista"]
        self.query_one("#fd_album", Input).value = x["album"]
        self.query_one("#fd_ano", Input).value = (x.get("data") or "")[:4]
        dif = x.get("diferenca")
        origem = self.query_one("#fd_origem", Static)
        origem.update(" · ".join(filter(None, [
            x.get("url") or (f"musicbrainz.org/release/{x['id']}" if x.get("id") else ""),
            tr("durações a ±{d} s", d=dif) if dif is not None else "",
            tr("a ficha técnica vem do MusicBrainz") if x.get("id") else "",
            tr("título vazio fica \"Faixa N\"; artista vazio, o do álbum") if x.get("foto") == "manual" else ""])))
        faixas = {int(n): v for n, v in x["faixas"].items()}
        autores = {int(n): v for n, v in (x.get("autores") or {}).items()}
        for n in range(1, len(self.durs) + 1):
            titulo, artista = (list(faixas.get(n) or []) + ["", ""])[:2]
            self.query_one(f"#fd_t{n}", Input).value = "" if re.fullmatch(r"Faixa \d+", titulo) else titulo
            self.query_one(f"#fd_a{n}", Input).value = "" if artista == x["artista"] else artista
            self.query_one(f"#fd_c{n}", Input).value = autores.get(n, "")

    @on(Input.Submitted, "#fd_artista, #fd_album, #fd_ano")
    def _enter(self):
        self.aplica()

    @on(Input.Submitted, ".fd_titulo, .fd_art, .fd_autor")
    def _proximo(self):
        self.focus_next()

    @on(Button.Pressed, "#fd_aplicar")
    def aplica(self):
        x = dict(self.edicoes[self.query_one("#fd_edicao", Select).value])
        artista = self.query_one("#fd_artista", Input).value.strip()
        album = self.query_one("#fd_album", Input).value.strip()
        ano = self.query_one("#fd_ano", Input).value.strip()
        if not artista or not album:
            self.app.notify(tr("escreva o artista e o álbum."), severity="warning")
            return
        if ano and not re.fullmatch(r"\d{4}", ano):
            self.app.notify(tr("o ano tem 4 dígitos."), severity="warning")
            return
        faixas, autores = {}, {}
        for n in range(1, len(self.durs) + 1):
            titulo = " ".join(self.query_one(f"#fd_t{n}", Input).value.split()) or f"Faixa {n}"
            faixas[n] = (titulo, " ".join(self.query_one(f"#fd_a{n}", Input).value.split()))
            autor = " ".join(self.query_one(f"#fd_c{n}", Input).value.split())
            if autor:
                autores[n] = autor
        x.update(artista=artista, album=album, data=ano if (x.get("data") or "")[:4] != ano else x.get("data", ""),
                 faixas=faixas, autores=autores)
        self.dismiss(x)

    @on(Button.Pressed, "#nao")
    def _volta(self):
        self.dismiss(None)


def edicao_manual(alb):
    """A edição para escrever à mão, já com o que o álbum tem (para completar depois)."""
    fx = sorted(alb["faixas"], key=lambda f: (f.get("disco", 1), f["n"]))
    artista = "" if alb["artista"] == "Artista desconhecido" else alb["artista"]
    return {"id": None, "foto": "manual", "disco": 1, "discos": 1, "artista": artista,
            "album": "" if re.fullmatch(r"CD \S+", alb["album"]) else alb["album"], "data": alb.get("ano", ""),
            "selo": alb.get("selo", ""), "catalogo": alb.get("catalogo", ""),
            "faixas": {k: (f["titulo"], "" if f.get("artista") in ("", artista, alb["artista"]) else f["artista"])
                       for k, f in enumerate(fx, 1)},
            "autores": {k: ", ".join(n for p, n in f.get("cred") or [] if p == "Composição")
                        for k, f in enumerate(fx, 1) if any(p == "Composição" for p, _ in f.get("cred") or [])}}


class Confirma(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "dismiss(False)", tr("voltar"))]

    def __init__(self, texto, sim, nao=tr("voltar")):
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
    BINDINGS = [Binding("escape", "dismiss(None)", tr("voltar"))]

    def __init__(self, texto, opcoes):
        super().__init__()
        self.texto, self.opcoes = texto, opcoes  # [(rótulo, valor)]

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa", classes="neutra"):
            yield Static(self.texto)
            with Horizontal(classes="botoes"):
                yield Button(tr("voltar"), id="nao")
                for k, (rotulo, _) in enumerate(self.opcoes):
                    yield Button(rotulo, variant="primary" if k == 0 else "default", id=f"op{k}")

    @on(Button.Pressed)
    def resposta(self, e):
        k = e.button.id[2:] if e.button.id.startswith("op") else None
        self.dismiss(self.opcoes[int(k)][1] if k is not None else None)


def qr_estilizado(texto, cores):
    """O QR em meios-blocos, nas cores do tema: o papel é a mais clara entre fundo e texto, os
    módulos a mais escura, e os três olhos no destaque (quando ele contrasta o bastante para a
    câmera ler). None sem o qrencode."""
    if not shutil.which("qrencode"):
        return None
    r = subprocess.run(["qrencode", "-t", "ASCII", "-m", "0", "-l", "M", texto], capture_output=True, text=True)
    linhas = [ln[::2] for ln in r.stdout.splitlines() if ln.strip()]
    if r.returncode or not linhas:
        return None
    n = len(linhas)
    fundo, txt = Color.parse(cores["fundo"]), Color.parse(cores["texto"])
    papel, tinta = (fundo, txt) if fundo.brightness > txt.brightness else (txt, fundo)
    # a câmera separa claro de escuro: o olho colorido precisa ficar bem do lado escuro
    olho = next((c for c in (Color.parse(cores["destaque"]), Color.parse(cores["borda"]))
                 if c.brightness <= 0.55 * papel.brightness and c.hex != tinta.hex), tinta)
    margem = 2
    tam = n + 2 * margem

    def cor(y, x):
        y, x = y - margem, x - margem
        if not (0 <= y < n and 0 <= x < n) or linhas[y][x] != "#":
            return papel
        no_olho = any(0 <= y - oy < 7 and 0 <= x - ox < 7 for oy, ox in ((0, 0), (0, n - 7), (n - 7, 0)))
        return olho if no_olho else tinta
    saida = Text(no_wrap=True, justify="center")
    for y in range(0, tam, 2):
        for x in range(tam):
            cima, baixo = cor(y, x), cor(y + 1, x) if y + 1 < tam else None
            saida.append("▀", style=f"{cima.hex} on {(baixo or papel).hex}")
        if y + 2 < tam:
            saida.append("\n")
    return saida


class FotoCelular(ModalScreen):
    """A busca de um disco: pelo nome (artista, álbum, código) em cima e, se há o leitor de
    fotos, o QR para mandar as fotos pelo celular e a escolha de arquivos do computador.
    Devolve {"artista", "album", "codigo"} (pelo nome), a lista das fotos, "arquivo" ou None."""
    BINDINGS = [Binding("escape", "dismiss(None)", tr("voltar"))]

    def __init__(self, titulo, dica, cores, foto=True, passos=None):
        super().__init__()
        self.titulo, self.dica, self.cores, self.foto, self.passos = titulo, dica, cores, foto, passos or []
        self.proc, self.fotos = None, []
        self.pasta = disco.CACHE / "fotos-celular" / time.strftime("%Y%m%d-%H%M%S")

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa", classes="neutra celular"):
            yield Static(f"[b]{escape(self.titulo)}[/b]")
            yield Static(tr("pelo nome, como está na capa. o código de barras ou o nº de catálogo acha a edição "
                            "exata, quando o MusicBrainz tem."), classes="nota")
            yield Input(placeholder=tr("álbum"), id="bn_album", classes="compacto")
            yield Input(placeholder=tr("artista (opcional)"), id="bn_artista", classes="compacto")
            yield Input(placeholder=tr("código de barras ou nº de catálogo (opcional)"), id="bn_codigo", classes="compacto")
            with Horizontal(classes="botoes"):
                if not self.foto:
                    yield Button(tr("voltar"), id="nao")
                yield Button(tr("buscar pelo nome"), variant="primary", id="bn_buscar")
            if not self.foto:
                return
            yield Static(tr("ou pela foto: aponte a câmera do celular para o código, as fotos chegam aqui."),
                         classes="nota", id="qr_dica")
            if self.passos:
                yield Static(tr("o celular pede, nesta ordem: {x}; depois, se quiser, a capa.",
                                x=", ".join(self.passos)), classes="nota")
            yield Static(tr("abrindo…"), id="qr_codigo")
            yield Static(id="qr_url", classes="nota")
            yield Static(tr("aguardando fotos…"), id="qr_estado")
            yield Static(id="qr_firewall", classes="nota")
            with Horizontal(classes="botoes"):
                yield Button(tr("voltar"), id="nao")
                yield Button(tr("✓ buscar pelas fotos"), variant="primary", id="qr_buscar", disabled=True)
            with Horizontal(classes="acoes"):
                yield Button(tr("▦ ou escolha arquivos do computador"), id="qr_arquivo")

    def on_mount(self):
        self.query_one("#bn_album", Input).focus()
        if not self.foto:
            return
        velhas = disco.CACHE / "fotos-celular"
        for d in velhas.glob("*") if velhas.is_dir() else []:
            if time.time() - d.stat().st_mtime > 86400:  # fotos de buscas antigas
                shutil.rmtree(d, ignore_errors=True)
        cmd = [*CMD_DISCO, "recebe-fotos", f"--pasta={self.pasta}", f"--dica={self.dica}",
               *([f"--passos={'|'.join(self.passos)}", f"--max={len(self.passos) + 1}"] if self.passos else []),
               "--cores=" + ",".join(self.cores[k] for k in ("fundo", "borda", "texto", "destaque"))]
        self.proc = subprocess.Popen(cmd, env=AMBIENTE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        FILHOS.add(self.proc)
        self.escuta(self.proc)

    def on_unmount(self):
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                proc.stdin.write("para\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass
            threading.Timer(2, lambda: proc.poll() is None and proc.kill()).start()
        if not self.fotos:
            shutil.rmtree(self.pasta, ignore_errors=True)

    @work(thread=True)
    def escuta(self, proc):
        for linha in proc.stdout:
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            self.app.call_from_thread(self.chegou, d)
        proc.wait()
        FILHOS.discard(proc)

    def chegou(self, d):
        ev = d.get("ev")
        if ev == "endereco":
            qr = qr_estilizado(d["url"], self.cores)
            self.query_one("#qr_codigo", Static).update(
                qr if qr else tr("[dim]instale o qrencode para ver o código (sudo apt install qrencode)[/]"))
            self.query_one("#qr_url", Static).update(tr("ou abra {x}", x=escape(d["url"].replace("HTTP://", "http://", 1))))
            if shutil.which("ufw") and subprocess.run(["systemctl", "is-active", "--quiet", "ufw"]).returncode == 0:
                self.query_one("#qr_firewall", Static).update(
                    tr("não abriu? libere no firewall: sudo ufw allow {p}/tcp", p=d['porta']))
        elif ev == "foto":
            self.fotos.append(d["arq"])
            n = len(self.fotos)
            chegou = trn("1 foto chegou", "{n} fotos chegaram", n)
            self.query_one("#qr_estado", Static).update(tr("[b]{x}[/b]. tire mais ou toque em buscar.", x=chegou))
            self.query_one("#qr_buscar", Button).disabled = False
        elif ev == "pronto":
            self.dismiss(list(self.fotos))
        elif ev == "erro":
            self.query_one("#qr_codigo", Static).update(tr("[dim]erro: {x}[/]", x=escape(minuscula(msg(d.get('texto', ''))))))

    @on(Input.Submitted)
    @on(Button.Pressed, "#bn_buscar")
    def pelo_nome(self, e):
        e.stop()
        nome = {k: self.query_one(f"#bn_{k}", Input).value.strip() for k in ("album", "artista", "codigo")}
        if not any(nome.values()):
            self.notify(tr("digite o álbum, o artista ou o código."), severity="warning")
            self.query_one("#bn_album", Input).focus()
            return
        self.dismiss(nome)

    @on(Button.Pressed)
    def botao(self, e):
        if e.button.id == "bn_buscar":  # é do pelo_nome
            return
        self.dismiss({"qr_buscar": list(self.fotos) or None, "qr_arquivo": "arquivo"}.get(e.button.id))


class PedeNome(ModalScreen):
    BINDINGS = [Binding("escape", "dismiss(None)", tr("voltar"))]

    def __init__(self, texto, valor=""):
        super().__init__()
        self.texto, self.valor = texto, valor

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa", classes="neutra"):
            yield Static(self.texto)
            yield Input(self.valor, id="nome_novo")
            with Horizontal(classes="botoes"):
                yield Button(tr("voltar"), id="nao")
                yield Button(tr("ok"), variant="primary", id="sim")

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
    BINDINGS = [Binding("escape", "fecha", tr("fechar"))]

    def compose(self) -> ComposeResult:
        yield Static(id="escolha_titulo", classes="nota")
        yield OptionList(id="escolha_lista", classes="lista")
        yield Input(id="escolha_nome", placeholder=tr("nome da nova playlist"))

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
    BINDINGS = [Binding("escape", "dismiss(None)", tr("fechar"))]

    def __init__(self, texto, editavel=False):
        super().__init__()
        self.texto, self.editavel = texto, editavel

    def compose(self) -> ComposeResult:
        with Vertical(id="ficha"):
            with VerticalScroll(id="ficha_texto"):
                yield Static(self.texto)
            if self.editavel:  # só nos discos gravados aqui: a base própria começa por eles
                yield Static(tr("{g}você gravou este disco: complete a ficha com o que souber.", g=GRAVADO))
                with Horizontal(classes="acoes"):
                    yield Button(tr("editar ficha"), variant="primary", id="b_editar_ficha")
            yield Static(tr("[dim]fontes: você, MusicBrainz e as tags dos arquivos   esc fecha[/]"))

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
        return [f"[dim]{ajusta(escape(minuscula(dado(p))), 19)}[/]{escape(v)}" for p, v in pares]
    t = [tr("[b]ficha técnica[/b]"), f"{escape(dado(f.get('titulo', '')))}  [dim]{escape(dado(f.get('artista', '')))}[/]", ""]
    t += linhas(f.get("dados", []))
    if f.get("geral"):
        t += ["", tr("[b]em todas as faixas[/b]")] + linhas(f["geral"])
    if f.get("faixas"):
        t += ["", tr("[b]faixa a faixa[/b]")]
        for x in f["faixas"]:
            t += [f"{x['n']}  {escape(dado(x['titulo']))}"] + ["    " + l for l in linhas(x["creditos"])]
    return "\n".join(t)


class Discos(App):
    TITLE = "録音 ROKUON"  # rokuon: gravação
    SUB_TITLE = ""
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("p", "pausa", "▶ ▮▮"),
        Binding("left_square_bracket", "anterior", tr("anterior"), show=False),
        Binding("right_square_bracket", "proxima", tr("próxima"), show=False),
        Binding("shift+left", "busca(-10)", tr("volta 10 s"), show=False),
        Binding("shift+right", "busca(10)", tr("avança 10 s"), show=False),
        Binding("left", "navega('left')", show=False),
        Binding("right", "navega('right')", show=False),
        Binding("up", "vertical('up')", show=False, priority=True),
        Binding("down", "vertical('down')", show=False, priority=True),
        Binding("x", "parar", tr("parar"), show=False),
        Binding("a", "aleatorio", tr("aleatório"), show=False),
        Binding("f5", "reler", tr("reler")),
        Binding("f8", "ejetar", tr("ejetar")),
        Binding("f9", "cancelar", tr("cancelar tarefa")),
        Binding("escape", "menu", tr("menu")),
        Binding("t", "tela_tocando", tr("tocando"), show=False),
        Binding("m", "mini", tr("mini player"), show=False),
        Binding("slash", "procura", tr("buscar"), show=False),
        Binding("minus", "volume(-5)", tr("volume"), show=False),
        Binding("equals_sign", "volume(5)", tr("volume"), show=False),
        Binding("o", "ordena", tr("ordenar"), show=False),
        Binding("f", "filtra", tr("filtrar"), show=False),
        Binding("f2", "painel('menu')", tr("menu lateral"), show=False),
        Binding("f3", "painel('lista')", tr("lista de álbuns"), show=False),
        Binding("f4", "painel('capa')", tr("capa"), show=False),
        Binding("ctrl+q", "sair", tr("sair"), priority=True),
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
    #caixa_radio { height: 3; border: heavy $borda-suave; padding: 0 1; }
    #rd_icone { width: auto; color: $text-muted; margin-right: 1; }
    #rd_icone.ar { color: #d9534f; text-style: bold; }
    #rd_rotulo { width: auto; color: $text-muted; margin-right: 1; }
    #rd_texto { width: 1fr; }
    #mini_radio { display: none; height: auto; border: heavy $borda-suave; padding: 0 1; background: $background; }
    Radio #rt { height: 1fr; }
    Radio #rt_esq { width: 32; border: heavy $borda-suave; }
    Radio #rt_menu { height: 1fr; border: none; background: $background; }
    Radio #rt_centro { width: 1fr; border: heavy $borda-suave; padding: 0 2; }
    Radio #rt_dir { width: 38; border: heavy $borda-suave; padding: 0 1; }
    Radio #rt_chat_rolagem { height: 1fr; }
    Radio #rt_albuns { height: 1fr; }
    Radio #rt_paginas { height: 1fr; margin-top: 1; }
    Radio #rt_paginas > Vertical, Radio #rt_amigos { height: 100%; }
    Radio #rt_tocando { height: auto; margin-bottom: 1; }
    Radio #rd_micnivel { width: 1fr; padding: 1 1; }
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
    #v_medidor { height: 3; margin: 1 0; }
    #v_lados { margin-top: 1; }
    #v_faixas { margin-top: 1; }
    #v_linha_edicao { display: none; }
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
    Confirma, Pergunta, PedeNome, Ficha, EditaFicha, FotoCelular, DadosDaFoto, Radio { align: center middle; }
    #caixa.editor { width: 90; max-width: 95%; }
    DadosDaFoto #caixa.editor { width: 110; }
    .editor .ed_linha { height: 1; margin-top: 1; }
    .editor #ed_papel { width: 2fr; margin-right: 2; }
    .editor #ed_nomes { width: 3fr; }
    .editor #ed_onde { margin-top: 1; }
    .editor #ed_lista { height: auto; max-height: 12; margin-top: 1; }
    .editor #fd_edicao { margin-top: 1; }
    .editor #fd_artista { width: 2fr; margin-right: 2; }
    .editor #fd_album { width: 3fr; margin-right: 2; }
    .editor #fd_ano { width: 8; }
    .editor #fd_faixas { height: auto; max-height: 20; margin: 1 0; }
    .fd_faixa { height: 1; }
    .fd_faixa .fd_n { width: 4; color: $text-muted; }
    .fd_faixa .fd_titulo { width: 3fr; margin-right: 1; }
    .fd_faixa .fd_art { width: 2fr; margin-right: 1; }
    .fd_faixa .fd_autor { width: 2fr; margin-right: 1; }
    .fd_faixa .fd_dur { width: 6; color: $text-muted; text-align: right; }
    #caixa { width: 60; max-width: 90%; height: auto; padding: 1 2; background: $surface; border: thick $error; }
    #caixa.neutra { border: heavy $borda; }
    #caixa.celular { width: 62; }
    Radio #caixa { max-height: 100%; }
    #qr_codigo { width: 100%; content-align: center middle; margin: 1 0; }
    #qr_estado { margin-top: 1; }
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
    .busca, .busca_n { display: none; }
    .busca_n { height: auto; }
    Colecao { height: 1fr; background: $background; scrollbar-size-vertical: 1; padding-right: 1; }
    Colecao:focus { background-tint: transparent; }
    .cartao { height: auto; border: heavy $borda-suave; padding: 0 1; margin-bottom: 1; }
    .cartao.ativo { border: heavy $borda; }
    Colecao:focus .cartao.ativo { border: heavy $primary; }
    .cartao Static { height: auto; }
    .c_titulo { text-style: bold; }
    .c_resto { color: $foreground 85%; }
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
    PainelAlbum .acoes { layout: grid; grid-size: 8; grid-columns: auto; grid-rows: 1; grid-gutter: 1 2; height: auto; }
    PainelAlbum .acoes Button { margin-right: 0; }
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
    #crt_linha { margin-top: 1; display: none; }
    #crt_linha > Label { width: 14; }
    #crt_linha > Select { width: 20; }
    #cores_hex_linha.ativa { display: block; }
    #cores_hex_rotulo { width: auto; margin-right: 1; color: $text-muted; }
    #cores_hex { width: 1fr; }

    #tocando { height: 3; border: heavy $borda; padding: 0 1; display: none; }
    #tocando.ativa { display: block; }
    #bt_nome { width: 2fr; min-width: 20; text-style: bold; }
    #bt_comp { width: 1fr; margin-left: 2; color: $text-muted; }
    #np_tempo { width: auto; margin: 0 2; }
    #np_barra { width: 1fr; min-width: 12; }
    #np_barra Bar { width: 1fr; }
    #ficha { width: 90; max-width: 95%; height: auto; max-height: 90%; padding: 1 2; background: $surface; border: heavy $borda; }
    #ficha_texto { height: auto; max-height: 75vh; margin-bottom: 1; }
    Abertura { align: center middle; background: $background; }
    #abertura_caixa { width: 100%; height: auto; }
    #abertura_texto { width: 100%; height: auto; margin-top: 1; text-align: center; }

    #agora { layout: grid; grid-size: 2 2; grid-columns: 1fr 40; grid-rows: 1fr 6; grid-gutter: 0 3; padding: 1 2 0 2; }
    #np_esq { height: 100%; }
    #np_dir { height: 100%; align: center middle; }
    .np_cheio { width: 100%; height: 100%; }
    #np_album { margin-top: 1; }
    #np_deck { column-span: 2; height: 5; margin-top: 1; }
    #np_deck_linha { height: 3; }
    #np_visor { width: 56; height: 3; border: double $borda; padding: 0 1; text-style: bold; }
    #np_prog { width: 1fr; margin: 1 0 0 2; }
    #np_prog Bar { width: 1fr; }
    #np_mini { dock: right; margin-right: 0; }
    #np_teclas { height: 1; margin-top: 1; }
    #np_teclas Button { height: 1; min-width: 0; width: auto; border: none; padding: 0; margin-right: 2;
                        background: $background; color: $foreground; text-style: bold; }
    #np_teclas Button:hover { background: $surface; }
    #np_teclas Button:focus { text-style: bold underline; }
    #np_teclas Button.ativa, #np_teclas Button.ativa:hover { background: $foreground; color: $background; }
    #np_creditos { height: auto; margin-top: 1; }
    #np_fila_t { margin-top: 1; }
    #np_fila { height: 1fr; min-height: 3; text-wrap: nowrap; text-overflow: ellipsis; }
    #np_vinil { width: 16; height: 8; }
    #menu { text-wrap: nowrap; text-overflow: ellipsis; }
    #fonte_lista { height: auto; max-height: 8; margin-bottom: 1; }
    #tam_linha { display: none; }
    #tam_linha > Label { width: 14; }
    #tam_linha > Select { width: 20; }
    /* o mini player: a mesma página do player, só com o essencial, numa janela pequena */
    Screen.mini Footer, Screen.mini Header, Screen.mini #tarefa, Screen.mini #div_menu { display: none; }
    Screen.mini #agora { padding: 0 1; }
    Toast { background: $aviso-fundo; color: $aviso-texto; border-left: outer $aviso-borda; }
    Toast .toast--title { color: $aviso-texto; text-style: bold; }
    #aviso_barra { display: none; height: 1; padding: 0 1; background: $aviso-fundo; color: $aviso-texto; }
    #aviso_barra.-erro { text-style: bold; }
    Screen.mini Toast { width: 46; max-width: 60%; padding: 0 1; margin: 0; }
    Screen.mini #agora { grid-rows: 3 7; grid-gutter: 0 2; }
    Screen.mini #np_esq { height: auto; }
    Screen.mini #np_dir { row-span: 2; }
    Screen.mini #np_deck { column-span: 1; height: 7; margin-top: 0; }
    Screen.mini #np_deck_linha { layout: vertical; height: auto; }
    Screen.mini #np_visor { width: 100%; }
    Screen.mini #np_prog { margin: 0; }
    Screen.mini #np_album { margin-top: 0; }
    Screen.mini #np_album, Screen.mini #np_artista { height: 1; text-wrap: nowrap; text-overflow: ellipsis; }
    #np_mini_linha { display: none; height: 1; }
    Screen.mini #np_mini_linha { display: block; }
    #np_a_seguir { width: 1fr; color: $text-muted; text-wrap: nowrap; text-overflow: ellipsis; }
    #np_mini_tarefa { width: auto; margin-left: 2; color: $success; }
    #idioma_lista { height: auto; max-height: 8; }
    #leitor_lista { height: auto; max-height: 8; }
    """

    def __init__(self):
        super().__init__()
        # o [dim] em cor de verdade, mais forte que o do terminal: a fonte é fina e há a tela de tubo
        self._dim = DimFilter()
        self._filters.append(self._dim)
        self.cfg = le_config()
        self.aplica_cores(salva=False)
        self.info = {"tipo": "?"}
        self.edicoes, self.duracoes, self.discid, self.toc = [], {}, None, None
        self.leitor, self.lendo_foto = None, False  # modelo de visão do Ollama (busca por foto)
        # vinil: a sessão de gravação (lados já gravados), o medidor e o gravador
        self.vin = {"sessao": None, "gravados": {}, "edicoes": [], "entradas": []}
        self.captura, self.gravando, self.vin_nivel, self.vin_maximo = None, None, None, None
        self.proc_grav = None  # o processo que está gravando (o do medidor é outro)
        self.vin_teste = None  # o pico mais alto medido sem gravar: o teste do ganho antes de gravar
        self.vin_picos = []  # os picos do teste (um a cada 0,1 s), para não contar um estalo sozinho
        self.vin_clipe = [0.0, 0.0]  # até quando o aviso de clipe fica aceso, em cada canal
        self.proc = None
        self.args_tarefa = []
        self.origens = {}
        self.ultimo_estado = None
        self.leitura = 0  # descarta respostas de um disco que já saiu
        # biblioteca e tocador
        self.biblioteca, self.indice, self.album_cd = [], {}, None
        self.vis_albuns, self.vis_videos = [], []  # o que está nas listas, depois da busca e da ordem
        self.ordem = self.cfg.get("ordem") if self.cfg.get("ordem") in dict(ORDENS) else "artista"
        o = self.cfg.get("ordem_videos")
        self.ordem_videos = o if o in dict(ORDENS_VIDEOS) else "titulo"
        self.filtros, self._campos_busca = {"albuns": 0, "videos": 0}, {}
        self._busca_timer = None
        self.biblioteca_lida = False
        self.motor, self.fila, self.n_toca = None, None, 0
        self.seg, self.dur, self.tocando = 0.0, 0.0, False
        self.capas, self.capa_pedida, self.n_capa = {}, {}, 0
        self.fichas, self.fichas_pedidas, self.trava_mb = {}, set(), threading.Lock()
        self.pl_nome, self.pl_faixas = None, []
        self.lado_w = 30
        self.lay = {**LAYOUT, **self.cfg.get("layout", {})}
        self.videoteca = []
        self.visuais = {"cd": "capa", "vinil": "disco"}  # cada tipo de disco lembra o seu visual
        self.visuais.update({k: v for k, v in (self.cfg.get("visuais") or {}).items()
                             if k in self.visuais and v in dict(VISUAIS)})
        self.np_alb, self._nivel = None, False
        self.np_aberto, self.np_tam, self.np_antes, self.np_faixa = False, None, None, None
        self.np_marca, self.np_opcoes, self.np_scan = None, [], None  # música do lado de vinil; o que cada linha da fila faz
        self.virada, self.quadros_vir, self._vir_enviada = None, {}, None  # o disco virando entre um lado e outro
        self._esp = (None, None)  # (motor, ligado): o que foi pedido ao motor
        self.logo_quadros, self._logo_enviado, self._painel_enviado = {}, None, None
        # o player de um vinil: lista à esquerda, o disco com a arte no selo girando à direita
        self.np_vinil_modo, self.np_selo, self.vinil_png, self.vinil_tam = False, None, {}, None
        self.vinil_k, self._vinil_mostrado = 0, None
        self.radio = {}  # proc, fonte, url, nomes, erro
        self.radio_fonte, self.radio_alb, self.radio_novas = None, None, 0
        self.radio_mics = []  # os microfones do sistema, achados ao abrir a rádio  # a escolha da rádio; o álbum dito; mensagens não vistas
        self._menu_com_fila, self._larg_fila = False, 0
        self.fase_scan, self.np_titulo_txt = 0, ""
        self.lista_auto = False  # lista de álbuns recolhida sozinha (fora dela, dentro de um álbum)
        self.dvd, self.tam_dvd = None, None
        self.ponte, self.razao, self.pedidos, self._capa_enviada = None, None, {}, None
        self.reiniciar = False  # trocou o idioma: ao sair, abre de novo
        self.mini = False  # o mini player
        v = self.cfg.get("volume", 100)
        self.volume = v if isinstance(v, int) and 0 <= v <= 100 else 100
        self._retomar, self.reiniciado = True, False  # a fila da última vez ainda não voltou
        self.mpris = None  # os controles de mídia do sistema (GNOME)

    def check_action(self, action, parameters):
        """F9 só aparece (e só vale) com uma tarefa rodando: o rodapé já é apertado."""
        return bool(self.proc) if action == "cancelar" else True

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
        yield Static(id="aviso_barra")
        with Horizontal(id="meio"):
            with Vertical(id="lateral"):
                yield Menu(id="menu")
                yield CaixaDrive(id="caixa_drive")
                yield CaixaRadio(id="caixa_radio")
            yield Divisor("menu", id="div_menu")
            with ContentSwitcher(initial="albuns", id="paginas"):
                with Vertical(id="disco", classes="pagina"):
                    with ContentSwitcher(initial="disco_nada", id="disco_sw"):
                        with Vertical(id="disco_nada"):
                            yield Static("…", id="disco_msg")
                            with Horizontal(classes="acoes", id="dados_acoes"):
                                yield Button(tr("↓ gravar"), variant="primary", id="b_dados_gravar")
                        yield PainelAlbum(id="painel_cd")
                        with Horizontal(id="disco_dvd"):
                            yield Capa(id="dvd_capa", classes="capa")
                            with Vertical(id="dvd_info"):
                                yield Static(id="dvd_titulo", classes="titulo")
                                yield Static(id="dvd_meta", classes="nota")
                                with Horizontal(classes="acoes"):
                                    yield Button("▶", variant="primary", id="b_dvd_ver")
                                    yield Button(tr("↓ gravar"), id="b_dvd_gravar")
                                with Horizontal(classes="acoes", id="dvd_formatos"):
                                    yield Button("ISO", id="b_dvd_iso")
                                    yield Button("MKV", id="b_dvd_mkv")
                                    yield Button(tr("ISO + MKV"), id="b_dvd_ambos")
                with Horizontal(id="assistir", classes="pagina corpo"):
                    with Vertical(classes="lado", id="lado_videos"):
                        yield BuscaColecao(placeholder=tr("buscar: título, ano"), id="busca_videos", classes="compacto busca")
                        yield Static(id="busca_videos_n", classes="nota busca_n")
                        yield Colecao(id="lista_videos")
                    yield Divisor("lista", linha=True, id="div_videos")
                    yield PainelVideo(id="painel_video")
                    with Vertical(id="vt_vazia", classes="vazio"):
                        yield Static(tr("videoteca vazia"), classes="titulo")
                        yield Static(tr("insira um disco para gravar ↓"), classes="nota")
                        with Horizontal(classes="acoes"):
                            yield Button(tr("↑ importar"), id="b_importar_iso2")
                with Horizontal(id="albuns", classes="pagina corpo"):
                    with Vertical(classes="lado"):
                        yield BuscaColecao(placeholder=tr("buscar: álbum, artista, faixa"), id="busca_albuns", classes="compacto busca")
                        yield Static(id="busca_albuns_n", classes="nota busca_n")
                        yield Colecao(id="lista_albuns")
                    yield Divisor("lista", linha=True, id="div_lista")
                    yield PainelAlbum(id="painel_bib")
                    with Vertical(id="cat_vazio", classes="vazio"):
                        yield Static(tr("catálogo vazio"), classes="titulo")
                        with Horizontal(classes="acoes"):
                            yield Button(tr("↑ importar"), id="b_importar")
                with Vertical(id="playlists", classes="pagina"):
                    with Vertical(classes="detalhe sem_lado"):
                        yield Static(id="pl_titulo", classes="titulo")
                        yield Static(id="pl_meta", classes="nota")
                        with Horizontal(classes="acoes"):
                            yield Button(tr("+ criar"), id="b_pl_criar")
                            yield Button(tr("tocar"), variant="primary", id="b_pl_tocar")
                            yield Button(tr("random"), id="b_pl_aleatorio")
                            yield Button(tr("renomear"), id="b_pl_renomear")
                            yield Button(tr("remover"), id="b_pl_apagar")
                        yield FaixasPlaylist(id="pl_faixas", classes="lista")
                with Rolagem(id="cd", classes="pagina"):
                    with Horizontal(classes="acoes"):  # antes de gravar: que disco é este
                        yield Button(tr("buscar por nome ou foto"), variant="primary", id="b_cd_foto")
                    with Horizontal(classes="linha"):
                        yield Label(tr("edição"))
                        yield Select([], classes="compacto", prompt=tr("coloque um CD de áudio"), id="c_edicao")
                    with Horizontal(classes="linha"):
                        yield Label(tr("artista"))
                        yield Input(classes="compacto", id="c_artista")
                    with Horizontal(classes="linha"):
                        yield Label(tr("álbum"))
                        yield Input(classes="compacto", id="c_album")
                    yield Checkbox(tr("ejetar no fim"), id="c_ejetar", classes="compacto")
                    with Horizontal(classes="botoes"):
                        yield Button(tr("↓ gravar"), variant="primary", id="b_cd", disabled=True)
                        yield Button(tr("todas / nenhuma"), id="b_todas")
                    yield SelectionList(id="c_faixas")
                with Rolagem(id="vinil", classes="pagina"):
                    # antes de tudo: quantos discos e que disco é este (a busca pede um selo por lado)
                    with Horizontal(classes="linha"):
                        yield Label(tr("lados"))
                        yield Select([(tr("{n}  (1 disco)", n=n) if n == 2 else tr("{n}  ({d} discos)", n=n, d=n // 2), n) for n in (2, 4, 6, 8)],
                                     value=2, allow_blank=False, classes="compacto", id="v_nlados")
                    with Horizontal(classes="acoes"):
                        yield Button(tr("buscar por nome ou foto"), variant="primary", id="v_foto")
                    with Horizontal(classes="linha"):
                        yield Label(tr("entrada"))
                        yield Select([], classes="compacto", prompt=tr("nenhuma entrada de áudio"), id="v_entrada")
                    with Horizontal(classes="linha"):
                        yield Label(tr("qualidade"))
                        yield Select([], classes="compacto", prompt="—", id="v_qualidade")
                    with Horizontal(classes="opcao"):
                        yield Checkbox(tr("filtro subsônico"), value=True, id="v_subsonico", classes="compacto")
                        yield Static(tr("corta o ronco abaixo de 20 Hz (empeno do disco, motor)"),
                                     classes="nota dica_lado ativa")
                    yield Static(id="v_medidor")
                    with Horizontal(classes="acoes"):
                        yield Button(tr("↺ testar o nível de novo"), id="v_zera")
                    with Horizontal(classes="linha", id="v_linha_edicao"):
                        yield Label(tr("edição"))
                        yield Select([], classes="compacto", prompt="—", id="v_edicao")
                    with Horizontal(classes="linha"):
                        yield Label(tr("artista"))
                        yield Input(classes="compacto", id="v_artista")
                    with Horizontal(classes="linha"):
                        yield Label(tr("álbum"))
                        yield Input(classes="compacto", id="v_album")
                    with Horizontal(classes="linha"):
                        yield Label(tr("ano"))
                        yield Input(classes="compacto", id="v_ano", max_length=4)
                    with Horizontal(classes="linha"):
                        yield Label(tr("gravar"))
                        yield Select([], classes="compacto", prompt="—", id="v_lado")
                    yield Static(id="v_lados")
                    with Horizontal(classes="botoes"):
                        yield Button(tr("● gravar"), variant="primary", id="v_gravar")
                        yield Button(tr("■ parar"), id="v_parar", disabled=True)
                        yield Button(tr("✓ concluir"), id="v_concluir", disabled=True)
                        yield Button(tr("descartar tudo"), id="v_descartar", disabled=True)
                    yield Static(id="v_faixas", classes="nota")
                with Rolagem(id="iso", classes="pagina"):
                    yield Static(id="i_disco", classes="titulo")
                    with Horizontal(classes="opcao"):
                        yield Checkbox(tr("ignorar falhas"), id="i_resgate", classes="compacto")
                        yield Static(tr("pula os trechos riscados, volta neles no fim e retoma se parar; mais lento"),
                                     id="i_resgate_dica", classes="nota dica_lado")
                    yield Checkbox(tr("ejetar no fim"), id="i_ejetar", classes="compacto")
                    yield Static(id="i_espaco", classes="nota")
                    with Horizontal(classes="botoes"):
                        yield Button(tr("↓ gravar"), variant="primary", id="b_iso", disabled=True)
                with Rolagem(id="mkv", classes="pagina"):
                    with Horizontal(classes="linha"):
                        yield Label(tr("origem"))
                        yield Select([], classes="compacto", prompt=tr("nenhum DVD ou ISO"), id="k_origem")
                    with RadioSet(id="k_modo", classes="compacto"):
                        yield RadioButton(tr("sem perda (MakeMKV)"), value=True, id="k_semperda")
                        yield RadioButton(tr("menor, H.265 (HandBrake)"), id="k_menor")
                    with Horizontal(classes="botoes"):
                        yield Button(tr("converter"), variant="primary", id="b_mkv", disabled=True)
                        yield Button(tr("ler títulos"), id="b_titulos")
                    yield Static(tr("escolha a origem e leia os títulos."), id="k_aviso", classes="nota")
                    yield SelectionList(id="k_titulos")
                with Rolagem(id="deps", classes="pagina"):
                    yield Static(id="d_lista")
                    with Horizontal(classes="botoes"):
                        yield Button(tr("verificar de novo"), id="b_deps")
                with Vertical(id="cores", classes="pagina"):
                    with Horizontal(id="cores_corpo"):
                        with Vertical(classes="paleta larga"):
                            yield Label(tr("temas"), classes="titulo")
                            yield ListaTemas(id="cores_paleta", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label(tr("bordas"), classes="titulo")
                            yield OptionList(id="cores_borda", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label(tr("fundo"), classes="titulo")
                            yield OptionList(id="cores_fundo", classes="lista")
                        with Vertical(classes="paleta"):
                            yield Label(tr("texto"), classes="titulo")
                            yield OptionList(id="cores_texto", classes="lista")
                    with Horizontal(id="cores_hex_linha"):
                        yield Label(id="cores_hex_rotulo")
                        yield Input(id="cores_hex", classes="compacto")
                    with Horizontal(classes="linha", id="crt_linha"):  # só na janela
                        yield Label(tr("tela de tubo"))
                        yield Select([(tr("desligada"), "nada"), (tr("suave"), "suave"), (tr("média"), "media"),
                                      (tr("forte"), "forte")], allow_blank=False, value="media",
                                     classes="compacto", id="crt_nivel")
                with Vertical(id="fonte", classes="pagina"):
                    yield OptionList(id="fonte_lista", classes="lista")
                    with Horizontal(classes="linha", id="tam_linha"):  # só na janela
                        yield Label(tr("tamanho"))
                        yield Select([(f"{round(t * 100)}%", t) for t in TAMANHOS], allow_blank=False,
                                     value=tamanho_fonte(self.cfg), classes="compacto", id="tam_fonte")
                    yield Static(id="fonte_nota", classes="nota")
                with Vertical(id="idioma", classes="pagina"):
                    yield Static(tr("enter troca o idioma. a interface reinicia e abre de novo aqui."), classes="explica")
                    yield OptionList(id="idioma_lista", classes="lista")
                with Vertical(id="leitor", classes="pagina"):
                    yield Static(tr("o modelo do Ollama que lê as fotos de capas e selos. os maiores leem melhor, "
                                    "mas demoram mais e ocupam mais memória. enter escolhe."), classes="explica")
                    yield OptionList(id="leitor_lista", classes="lista")
                    yield Static(id="leitor_nota", classes="nota")
                with Vertical(id="avisos", classes="pagina"):
                    yield Static(tr("quais avisos aparecem. os erros aparecem sempre."), classes="explica")
                    with Horizontal(classes="linha"):
                        yield Label(tr("mostrar"))
                        yield Select([(tr("todos"), "todos"), (tr("só os marcados"), "escolhidos"),
                                      (tr("nenhum"), "nenhum")], allow_blank=False, value="todos",
                                     classes="compacto", id="av_modo")
                    for k, nome in AVISOS:
                        yield Checkbox(nome, value=True, id=f"av_{k}", classes="compacto")
                    with Horizontal(classes="linha"):
                        yield Label(tr("aparecem em"))
                        yield Select([(tr("caixa"), "caixa"), (tr("barra no alto"), "barra")], allow_blank=False,
                                     value="caixa", classes="compacto", id="av_estilo")
                    with Horizontal(classes="linha"):
                        yield Label(tr("cor"))
                        yield Select([(n, k) for k, n in CORES_AVISO], allow_blank=False, value="paleta",
                                     classes="compacto", id="av_cor")
                    with Horizontal(classes="botoes"):
                        yield Button(tr("testar"), id="av_teste")
                with Rolagem(id="ajuda", classes="pagina"):
                    yield Static(escape(manual().lstrip("\n")).replace("{VERSAO}", VERSAO).replace(
                        "{README}", "[@click=app.abre_readme]github.com/fdemacedof/rokuon[/]"), id="manual")
                yield PaginaTocando(id="agora", classes="pagina")
        yield MiniRadio(id="mini_radio")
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
                yield Label(tr("total"))
                yield ProgressBar(total=100, show_eta=False, id="p_total")
                yield Label("", id="t_total", classes="t_barra")
            with Horizontal(classes="barra", id="linha_item"):
                yield Label(tr("etapa"))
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
        self.liga_mpris()
        self.set_interval(0.12, self.gira_vinil)
        self.set_interval(0.08, self.anda_scan_timer)
        self.set_interval(0.08, self.anda_virada)
        self.set_interval(0.5, self.confere_medidor)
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
        self.monta_idiomas()
        self.monta_leitores()
        self.monta_avisos()
        self.ajusta_layout()
        for p in self.paineis():
            self.mostra_album(p, None)
        self.mostra_playlists()
        self.proximo_lado()
        self.mostra_crt()
        self.checa_leitor()
        self.atualiza_origens()
        self.le_deps()
        self.le_biblioteca()
        self.vigia()
        self.set_interval(3, self.vigia)
        self.set_interval(30, self.guarda_retomar)
        if os.environ.pop("ROKUON_REINICIO", None):  # trocou o idioma: volta para a mesma página
            self.reiniciado = True
            self.vai_para("idioma")
            self.w("#idioma_lista").focus()
        elif not self.is_headless:  # nos testes automáticos (sem tela) não há abertura
            self.push_screen(Abertura(self.cfg["cores"]))

    def on_unmount(self):
        self.guarda_retomar()
        if self.motor and self.motor.poll() is None:
            self.motor.terminate()
        cap = self.captura
        if cap and cap.poll() is None:  # gravando: o FLAC precisa ser fechado direito
            self.para_captura(cap)
            try:
                cap.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cap.kill()
        rad = self.radio.get("proc")
        if rad and rad is not True and rad.poll() is None:  # a Funnel precisa fechar: nada fica aberto para fora
            self.para_captura(rad)
            try:
                rad.wait(timeout=10)
            except subprocess.TimeoutExpired:
                rad.terminate()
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
        try:
            f = self.focused
        except Exception:  # fechando com uma janela aberta (Textual 2): já não há tela
            return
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
            self.push_screen(Pergunta(tr("importar de onde?"), [(tr("pasta"), "pasta"), ("ISO", "iso")]), escolheu)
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
            self.notify(tr("coloque um CD de áudio para usar esta ferramenta.") if pagina == "cd" else
                        tr("coloque um DVD ou disco de dados para usar esta ferramenta."), severity="warning")
            return
        alvo = {
            "assistir": "#lista_videos" if self.videoteca else "#b_importar_iso2",
            "albuns": "#b_importar" if self.biblioteca_lida and not self.biblioteca else
                      "#painel_bib .faixas" if self.lay["lista_oculta"] else "#lista_albuns",
            "playlists": "#pl_faixas" if self.pl_faixas else None if self.pl_nome else "#b_pl_criar",
            "cores": "#cores_paleta",
            "fonte": "#fonte_lista",
            "idioma": "#idioma_lista",
            "leitor": "#leitor_lista",
            "avisos": "#av_modo",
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
        if self.mini:
            self.muda_mini(False)
            return
        if self.np_aberto:
            self.fecha_tela_tocando()
            return
        if self.lay["menu_oculto"]:
            self.alterna_painel("menu")
        self.w("#menu").focus()

    # ---------- cores ----------

    def mostra_crt(self):
        """A escolha da tela de tubo: só na janela (no terminal não há CRT)."""
        linha = self.w("#crt_linha")
        linha.display = bool(self.ponte)
        v = self.cfg.get("crt", "media")
        v = "media" if v is True else v if v in ("suave", "media", "forte") else "nada"
        sel = self.w("#crt_nivel", Select)
        if sel.value != v:
            self.crt_carregando = True
            sel.value = v

    @on(Select.Changed, "#crt_nivel")
    def troca_crt(self, e):
        if getattr(self, "crt_carregando", False):
            self.crt_carregando = False
            return
        if not isinstance(e.value, str):
            return
        self.cfg["crt"] = e.value if e.value != "nada" else False
        grava_config(self.cfg)
        if self.ponte:
            self.ponte.manda(crt=e.value if e.value != "nada" else None)

    def aplica_cores(self, salva=True):
        cores = self.cfg["cores"]
        self._dim.dim_factor = forca_dim(cores)
        t = tema(cores, config_avisos(self.cfg)["cor"])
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
                lista.add_option(tr("[b]+[/b] salvar tema atual"))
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
            self.pede_hex("tema", tr("fundo borda texto destaque:"), " ".join(self.cfg["cores"][k] for k in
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
            self.notify(tr("tema {x} salvo.", x=escape(nome)))
        self.push_screen(PedeNome(tr("nome:")), nomeado)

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
        self.push_screen(Confirma(tr("remover tema {x}?", x=escape(nome)), tr("remover")), resp)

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
            self.notify(tr("erro: cor inválida ({x}); use #rrggbb.", x=escape(e.value)), severity="error")
            return
        alvo = self._hex_alvo
        if alvo == "tema":
            if len(cores) != 4:
                self.notify(tr("erro: um tema tem quatro cores (fundo, borda, texto, destaque)."), severity="error")
                return
            self.usa_cores(*cores)
            self.w("#cores_paleta", OptionList).highlighted = None
        else:
            if len(cores) != 1:
                self.notify(tr("erro: uma cor só, como #e0a526."), severity="error")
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
            self.pede_hex(chave, tr(f"{chave}:"), self.cfg["cores"][chave])

    def action_abre_readme(self):
        erro = disco.plat.abre(README)
        if erro:
            self.notify(erro_(erro), severity="error")

    # ---------- fonte ----------

    def monta_fontes(self):
        lista = self.w("#fonte_lista", OptionList)
        lista.clear_options()
        instaladas = familias_instaladas()
        lista.add_options([nome if instaladas is None or familia in instaladas
                           else tr("{nome}  [dim](não instalada: {como})[/]", nome=nome, como=disco.plat.como_instalar(pacote))
                           for _, nome, familia, pacote in FONTES])
        ids = [f[0] for f in FONTES]
        atual = self.cfg.get("fonte", "glasstty")
        lista.highlighted = ids.index(atual) if atual in ids else 0
        self.w("#fonte_nota").update("" if self.ponte else
                                     tr("rodando no terminal, vale a fonte do terminal: esta escolha muda a janela "
                                        "do ROKUON (atalho ROKUON ou comando rokuon)."))
        self.w("#fonte_nota").display = not self.ponte
        self.w("#tam_linha").display = bool(self.ponte)
        self.mostra_tamanho()

    def mostra_tamanho(self):
        t = tamanho_fonte(self.cfg)
        sel = self.w("#tam_fonte", Select)
        if sel.value != t:
            self.tam_carregando = True
            sel.value = t

    @on(Select.Changed, "#tam_fonte")
    def troca_tamanho(self, e):
        if getattr(self, "tam_carregando", False):
            self.tam_carregando = False
            return
        if not isinstance(e.value, float) or e.value == tamanho_fonte(self.cfg):
            return
        self.cfg["tamanho"] = e.value
        grava_config(self.cfg)
        if self.ponte:
            self.ponte.manda(tamanho=e.value)

    @on(OptionList.OptionHighlighted, "#fonte_lista")
    def escolhe_fonte(self, e):
        escolha = FONTES[e.option_index][0]
        if escolha == self.cfg.get("fonte", "glasstty"):
            return
        self.cfg["fonte"] = escolha
        grava_config(self.cfg)
        if self.ponte:
            self.ponte.manda(fonte=escolha)

    # ---------- busca por foto: o modelo ----------

    MODELOS = [(disco.MODELOS_VISAO[0], tr("rápido (4B, cabe na placa de vídeo)")),
               (disco.MODELOS_VISAO[1], tr("melhor (8B)")),
               (disco.MODELOS_VISAO[2], tr("o mais forte (30B, na memória RAM; leva minutos)"))]

    def monta_leitores(self):
        lista = self.w("#leitor_lista", OptionList)
        lista.clear_options()
        lista.add_options([f"[b]● {nome}[/b]" if m == disco.MODELO_VISAO else f"  {nome}" for m, nome in self.MODELOS])
        lista.highlighted = next((k for k, (m, _) in enumerate(self.MODELOS) if m == disco.MODELO_VISAO), 0)
        usado = self.leitor
        if usado and usado != disco.MODELO_VISAO:
            nota = tr("o escolhido não está instalado (ollama pull {m}); por enquanto a busca usa o {u}.",
                      m=disco.MODELO_VISAO, u=usado)
        elif not usado:
            nota = tr("a busca por foto precisa do Ollama rodando, com o modelo {m}.", m=disco.MODELO_VISAO)
        else:
            nota = ""
        self.w("#leitor_nota", Static).update(escape(nota))

    @on(OptionList.OptionSelected, "#leitor_lista")
    def escolhe_leitor(self, e):
        novo = self.MODELOS[e.option_index][0]
        self.cfg["modelo_visao"] = novo
        grava_config(self.cfg)
        disco.MODELO_VISAO = novo  # o disco lê a mesma configuração a cada busca
        self.monta_leitores()
        self.checa_leitor()

    # ---------- avisos ----------

    def notify(self, message, *args, categoria=None, **kw):
        """Os avisos passam por aqui: os erros aparecem sempre; os outros, conforme a escolha da
        página "avisos" (todos, nenhum ou só os marcados), em caixa ou na barra do alto."""
        sev = kw.get("severity", "information")
        a = config_avisos(self.cfg)
        if sev != "error":
            cat = categoria or ("avisos" if sev == "warning" else "acoes")
            if a["modo"] == "nenhum" or (a["modo"] == "escolhidos" and not a["tipos"].get(cat, True)):
                return
        if a["estilo"] == "barra":
            barra = self.w("#aviso_barra")
            barra.set_class(sev == "error", "-erro")
            barra.update(("✖ " if sev == "error" else "") + str(message))
            barra.display = True
            if getattr(self, "_t_barra", None):
                self._t_barra.stop()
            self._t_barra = self.set_timer(kw.get("timeout") or (8 if sev == "error" else 4), self.esconde_barra)
            return
        return super().notify(message, *args, **kw)

    def esconde_barra(self):
        self.w("#aviso_barra").display = False

    def monta_avisos(self):
        a = config_avisos(self.cfg)
        self.avisos_carregando = True
        self.w("#av_modo", Select).value = a["modo"]
        self.w("#av_estilo", Select).value = a["estilo"]
        self.w("#av_cor", Select).value = a["cor"]
        for k, _ in AVISOS:
            self.w(f"#av_{k}", Checkbox).value = a["tipos"][k]
            self.w(f"#av_{k}", Checkbox).disabled = a["modo"] != "escolhidos"
        self.call_after_refresh(setattr, self, "avisos_carregando", False)

    def salva_avisos(self):
        if getattr(self, "avisos_carregando", False):
            return
        antes = config_avisos(self.cfg)["cor"]
        a = {"modo": self.w("#av_modo", Select).value, "estilo": self.w("#av_estilo", Select).value,
             "cor": self.w("#av_cor", Select).value,
             "tipos": {k: self.w(f"#av_{k}", Checkbox).value for k, _ in AVISOS}}
        self.cfg["avisos"] = a
        grava_config(self.cfg)
        for k, _ in AVISOS:
            self.w(f"#av_{k}", Checkbox).disabled = a["modo"] != "escolhidos"
        if a["cor"] != antes:
            self.aplica_cores(salva=False)

    @on(Select.Changed, "#av_modo, #av_estilo, #av_cor")
    @on(Checkbox.Changed, "#avisos Checkbox")
    def muda_avisos(self, e):
        self.salva_avisos()

    @on(Button.Pressed, "#av_teste")
    def testa_aviso(self):
        a = config_avisos(self.cfg)
        modo, self.cfg["avisos"] = a["modo"], {**a, "modo": "todos"}  # o teste aparece mesmo com "nenhum"
        self.notify(tr("assim aparece um aviso."))
        self.cfg["avisos"] = {**a, "modo": modo}

    # ---------- idioma ----------

    def monta_idiomas(self):
        lista = self.w("#idioma_lista", OptionList)
        lista.clear_options()
        lista.add_options([f"[b]● {nome}[/b]" if i == idiomas.atual() else f"  {nome}" for i, nome in idiomas.IDIOMAS])
        lista.highlighted = [i for i, _ in idiomas.IDIOMAS].index(idiomas.atual())

    @on(OptionList.OptionSelected, "#idioma_lista")
    def escolhe_idioma(self, e):
        """Os textos (até as teclas) são lidos ao abrir: trocar o idioma reinicia a interface.
        Não enquanto grava: a tarefa ou o lado do vinil seriam perdidos."""
        novo = idiomas.IDIOMAS[e.option_index][0]
        if novo == idiomas.atual() or self.ocupado():
            return
        if self.gravando:
            self.notify(tr("pare a gravação antes de trocar o idioma."), severity="warning")
            return

        self.cfg["idioma"] = novo
        grava_config(self.cfg)
        self.reiniciar = True
        self.exit()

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
        rotulo = info.get("rotulo") or tr("sem rótulo")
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
                "cd": tr("♪ CD de áudio, {n} faixas. Identificando no MusicBrainz...", n=info.get('faixas')),
                "dados": tr("disco: {x}", x=escape(rotulo)),
                "aberto": tr("bandeja aberta."),
                "lendo": tr("lendo"),
                "sem drive": tr("drive não detectado."),
                "?": "…",
            }.get(tipo, tr("drive vazio. coloque um CD ou DVD para tocar.")))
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
            self.edicoes, self.duracoes, self.discid, self.toc = [], {}, None, None
            self.w("#c_edicao").set_options([])
            self.w("#c_faixas").clear_options()
            self.w("#c_artista").value = self.w("#c_album").value = ""
            self.w("#b_cd").disabled = True
            if self.tocando_cd():
                self.para_musica()
                self.notify(tr("o CD saiu do drive."))
            if self.album_cd:
                self.album_cd = None
                self.mostra_album(self.w("#painel_cd", PainelAlbum), None)
        copiavel = tipo in ("dvd", "dados")
        self.w("#b_iso").disabled = not copiavel
        self.w("#i_disco").update(f"{'DVD' if tipo == 'dvd' else tr('disco')}  {escape(rotulo)}" if copiavel else "")
        if copiavel:
            livre = shutil.disk_usage(self.videos).free
            self.w("#i_espaco").update(tr("precisa de {a}, há {b} livres", a=gb(info['bytes']), b=gb(livre)))
        else:
            self.w("#i_espaco").update("")
        self.atualiza_origens()

    def entra_no_disco(self):
        """Disco novo no drive: vai para Reproduzir, a não ser que a pessoa esteja digitando."""
        if len(self.screen_stack) > 1 or isinstance(self.focused, Input) or self.mini:
            return
        self.vai_para("disco")
        if self.focused is None or self.focused.id != "menu":
            self.w("#menu").focus()

    def mostra_cd(self, vez, ev, erro):
        if vez != self.leitura:
            return
        if not ev:
            self.w("#disco_msg").update(erro_(erro))
            return
        self.edicoes = ev["edicoes"]
        self.discid, self.toc = ev.get("discid"), ev.get("toc")
        self.duracoes = {int(n): s for n, s in ev["duracoes"].items()}
        self.lista_edicoes()
        self.w("#b_cd").disabled = bool(self.proc)
        self.checa_leitor()

    def lista_edicoes(self):
        sel = self.w("#c_edicao")
        sel.set_options([(" ".join(f"{x['artista']} - {x['album']} {x['data']} {x.get('pais', '')}".split())
                          + (f" · {ORIGEM_EDICAO[x['foto']]}" if x.get("foto") in ("lida", "digitada", "wikipedia") else ""), k)
                         for k, x in enumerate(self.edicoes)])
        sel.value = 0
        self.mostra_edicao(0)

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
        if self.radio_fonte == "cd" and self.radio_alb is not None or self.radio.get("fonte") == "cd":
            self.radio_alb = {"titulo": x["album"], "artista": dado(x["artista"]), "capa": None}  # a rádio mostra o que a busca achou
            self.radio_info()
        lista = self.w("#c_faixas")
        lista.clear_options()
        for n, seg in self.duracoes.items():
            titulo = x["faixas"].get(str(n), [f"Faixa {n}"])[0]
            lista.add_option((f"{n:02d}  {escape(dado(titulo))}  [dim]{tempo(seg)}[/]", n, True))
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
            "mbid": x["id"], "discid": self.discid, "foto": x.get("foto"),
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

    # ---------- busca por foto: capa, encarte ou o próprio CD ----------

    @work(thread=True, exclusive=True, group="leitor")
    def checa_leitor(self):
        ev, _ = roda_json("leitor")
        self.call_from_thread(self.leitor_chegou, ev.get("modelo"))

    def leitor_chegou(self, modelo):
        self.leitor = modelo
        self.monta_leitores()
        for p in ("#painel_cd", "#painel_bib"):
            self.botoes_foto(self.w(p, PainelAlbum))
        self.atualiza_vinil()

    def botoes_foto(self, painel):
        """No CD do drive: buscar por foto (se há o leitor) e, numa edição achada pela foto, o link
        para associar o disco a ela no MusicBrainz (da próxima vez, ele é reconhecido direto)."""
        alb = painel.album
        cd = bool(alb) and alb["chave"] == "cd"
        b = painel.query_one(".b_foto", Button)
        # e num CD já gravado que ficou sem dados (que também pode ser preenchido à mão)
        sem = painel.id == "painel_bib" and sem_dados(alb)
        b.display = cd or sem  # pelo nome não precisa do leitor; a foto, sim (a janela da busca sabe)
        painel.query_one(".b_manual").display = painel.id == "painel_bib" and editavel(alb)
        b.disabled = self.lendo_foto
        b.label = tr("buscando…") if self.lendo_foto else tr("buscar por nome ou foto")
        painel.query_one(".b_associar").display = cd and alb.get("foto") == "musicbrainz" \
            and bool(self.toc and self.discid)
        painel.call_after_refresh(painel.arruma_acoes)

    def pede_fotos(self, alb=None):
        if alb and alb.get("chave") != "cd":  # um CD já gravado, sem dados
            self.fotos_do_disco(tr("buscar {x}", x=alb['album']), tr("capa, contracapa, encarte ou o disco"),
                                lambda fotos: self.busca_foto_bib(alb, fotos))
            return
        self.fotos_do_disco(tr("buscar o CD"), tr("capa, contracapa, encarte ou o disco"), self.busca_foto)

    def fotos_do_disco(self, titulo, dica, recebeu, passos=None):
        """Primeiro o celular (QR); embaixo, os arquivos do computador."""
        def resp(r):
            if r == "arquivo":
                self.pede_arquivo(f"{titulo} ({dica})", recebeu, varios=True)
            elif r:
                recebeu(r)
        self.push_screen(FotoCelular(titulo, dica, self.cfg["cores"], foto=bool(self.leitor), passos=passos), resp)

    def soltou(self, caminhos):
        """Arquivos arrastados para a janela (ou colados no terminal): fotos do CD no drive ou,
        na página do vinil, do vinil."""
        fotos = [c for c in caminhos if Path(c).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
        if not fotos:
            if caminhos:
                self.notify(tr("solte fotos em JPEG, PNG ou WebP."), severity="warning")
            return
        bib = self.w("#painel_bib", PainelAlbum).album
        if isinstance(self.screen, FotoCelular):
            self.screen.dismiss(fotos)
        elif self.w("#paginas").current == "vinil":
            self.busca_foto_vinil(fotos)
        elif self.w("#paginas").current == "albuns" and sem_dados(bib):
            self.busca_foto_bib(bib, fotos)
        else:
            self.busca_foto(fotos)

    def busca_foto(self, fotos):
        if not fotos:
            return
        if self.info.get("tipo") != "cd" or not self.duracoes:
            self.notify(tr("coloque o CD no drive para buscar pela foto."), severity="warning")
            return
        busca = self.args_busca(fotos)
        if busca is None or self.lendo_foto:
            return
        self.lendo_foto = True
        self.botoes_foto(self.w("#painel_cd", PainelAlbum))
        self.notify(tr("procurando no MusicBrainz e na Wikipédia…") if isinstance(fotos, dict)
                    else tr("lendo a foto e procurando no MusicBrainz…"), categoria="busca")
        self.le_fotos(self.leitura, busca)

    def args_busca(self, fotos):
        """Os argumentos do "disco foto": o nome digitado ({"album", "artista", "codigo"}) ou as fotos.
        None se não dá (fotos sem o leitor)."""
        if isinstance(fotos, dict):
            return [f"--{k}={v}" for k, v in fotos.items() if v]
        if not self.leitor:
            self.notify(tr("a busca por foto precisa do Ollama rodando, com o modelo {m}.", m=disco.MODELO_VISAO),
                        severity="warning")
            return None
        if len(fotos) > disco.MAX_FOTOS:
            self.notify(tr("no máximo {n} fotos: ficaram as primeiras.", n=disco.MAX_FOTOS), severity="warning")
        return list(fotos[:disco.MAX_FOTOS])

    @work(thread=True, group="foto")
    def le_fotos(self, vez, fotos):
        args = ["foto", *fotos, "--duracoes=" + ",".join(str(s) for _, s in sorted(self.duracoes.items()))]
        args += [f"--discid={self.discid}"] if self.discid else []
        with self.trava_mb:
            ev, erro = roda_json(*args)
        self.call_from_thread(self.foto_chegou, vez, ev, erro)

    def foto_chegou(self, vez, ev, erro):
        self.lendo_foto = False
        self.botoes_foto(self.w("#painel_cd", PainelAlbum))
        if vez != self.leitura or self.info.get("tipo") != "cd":
            return  # o disco saiu enquanto lia
        if not ev:
            self.notify(erro_(erro), severity="error", timeout=10)
            return
        novas = ev["edicoes"]
        ids = {x["id"] for x in novas if x["id"]}
        # as achadas pela foto na frente; as do disc ID continuam; a ficha "lida" substitui a vazia
        self.edicoes = [x for x in novas if x["id"]] + [x for x in self.edicoes if x["id"] and x["id"] not in ids] \
            + [x for x in novas if not x["id"]]
        self.lista_edicoes()
        lido, n = ev.get("lido", {}), len(self.duracoes)
        if ids:
            texto = trn("1 edição do MusicBrainz confere com o disco.",
                        "{n} edições do MusicBrainz conferem com o disco: escolha em CD → FLAC, na edição.", len(ids))
        elif any(x.get("foto") == "wikipedia" for x in novas):
            texto = tr("o MusicBrainz não tem este disco, mas a Wikipédia tem: escolha em CD → FLAC, na edição.")
        elif any(x.get("foto") == "digitada" for x in novas):
            texto = tr("o MusicBrainz e a Wikipédia não acharam este disco: a ficha ficou com o que você digitou. "
                       "tente outro nome, só o álbum ou a foto.")
        else:
            texto = tr("o MusicBrainz e a Wikipédia não têm este disco: a ficha ficou com o que a foto mostra.")
            if lido.get("faixas") and len(lido["faixas"]) != n:
                texto += tr(" a foto mostra {a} faixas e o CD tem {b}: os títulos ficaram de fora.", a=len(lido['faixas']), b=n)
        self.notify(escape(texto), timeout=10)

    def busca_foto_bib(self, alb, fotos):
        """Fotos de um CD já gravado que ficou sem dados: o que se achar vai para os arquivos."""
        if not fotos or self.lendo_foto:
            return
        busca = self.args_busca(fotos)
        if busca is None:
            return
        self.lendo_foto = True
        self.botoes_foto(self.w("#painel_bib", PainelAlbum))
        self.notify(tr("procurando no MusicBrainz e na Wikipédia…") if isinstance(fotos, dict)
                    else tr("lendo a foto e procurando no MusicBrainz e na Wikipédia…"), categoria="busca")
        self.le_fotos_bib(alb, busca)

    @work(thread=True, group="foto")
    def le_fotos_bib(self, alb, fotos):
        fx = sorted(alb["faixas"], key=lambda f: (f.get("disco", 1), f["n"]))
        args = ["foto", *fotos, "--duracoes=" + ",".join(str(round(f["dur"], 2)) for f in fx)]
        args += [f"--discid={alb['discid']}"] if alb.get("discid") else []
        with self.trava_mb:
            ev, erro = roda_json(*args)
        self.call_from_thread(self.foto_bib_chegou, alb, ev, erro)

    def foto_bib_chegou(self, alb, ev, erro):
        self.lendo_foto = False
        self.botoes_foto(self.w("#painel_bib", PainelAlbum))
        if not ev:
            self.notify(erro_(erro), severity="error", timeout=10)
            return
        lido, n = ev.get("lido", {}), len(alb["faixas"])
        if lido.get("faixas") and len(lido["faixas"]) != n:
            self.notify(tr("a foto mostra {a} faixas e o CD tem {b}: os títulos lidos ficaram de fora.",
                           a=len(lido['faixas']), b=n), severity="warning", timeout=10)

        def aplica(x):
            if x:
                self.aplica_dados(alb, x)
        self.push_screen(DadosDaFoto(alb, ev["edicoes"]), aplica)

    def dados_a_mao(self, alb):
        def aplica(x):
            if x:
                self.aplica_dados(alb, x)
        self.push_screen(DadosDaFoto(alb, [edicao_manual(alb)]), aplica)

    def aplica_dados(self, alb, x):
        if self.ocupado():
            return
        pasta = alb["pasta"]
        if self.fila and any((f.get("arq") or "").startswith(pasta + os.sep) for f in self.fila.faixas):
            self.para_musica()  # os arquivos mudam de nome
        self.inicia(tr("dados de {x}", x=x['album']), ["retag", pasta, "--edicao-json", json.dumps(x, ensure_ascii=False),
                                               "--raiz", str(self.musicas)])

    def associa_mb(self):
        alb = self.album_cd
        if not (alb and self.toc and self.discid):
            return
        url = (f"https://musicbrainz.org/cdtoc/attach?id={urllib.parse.quote(self.discid)}"
               f"&tracks={len(self.duracoes)}&toc={self.toc}")
        erro = disco.plat.abre(url)
        if erro:
            self.notify(erro_(erro), severity="error")
        else:
            self.notify(tr("no site, procure {a} - {b} e escolha esta edição: da próxima vez o CD é reconhecido sozinho.",
                                  a=escape(alb['artista']), b=escape(alb['album'])), timeout=12)

    def on_paste(self, e):
        """Arquivo arrastado para o terminal chega como texto colado: caminhos, um por linha ou
        entre aspas. Num campo de texto, o próprio campo fica com ele."""
        try:
            partes = shlex.split(e.text)
        except ValueError:
            return
        caminhos = [urllib.parse.unquote(p[7:]) if p.startswith("file://") else p for p in partes]
        if caminhos and all(os.path.isfile(c) for c in caminhos):
            self.soltou(caminhos)

    # ---------- rádio ----------

    def liga_radio(self, fonte):
        if self.radio.get("proc"):
            return
        args = ["radio", "--publico",
                "--cores=" + ",".join(self.cfg["cores"][k] for k in ("fundo", "borda", "texto", "destaque"))]
        if self.cfg.get("radio_mic"):
            args.append(f"--mic={self.cfg['radio_mic']}")
        if fonte == "vinil":
            # o som vem da gravação (ou do medidor, que fica ligado enquanto a rádio está no ar):
            # um programa só abre a entrada, e dá para gravar com a rádio no ar
            if not disco.RadioSaida.pode() or not (self.entrada_vinil() or self.vin["entradas"]):
                self.notify(tr("nenhuma entrada de áudio encontrada."), severity="warning")
                return
            args += [f"--entrada=captura:{disco.socket_radio()}"]
        else:  # só o som do ROKUON (o motor manda uma cópia), não tudo o que toca no computador
            args += [f"--entrada=captura:{disco.socket_radio()}"]
        self.radio = {"fonte": fonte, "proc": True}
        self.abre_radio(args)
        self.motor_radio()
        self.confere_medidor()
        self.atualiza_caixa_radio()

    @work(thread=True, group="radio")
    def abre_radio(self, args):
        proc = subprocess.Popen([*CMD_DISCO, *args], env=AMBIENTE, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.radio["proc"] = proc
        self.call_from_thread(self.radio_info)
        for linha in proc.stdout:
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            self.call_from_thread(self.radio_evento, d)
        proc.wait()
        self.call_from_thread(self.radio_fim, proc)

    def radio_evento(self, d):
        ev = d.get("ev")
        if ev == "no_ar":
            self.radio["url"] = d["url"]
        elif ev == "ouvintes":
            self.radio["nomes"] = d.get("nomes") or []
        elif ev == "chat":
            self.radio.setdefault("chat", []).append({**d, "hora": time.strftime("%H:%M")})
            if not d.get("dono") and not isinstance(self.screen, Radio):
                self.radio_novas += 1  # a mini rádio marca; o aviso só onde ela não cabe (no mini player)
                if self.mini:
                    self.notify(f"((·)) {escape(d.get('quem', ''))}: {escape(d.get('texto', ''))}", timeout=8, categoria="radio")
        elif ev == "modo":
            self.radio["modo"] = d.get("modo", "so_rokuon")
            self.radio["nivel_mic"] = 0
        elif ev == "mic":  # o medidor: só ele muda, sem refazer a tela inteira
            self.radio["nivel_mic"] = d.get("n", 0)
            if isinstance(self.screen, Radio):
                self.screen.nivel_mic()
            self.w("#mini_radio", MiniRadio).atualiza()
            return
        elif ev == "mic_erro":
            self.notify(tr("rádio: {x}", x=minuscula(msg(d.get("texto", "")))), severity="error")
        elif ev == "erro":
            self.radio["erro"] = msg(d.get("texto", ""))
            self.notify(tr("rádio: {x}", x=minuscula(self.radio["erro"])), severity="error")
        self.atualiza_caixa_radio()

    def radio_fim(self, proc):
        if self.radio.get("proc") is not proc:
            return
        erro = self.radio.get("erro")
        self.radio = {"erro": erro} if erro else {}
        self.radio_alb, self.radio_novas = None, 0
        self.motor_radio()
        self.atualiza_caixa_radio()
        self.confere_medidor()  # a entrada do vinil está livre de novo

    def desliga_radio(self):
        proc = self.radio.get("proc")
        if proc and proc is not True:
            self.para_captura(proc)  # manda "para": a Funnel fecha e a página avisa "fora do ar"

    def motor_radio(self):
        """O motor só manda o som para a rádio enquanto ela está no ar com a fonte do computador."""
        if self.motor and self.motor.poll() is None:
            self.motor_cmd(c="radio", liga=bool(self.radio.get("proc")) and self.radio.get("fonte") in ("tocando", "cd"))

    def radio_modo(self, novo=None):
        """Troca o som da rádio: só o ROKUON, o ROKUON baixo com o microfone, só o microfone (sem
        dizer qual, passa para o seguinte)."""
        proc = self.radio.get("proc")
        if not proc or proc is True or proc.poll() is not None:
            return
        ordem = [k for k, _ in MODOS_MIC]
        novo = novo or ordem[(ordem.index(self.radio.get("modo", "so_rokuon")) + 1) % len(ordem)]
        try:
            proc.stdin.write(json.dumps({"mic": novo}) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def radio_escolhe_mic(self, dev):
        """O microfone da rádio: fica na configuração e vale na hora, se ela está no ar."""
        self.cfg["radio_mic"] = dev
        grava_config(self.cfg)
        proc = self.radio.get("proc")
        if proc and proc is not True and proc.poll() is None:
            try:
                proc.stdin.write(json.dumps({"mic_dev": dev}) + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass
        if isinstance(self.screen, Radio):
            self.screen.atualiza()

    def radio_chat(self, texto):
        """Você respondendo no chat da rádio, com o seu nome."""
        proc = self.radio.get("proc")
        if not proc or proc is True or proc.poll() is not None:
            return
        import pwd
        try:
            p = pwd.getpwuid(os.getuid())
            nome = (p.pw_gecos.split(",")[0].strip() or p.pw_name).split()[0]
            nome = nome[:1].upper() + nome[1:]
        except (KeyError, IndexError):
            nome = "rokuon"
        try:
            proc.stdin.write(json.dumps({"chat": texto, "quem": nome}) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def radio_info(self):
        """Conta para a página o que está tocando."""
        proc = self.radio.get("proc")
        if not proc or proc is True or proc.poll() is not None:
            return
        if self.radio.get("fonte") == "vinil":
            selos = self.vin.get("selos") or {}
            lado = tr("lado {x}", x=self.gravando) if self.gravando else ""
            if self.radio_alb:  # o álbum que você disse ser da coleção
                d = {**self.radio_alb, "faixa": lado}
            else:
                d = {"titulo": self.w("#v_album").value.strip(), "artista": self.w("#v_artista").value.strip(),
                     "faixa": lado, "capa": selos.get(self.gravando) or next(iter(selos.values()), None)}
        elif self.fila:
            f = self.fila.atual()
            alb = self.album_de(f) or {}
            d = {"titulo": alb.get("album") or "", "artista": dado(f.get("artista") or alb.get("artista") or ""),
                 "faixa": dado(f.get("titulo") or ""), "capa": alb.get("capa")}
            if self.radio_alb and self.radio.get("fonte") == "cd":  # o álbum que você disse ser o do CD
                d.update(self.radio_alb)
        else:
            d = {"titulo": "", "artista": "", "faixa": "", "capa": None}
        self.radio["agora"] = d
        try:
            proc.stdin.write(json.dumps(d) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass
        self.atualiza_caixa_radio()

    def atualiza_caixa_radio(self):
        r, caixa = self.radio, self.w("#caixa_radio", CaixaRadio)
        if r.get("proc"):
            quem = r.get("nomes") or []
            caixa.mostra(("● " + ", ".join(quem)) if quem else tr("no ar"), no_ar=True)
        else:
            caixa.mostra("OFF")
        self.w("#mini_radio", MiniRadio).atualiza()
        if isinstance(self.screen, Radio):
            self.screen.atualiza()

    def radio_fontes(self):
        """O que a rádio pode transmitir agora: o vinil só com uma entrada de áudio ligada, o CD só com
        o drive presente; o que toca no ROKUON sempre."""
        fontes = ["tocando"]
        if self.info.get("tipo") not in (None, "sem drive", "?"):
            fontes.insert(0, "cd")
        if self.vin["entradas"]:
            fontes.insert(0, "vinil")
        return fontes

    def radio_texto_agora(self, curto=False):
        """O que a página dos amigos mostra: título, artista e faixa (ou lado)."""
        d = self.radio.get("agora") or (self.radio_alb if self.radio_fonte in ("vinil", "cd") else None) or {}
        titulo = " — ".join(filter(None, [d.get("titulo"), d.get("artista")]))
        faixa = d.get("faixa") or ""
        fonte = {"vinil": tr("vinil"), "cd": tr("CD")}.get(self.radio_fonte, tr("o que toca no ROKUON"))
        if curto:
            return f"♪ {escape(titulo or faixa or '—')}" + (f" · {escape(faixa)}" if titulo and faixa else "") + f"  [dim]({fonte})[/]"
        return (f"[dim]{tr('som')}: {fonte}[/]\n\n" + (f"[b]{escape(titulo)}[/b]\n" if titulo else "")
                + (escape(faixa) if faixa else "" if titulo else tr("[dim]nada tocando ainda[/]")))

    def atualiza_caixa_drive(self):
        """入 ON com o drive vazio (ou a bandeja aberta), 切 OFF sem drive; com disco, o título."""
        tipo, info = self.info.get("tipo"), self.info
        if isinstance(self.screen, Radio):
            self.screen.atualiza()
        rotulo = info.get("rotulo") or tr("sem rótulo")
        caixa = self.w("#caixa_drive", CaixaDrive)
        if tipo == "cd":
            alb = self.album_cd
            titulo = f"{dado(alb['artista'])} - {alb['album']}" if alb else tr("CD de áudio")
            caixa.mostra(f"♪ {titulo}", disco=True)
        elif tipo == "dvd":
            caixa.mostra(f"◉ {rotulo}", disco=True)
        elif tipo == "dados":
            caixa.mostra(f"⊟ {rotulo}", disco=True)
        elif tipo == "lendo":
            caixa.mostra(tr("lendo"), disco=True)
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
            self.abre_vlc()

    def atualiza_origens(self):
        """ISOs da pasta de vídeos (e o DVD, na conversão) nas listas de origem."""
        isos = sorted(self.videos.glob("*.iso"))
        arquivos = [(f"{f.name}  ({gb(f.stat().st_size)})", str(f)) for f in isos]  # origens do MKV
        videos = sorted([*isos, *self.videos.glob("*.mkv")], key=lambda f: f.name.casefold())
        gravados = disco.gravados()
        self.monta_videoteca(videos, gravados)
        dvd = [(tr("DVD no drive: {x}", x=self.info.get('rotulo') or tr('sem rótulo')), "drive")] \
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
        self.mostra_videos(atual)
        vazia = not lista
        self.w("#vt_vazia").display = vazia
        self.w("#painel_video").display = self.w("#div_videos").display = not vazia
        self.ajusta_layout()
        faltam = [v for v in lista if not v["capa"]]
        if faltam:
            self.busca_capas_videos(faltam)

    def mostra_videos(self, atual=None):
        """Os cartões dos vídeos, depois da busca."""
        termos = self.termos_busca("videos")
        videos = list(self.videoteca)  # já vêm pelo nome do arquivo
        if self.ordem_videos == "titulo":
            videos.sort(key=lambda v: sem_acento(v["album"]))
        elif self.ordem_videos == "ano":
            videos.sort(key=lambda v: (v["ano"] or "0000", sem_acento(v["album"])), reverse=True)
        else:
            videos.sort(key=lambda v: v["bytes"], reverse=True)
        self.vis_videos = [v for v in videos if self.video_passa(v, termos)]
        textos = [((GRAVADO if v["gravado"] else "") + escape(v["album"]), v["ano"],
                   f"{v['tipo']} · {gb(v['bytes'])}") for v in self.vis_videos]
        arqs = [v["arq"] for v in self.vis_videos]
        k = arqs.index(atual["arq"]) if atual and atual["arq"] in arqs else 0
        self.w("#lista_videos", Colecao).mostra(textos, k)
        self.conta_busca("videos", len(self.vis_videos), len(self.videoteca))
        if self.vis_videos:
            self.mostra_video(self.vis_videos[k])
        elif not self.videoteca:
            self.mostra_video(None)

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
        if 0 <= e.k < len(self.vis_videos):
            self.mostra_video(self.vis_videos[e.k])

    @on(Colecao.Escolhido, "#lista_videos")
    def video_escolhido(self, e):
        if 0 <= e.k < len(self.vis_videos):
            self.mostra_video(self.vis_videos[e.k])
            self.tocar()

    @on(Colecao.Remover, "#lista_videos")
    def video_a_remover(self, e):
        if 0 <= e.k < len(self.vis_videos):
            self.remove_video(self.vis_videos[e.k])

    # ---------- busca e ordem do catálogo ----------

    def termos_busca(self, qual):
        """O que está no campo de busca mais o filtro rápido."""
        termos = analisa_busca(self.w(f"#busca_{qual}", Input).value)
        filtro = self.lista_filtros(qual)[self.filtros[qual]][1]
        return termos + analisa_busca(filtro) if filtro else termos

    @staticmethod
    def lista_filtros(qual):
        """Os filtros rápidos (f): (rótulo, termo da busca)."""
        if qual == "videos":
            return [(tr("todos"), ""), ("ISO", "tipo:iso"), ("MKV", "tipo:mkv"), ("主", "tem:gravado"),
                    (tr("sem pôster"), "sem:capa")]
        return [(tr("todos"), ""), ("CD", "tipo:cd"), (tr("vinil"), "tipo:vinil"), ("主", "tem:gravado"),
                (tr("sem capa"), "sem:capa"), (tr("sem dados"), "sem:dados")]

    def campos_album(self, a):
        """O que a busca lê de um álbum (guardado até a biblioteca ou a ficha mudarem)."""
        c = self._campos_busca.get(a["chave"])
        if c:
            return c
        creditos = [par for f in a["faixas"] for par in f.get("cred") or []]
        u = self.ficha_usuario(a)  # o que você escreveu na ficha do disco
        creditos += [tuple(x) for x in u.get("geral", [])] + [tuple(x) for pares in u.get("faixas", {}).values() for x in pares]
        junta = lambda partes: sem_acento(" ".join(filter(None, partes)))
        papel = lambda p: any(x in sem_acento(p) for x in ("compos", "autor", "letra"))
        c = {"album": junta([a["album"], dado(a["album"])]),
             "artista": junta([a["artista"], dado(a["artista"])] + [f.get("artista", "") for f in a["faixas"]]),
             "faixa": junta([x for f in a["faixas"] for x in (f["titulo"], dado(f["titulo"]))]
                            + [m["titulo"] for f in a["faixas"] for m in f.get("marcas") or []]),
             "selo": junta([a.get("selo", "")]), "catalogo": junta([a.get("catalogo", "")]),
             "comp": junta([n for p, n in creditos if papel(p)]),
             "cred": junta([x for par in creditos for x in (par[0], dado(par[0]), par[1])])}
        c["tudo"] = " ".join([*c.values(), a["ano"] or ""])
        self._campos_busca[a["chave"]] = c
        return c

    def album_passa(self, a, termos):
        tem = {x for x, sim in (("capa", a.get("capa")), ("gravado", a.get("gravado")),
                                ("dados", not sem_dados(a))) if sim}
        return confere_busca(termos, self.campos_album(a), tipos={"vinil" if a.get("vinil") else "cd"}, tem=tem,
                             ano=a["ano"] or "")

    def video_passa(self, v, termos):
        campos = {"album": sem_acento(v["album"]), "arquivo": sem_acento(v["nome"])}
        campos["tudo"] = " ".join([*campos.values(), v["ano"], sem_acento(v["tipo"])])
        tem = {x for x, sim in (("capa", v.get("capa")), ("gravado", v.get("gravado"))) if sim}
        return confere_busca(termos, campos, tipos={sem_acento(v["tipo"])}, tem=tem, ano=v["ano"], tamanho=v["bytes"])

    def albuns_visiveis(self):
        """Os álbuns na ordem escolhida, só os que passam na busca e no filtro rápido."""
        albs = list(self.biblioteca)  # o disco já entrega por artista, ano e álbum
        if self.ordem == "titulo":
            albs.sort(key=lambda a: sem_acento(dado(a["album"])))
        elif self.ordem == "ano":
            albs.sort(key=lambda a: (a["ano"] or "0000", sem_acento(a["album"])), reverse=True)
        termos = self.termos_busca("albuns")
        return [a for a in albs if self.album_passa(a, termos)] if termos else albs


    def conta_busca(self, qual, achados, total):
        """A linha embaixo do campo: o filtro e a contagem; com o campo aberto e vazio, a dica."""
        campo = self.w(f"#busca_{qual}", Input)
        n = self.w(f"#busca_{qual}_n")
        k = self.filtros[qual]
        buscando = campo.display and bool(campo.value.strip())
        if k or buscando:
            conta = tr("{a} de {b}", a=achados, b=total) if achados else tr("nada encontrado")
            n.update(f"[b]{escape(self.lista_filtros(qual)[k][0])}[/b] · {conta}" if k else conta)
        elif campo.display:
            n.update(tr("ex.: ano:197 selo:nome tipo:vinil -palavra") if qual == "albuns"
                     else tr("ex.: ano:199 tipo:iso tam:>1gb -palavra"))
        n.display = bool(k or campo.display)


    def action_procura(self):
        """/ abre a busca na página do catálogo (de qualquer outro lugar, a de álbuns)."""
        if isinstance(self.screen, ModalScreen) or self.mini:
            return
        if self.np_aberto:
            self.fecha_tela_tocando()
        if self.w("#paginas").current not in ("albuns", "assistir"):
            self.vai_para("albuns")
        qual = "videos" if self.w("#paginas").current == "assistir" else "albuns"
        if not (self.videoteca if qual == "videos" else self.biblioteca):
            return
        self.lista_auto = False  # a lista recolhida volta
        if self.lay["lista_oculta"]:
            self.alterna_painel("lista")
        self.ajusta_layout()
        campo = self.w(f"#busca_{qual}", Input)
        campo.display = True
        self.conta_busca(qual, len(self.vis_videos if qual == "videos" else self.vis_albuns),
                         len(self.videoteca if qual == "videos" else self.biblioteca))
        campo.focus()

    @on(Input.Changed, "#busca_albuns, #busca_videos")
    def busca_mudou(self, e):
        if self._busca_timer:  # espera parar de digitar: refazer os cartões a cada letra pesa
            self._busca_timer.stop()
        self._busca_timer = self.set_timer(0.15, lambda qual=e.input.id[6:]: self.aplica_busca(qual))

    def aplica_busca(self, qual):
        if qual == "videos":
            self.mostra_videos(self.w("#painel_video", PainelVideo).video)
        else:
            self.atualiza_lista_albuns()

    @on(Input.Submitted, "#busca_albuns, #busca_videos")
    def busca_enter(self, e):
        self.w(f"#lista_{e.input.id[6:]}").focus()

    def action_fecha_busca(self):
        campo = self.focused
        qual = campo.id[6:]
        if self._busca_timer:
            self._busca_timer.stop()
        campo.value = ""
        campo.display = False
        self.w(f"#busca_{qual}_n").display = False
        self.w(f"#lista_{qual}").focus()
        self.aplica_busca(qual)

    def action_ordena(self):
        """o troca a ordem da lista: álbuns por artista, título ou ano; vídeos por título, ano ou
        tamanho (no ano e no tamanho, os maiores primeiro)."""
        pagina = self.w("#paginas").current
        if isinstance(self.screen, ModalScreen) or pagina not in ("albuns", "assistir") or self.np_aberto:
            return
        if pagina == "albuns":
            ids = [i for i, _ in ORDENS]
            self.ordem = ids[(ids.index(self.ordem) + 1) % len(ids)]
            self.cfg["ordem"] = self.ordem
            self.atualiza_lista_albuns()
            nome = dict(ORDENS)[self.ordem]
        else:
            ids = [i for i, _ in ORDENS_VIDEOS]
            self.ordem_videos = ids[(ids.index(self.ordem_videos) + 1) % len(ids)]
            self.cfg["ordem_videos"] = self.ordem_videos
            self.mostra_videos(self.w("#painel_video", PainelVideo).video)
            nome = dict(ORDENS_VIDEOS)[self.ordem_videos]
        grava_config(self.cfg)
        self.notify(tr("ordem: {x}", x=tr(nome)), timeout=2, categoria="player")

    def action_filtra(self):
        """f troca o filtro rápido da lista à vista. Não fica guardado: um filtro esquecido
        pareceria um disco sumido na próxima vez."""
        pagina = self.w("#paginas").current
        if isinstance(self.screen, ModalScreen) or pagina not in ("albuns", "assistir") or self.np_aberto:
            return
        qual = "videos" if pagina == "assistir" else "albuns"
        self.filtros[qual] = (self.filtros[qual] + 1) % len(self.lista_filtros(qual))
        self.aplica_busca(qual)

    def pula_para_faixa(self, alb):
        """Entrando num álbum achado pela busca, o cursor vai para a faixa que combinou. No vinil,
        não: o álbum é achado, e o cursor fica no primeiro lado."""
        if alb.get("vinil"):
            return
        termos = [v for campo, v, nega in self.termos_busca("albuns") if campo in (None, "faixa") and not nega]
        if not termos:
            return
        def acertos(f):  # "faixa 3" é a faixa 3, não a primeira que tem a palavra "faixa"
            nome = sem_acento(f"{f['titulo']} {dado(f['titulo'])}")
            return sum(t in nome for t in termos)
        melhor = max(range(len(alb["faixas"])), key=lambda k: acertos(alb["faixas"][k]), default=None)
        if melhor is not None and acertos(alb["faixas"][melhor]):
            self.w("#painel_bib .faixas", OptionList).highlighted = melhor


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
        self._campos_busca = {}
        self.indice = {f["arq"]: (a, f) for a in albs for f in a["faixas"]}
        self.atualiza_lista_albuns()
        self.capa_do_cd()
        if self.pl_nome:
            self.mostra_playlist(self.pl_nome)
        self.retoma()

    def atualiza_lista_albuns(self):
        lista = self.w("#lista_albuns", Colecao)
        painel = self.w("#painel_bib", PainelAlbum)
        antes = painel.album["chave"] if painel.album else None
        novo = getattr(self, "importado", None)
        if novo:
            self.importado = None
            antes = next((a["chave"] for a in self.biblioteca if a["pasta"] == novo or
                          a["pasta"].startswith(novo + os.sep)), antes)
        self.vis_albuns = self.albuns_visiveis()
        textos = []
        for a in self.vis_albuns:
            fx = a["faixas"]
            resto = " · ".join(filter(None, [a["ano"], quantas(fx), tempo(sum(f["dur"] for f in fx))]))
            textos.append(((GRAVADO if a.get("gravado") else "") + escape(dado(a["album"])), escape(dado(a["artista"])), resto))
        chaves = [a["chave"] for a in self.vis_albuns]
        k = chaves.index(antes) if antes in chaves else 0
        lista.mostra(textos, k)
        self.conta_busca("albuns", len(self.vis_albuns), len(self.biblioteca))
        vazio = not self.biblioteca
        self.w("#cat_vazio").display = vazio
        painel.display = self.w("#div_lista").display = not vazio
        self.ajusta_layout()
        if vazio:
            self.mostra_album(painel, None)
            return
        if self.vis_albuns and self.vis_albuns[k] is not painel.album:  # sem resultado, fica o que estava
            self.mostra_album(painel, self.vis_albuns[k])

    @on(Button.Pressed, "#b_importar")
    def importa(self):
        def recebeu(pasta):
            if pasta:
                self.copia_pasta(Path(pasta))
        self.pede_arquivo(tr("importar álbum"), recebeu, pasta=True)

    @work(thread=True, group="importar", exclusive=True)
    def copia_pasta(self, origem):
        """Copia os FLACs (e as capas) da pasta escolhida para a pasta de músicas, com os nomes
        tirados das tags (veja disco.plano_importacao). O que já existe é pulado."""
        aviso = lambda texto, **kw: self.call_from_thread(self.notify, texto, **kw)
        try:
            if origem.resolve().is_relative_to(self.musicas.resolve()):
                aviso(tr("essa pasta já está no catálogo."))
                return
            copias, embutidas = disco.plano_importacao(origem, self.musicas)
        except OSError as e:
            aviso(erro_(e.strerror or e), severity="error")
            return
        flacs = sum(a.suffix.lower() == ".flac" for a, _ in copias)
        if not flacs:
            aviso(tr("nenhum FLAC em {x}.", x=escape(origem.name)), severity="warning")
            return
        aviso(trn("importando 1 faixa...", "importando {n} faixas...", flacs))
        try:
            for de, para in copias:
                if not para.exists():
                    para.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(de, para)
            for dados, para in embutidas:  # capa que só existia dentro dos FLACs
                if not para.exists():
                    para.write_bytes(dados)
        except OSError as e:
            aviso(erro_(e.strerror or e), severity="error")
        else:
            aviso(trn("1 faixa no catálogo.", "{n} faixas no catálogo.", flacs))
            self.importado = str(copias[0][1].parent)  # o álbum novo já aparece escolhido
        self.call_from_thread(self.le_biblioteca)

    @on(Colecao.Remover, "#lista_albuns")
    def album_a_remover(self, e):
        if 0 <= e.k < len(self.vis_albuns):
            self.remove_album(self.vis_albuns[e.k])

    @on(Colecao.Destacado, "#lista_albuns")
    def album_destacado(self, e):
        painel = self.w("#painel_bib", PainelAlbum)
        if 0 <= e.k < len(self.vis_albuns) and self.vis_albuns[e.k] is not painel.album:
            self.mostra_album(painel, self.vis_albuns[e.k])

    @on(Colecao.Escolhido, "#lista_albuns")
    def entra_album(self, e):
        if 0 <= e.k < len(self.vis_albuns):
            if self.vis_albuns[e.k] is not self.w("#painel_bib", PainelAlbum).album:
                self.mostra_album(self.w("#painel_bib", PainelAlbum), self.vis_albuns[e.k])
            self.pula_para_faixa(self.vis_albuns[e.k])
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
        for b in (".b_tocar", ".b_pl", ".b_ficha", ".b_remover", ".b_foto", ".b_manual", ".b_associar"):
            q(b).display = bool(alb)
        # um vinil do catálogo: tirar o silêncio das pontas dos lados (os gravados antes do corte atual)
        q(".b_cortar").display = bool(alb) and bool(alb.get("vinil")) and painel.id == "painel_bib"
        q(".b_selos").display = bool(alb) and bool(alb.get("vinil")) and painel.id == "painel_bib"
        if not alb:
            vazio = painel.id == "painel_bib"
            q(".nome").update(tr("nenhum álbum ainda") if vazio else "")
            q(".artista").update("")
            q(".meta").update(tr("os FLACs de {x} aparecem aqui. Extraia um CD em Ferramentas → CD → FLAC.",
                                 x=escape(self.musicas)) if vazio else "")
            q(".selo").update("")
            q(".faixas", OptionList).clear_options()
            q(".capa").display = False
            return
        fx = alb["faixas"]
        q(".nome").update((GRAVADO if alb.get("gravado") else "") + escape(dado(alb["album"])))
        q(".artista").update(escape(dado(alb["artista"])))
        origem = tr("no drive") if alb["chave"] == "cd" else ""
        q(".meta").update(" · ".join(filter(None, [
            alb["ano"], quantas(fx), tempo(sum(f["dur"] for f in fx)), origem])))
        q(".b_pl").display = q(".b_remover").display = alb["chave"] != "cd"  # o CD no drive não sai
        self.botoes_foto(painel)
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
        titulos = [cell_len(dado(f["titulo"])) for f in faixas]
        titulos += [cell_len(m["titulo"]) + 4 for f in faixas for m in f.get("marcas") or []]
        return min(max(titulos, default=0), teto)

    def numero_faixa(self, f, alb, k, total):
        if k is not None:
            return f"{k + 1:0{max(2, len(str(total)))}d}"
        if f.get("lado"):
            return f["lado"].ljust(2)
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
        t = dado(f["titulo"])
        t = set_cell_size(t, larg - 1) + "…" if cell_len(t) > larg else t + " " * (larg - cell_len(t))
        titulo = escape(t)
        if f.get("falta"):
            return f"{num}  [dim strike]{titulo}[/]  [dim]{tr('arquivo não encontrado')}[/]"
        mais = "  [b]+[/b]" if f.get("arq") else ""  # clique no + para pôr numa playlist
        extra = ""
        if alb is None:  # na playlist, como numa coletânea: o artista de cada faixa
            extra = f["artista"]
        elif f.get("artista") and f["artista"] != alb["artista"]:
            extra = f["artista"]
        cabe = self._larg_detalhe - larg - 15  # o que sobra para o artista
        extra = f"   [dim]{escape(dado(extra))}[/]" if extra and cabe >= min(cell_len(extra), 24) else ""
        linha = f"{num}  {titulo}  [dim]{tempo(f['dur']).rjust(5)}[/]{mais}{extra}"
        if f.get("marcas") and alb is not None:  # lado de vinil: as músicas embaixo, como no encarte
            atual = self.marca_atual(f) if self.faixa_tocando(f) else None
            for i, m in enumerate(f["marcas"]):
                t = m["titulo"]
                cabe_t = max(larg - 4, 4)
                t = set_cell_size(t, cabe_t - 1) + "…" if cell_len(t) > cabe_t else t + " " * (cabe_t - cell_len(t))
                pos = (m.get("pos") or f"{f['lado']}{i + 1}").ljust(3)
                corpo = f"{escape(t)}  {tempo(m['dur']).rjust(5)}"
                linha += f"\n    [dim]{escape(pos)}[/] " + (f"[b]{corpo}[/b]" if i == atual else f"[dim]{corpo}[/]")
        return linha

    def faixa_tocando(self, f):
        return bool(self.fila) and f.get("uri") == self.fila.atual().get("uri")

    def com_scan(self, conteudo, larg, no_cursor=False):
        """A faixa tocando: um retângulo de fundo próprio com uma faixa de luz passando, como o
        scan de uma TV antiga. No cursor, o fundo é a cor de destaque, como nas outras linhas."""
        t = Text.from_markup(conteudo) if isinstance(conteudo, str) else conteudo.copy()
        if "\n" in t.plain:  # lado de vinil: o scan fica na linha do lado; as músicas seguem embaixo
            primeira, *resto = t.split("\n", include_separator=False)
            return Text("\n").join([self.com_scan(primeira, larg, no_cursor), *resto])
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

    def anda_scan_timer(self):
        # o timer pode disparar na saída, com os painéis já desmontados (visto no Textual 2.1)
        try:
            self.anda_scan()
        except NoMatches:
            pass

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
            fila = self.lista_np()
            if self.np_scan and self.np_scan[0] < fila.option_count and fila.scrollable_content_region.width:
                k, texto = self.np_scan
                fila.replace_option_prompt_at_index(k, self.com_scan(texto, fila.scrollable_content_region.width,
                                                                      fila.highlighted == k))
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
        vir = None
        if not isinstance(tela, ModalScreen):
            dv = self.w("#np_vinil")
            r = dv.content_region
            if self.virada and tela is self.screen_stack[0] and visivel(dv) and r.width and r.height:
                vir = {"x": r.x, "y": r.y, "w": r.width, "h": r.height,
                       "de": disco.svg_lado(self.virada["de"]), "para": disco.svg_lado(self.virada["para"])}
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
        dv = self.w("#np_vinil")
        if tela is self.screen_stack[0] and self.visual_np() == "disco" and not self.virada and visivel(dv):
            r = dv.content_region
            png = self.vinil_png.get(self.np_selo)
            if not png:
                self.pede_disco_vinil()
            elif r.width and r.height:
                logo = {"x": r.x, "y": r.y, "w": r.width, "h": r.height, "gira": bool(self.fila) and self.tocando,
                        "arq": png[0], "brilho": png[1]}
        painel = None  # os medidores e as bobinas, que a janela desenha
        v = self.visual_np()
        if tela is self.screen_stack[0] and v in ("vu", "fita") and self.fila and visivel(self.w(f"#np_{v}")):
            r = self.w(f"#np_{v}").content_region
            dur = self.dur or self.fila.atual()["dur"]
            if r.width and r.height:
                painel = {"tipo": v, "x": r.x, "y": r.y, "w": r.width, "h": r.height, "gira": self.tocando,
                          "fr": round(min(self.seg / dur, 1), 3) if dur else 0, "cores": self.cfg["cores"]}
        if painel != self._painel_enviado:
            self._painel_enviado = painel
            self.ponte.manda(painel=painel)
        if logo != self._logo_enviado:
            self._logo_enviado = logo
            self.ponte.manda(logo=logo)
        if vir != self._vir_enviada:
            self._vir_enviada = vir
            self.ponte.manda(virada=vir)

    def msg_janela(self, d):
        if "celula" in d:
            cw, ch = d["celula"]
            if cw and ch:
                self.razao = ch / cw
                self.tam_dvd = None
                for p in self.paineis():
                    p.tam_capa = None
                self.np_tam = self.vinil_tam = None
                self.ajusta_layout()
                if isinstance(self.screen, Abertura):
                    self.screen.ajusta()
        if "arquivo" in d:
            resposta, varios = self.pedidos.pop(d["arquivo"].get("id"), (None, False))
            if resposta:
                caminho = d["arquivo"].get("caminho")
                resposta((d["arquivo"].get("caminhos") or ([caminho] if caminho else None)) if varios else caminho)
        if "soltou" in d:
            self.soltou(d["soltou"])
        if "tamanho" in d:  # Ctrl+= / Ctrl+- na janela
            self.cfg["tamanho"] = d["tamanho"]
            grava_config(self.cfg)
            self.mostra_tamanho()

    def ver_capa(self, alvo):
        """Abre a capa inteira no visualizador de imagens do sistema."""
        arq = (alvo or {}).get("capa")
        if not arq:
            self.escolhe_capa(alvo)
            return
        erro = disco.plat.abre(arq)
        if erro:
            self.notify(erro_(erro), severity="error")

    # ---------- escolher capa ----------

    def pede_arquivo(self, titulo, resposta, pasta=False, tipos=None, varios=False):
        """Escolha de imagem, pasta ou arquivo de `tipos` (extensões, como ["iso", "mkv"]): o
        diálogo da janela, o zenity, ou digitar o caminho. Com `varios`, várias fotos (JPEG, PNG ou
        WebP), e a resposta recebe uma lista."""
        if self.ponte:
            self.n_capa += 1
            self.pedidos[self.n_capa] = (resposta, varios)
            self.ponte.manda(escolhe_arquivo={"id": self.n_capa, "titulo": titulo, "pasta": pasta,
                                              "tipos": tipos or [], "varios": varios})
        elif shutil.which("zenity") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
            self.zenity(titulo, resposta, pasta, tipos, varios)
        else:
            oque = tr("caminho da pasta") if pasta else tr("caminho do arquivo ({x})", x=', '.join(tipos).upper()) if tipos \
                else tr("caminho da imagem (JPEG ou PNG)")
            self.push_screen(PedeNome(f"{escape(titulo)}: {oque}"),
                             lambda c: resposta(([os.path.expanduser(c)] if varios else os.path.expanduser(c))
                                                if c else None))

    @work(thread=True, group="zenity")
    def zenity(self, titulo, resposta, pasta=False, tipos=None, varios=False):
        padroes = " ".join(f"*.{x} *.{x.upper()}" for x in tipos or [])
        imagens = "*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG" + (" *.webp *.WEBP" if varios else "")
        filtro = ["--directory"] if pasta else [f"--file-filter={'/'.join(tipos).upper()} | {padroes}"] if tipos \
            else [f"--file-filter={tr('Imagens')} | {imagens}"]
        if varios:
            filtro += ["--multiple", "--separator=\n"]
        r = subprocess.run(["zenity", "--file-selection", f"--title={titulo}", *filtro],
                           capture_output=True, text=True)
        saida = r.stdout.strip()
        self.call_from_thread(resposta, (saida.splitlines() if varios else saida) or None)

    def escolhe_capa(self, alvo):
        if not alvo or not alvo.get("destino"):
            return

        def recebeu(caminho):
            if not caminho:
                return
            if not disco.dimensoes_imagem(caminho):
                self.notify(tr("use uma imagem JPEG ou PNG."), severity="warning")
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
                self.notify(erro_(e.strerror or e), severity="error")
                return
            # vale para todos que usam esta capa (o CD no drive e o mesmo álbum na biblioteca)
            for a in [self.album_cd, self.dvd, *self.biblioteca, *self.videoteca]:
                if a and a.get("destino") == alvo["destino"]:
                    a["capa"] = str(novo)
                    self.redesenha_capas(a)
            self.notify(tr("capa salva em {x}", x=escape(novo)))
        self.pede_arquivo(tr("capa de {x}", x=alvo.get('album', '')), recebeu)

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
        self._campos_busca.pop(alb.get("chave"), None)  # a busca também lê a ficha
        arq = self.arquivo_usuario(alb)
        try:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(u, ensure_ascii=False, indent=1))
        except OSError as e:
            self.notify(erro_(e.strerror or e), severity="error")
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
        novo = not self.motor or self.motor.poll() is not None
        if novo:
            self.motor = subprocess.Popen([*CMD_DISCO, "motor"], env=AMBIENTE, stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          text=True, errors="replace")
            threading.Thread(target=self.le_motor, args=(self.motor,), daemon=True).start()
        try:
            if novo and self.radio.get("proc") and self.radio.get("fonte") in ("tocando", "cd") and c.get("c") != "radio":
                self.motor.stdin.write(json.dumps({"c": "radio", "liga": True}) + "\n")  # a rádio já está no ar
            if novo and self.volume != 100 and c.get("c") != "volume":  # um motor novo começa no máximo
                self.motor.stdin.write(json.dumps({"c": "volume", "v": self.volume / 100}) + "\n")
            self.motor.stdin.write(json.dumps(c) + "\n")
            self.motor.stdin.flush()
        except OSError:
            self.notify(tr("erro: tocador sem resposta."), severity="error")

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
            self.notify(tr("erro: tocador parou; confira o GStreamer."), severity="error")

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
            self.motor_cmd(c="prox", uri=prox["uri"] if prox and not self.lado_seguinte() else None)
            self.depois_de_trocar()
        elif ev == "fim":
            if self.lado_seguinte():  # acabou um lado do vinil: o disco vira e espera o play
                self.comeca_virada()
                return
            self.fila = None
            self.depois_de_trocar()
        elif ev == "virada":
            chave = self.quadros_vir.pop(("pedido", d.get("id")), None)
            if chave:
                self.quadros_vir[chave] = d.get("quadros") or []
        elif ev == "erro" and self.fila:
            self.notify(tr("erro: {x} ({y})", x=escape(msg(d.get('texto', ''))), y=escape(dado(self.fila.atual()['titulo']))),
                        severity="error")
            if self.fila.proxima():
                self.fila.pos += 1
                self.toca_atual()
            else:
                self.fila = None
                self.depois_de_trocar()
        elif ev == "esp":
            if self.w("#paginas").current == "agora":
                alvo = "#np_cascata" if self.visual_np() == "cascata" else "#np_esp"
                self.w(alvo).recebe(d.get("v") or [])
        elif ev == "vu":
            # a escala de um VU: o ponteiro sobe de -40 dB e chega ao fim em -6 dB
            niveis = [min(max((db + 40) / 34, 0), 1) for db in d.get("rms") or []]
            niveis = (niveis + niveis)[:2] if len(niveis) == 1 else niveis[:2]
            if len(niveis) == 2 and self.visual_np() == "vu":
                self.w("#np_vu").recebe(niveis)
                if self.ponte:
                    self.ponte.manda(nivel=niveis)
        elif ev == "disco_vinil":
            self.vinil_png[d.get("selo")] = (d["arq"], d["brilho"])
        elif ev == "logo":
            chave = self.logo_quadros.pop(("pedido", d.get("id")), None)
            if chave:
                self.logo_quadros[chave] = d.get("quadros") or []
                if chave[0] == "abertura" and isinstance(self.screen, Abertura):
                    self.screen.ajusta()
        elif ev == "capa":
            chave, capa, alvo = self.capa_pedida.pop(d.get("id"), (None, None, None))
            if chave:
                self.capas[chave] = d.get("celulas")
                if capa.alvo is alvo and (capa.styles.width.value, capa.styles.height.value) == chave[2:] \
                        and not (self.virada and capa.id == "np_capa"):
                    capa.mostra(d.get("celulas"))

    def toca(self, fila):
        if fila.atual()["uri"].startswith("cdda:") and self.proc:
            self.notify(tr("drive em utilização; espere concluir a {x} para reproduzir.", x=self.tipo_tarefa()),
                        severity="warning")
            return
        self.fila = fila
        self.toca_atual()
        self.abre_tela_tocando()

    def toca_atual(self):
        if self.virada:  # a capa volta para o lugar do disco virando
            self.virada, self.np_faixa = None, None
        f, prox = self.fila.atual(), self.fila.proxima()
        self.n_toca += 1
        # entre os lados de um vinil não há emenda: o lado acaba e o disco vira
        self.motor_cmd(c="toca", n=self.n_toca, uri=f["uri"],
                       prox=prox["uri"] if prox and not self.lado_seguinte() else None)
        self.atualiza_espectro()  # o motor pode ter sido reaberto
        self.seg, self.dur, self.tocando = 0.0, f["dur"], True
        self.depois_de_trocar()

    # ---------- vinil: lados inteiros e o disco virando ----------

    def lado_seguinte(self):
        """O próximo lado do mesmo vinil, se a fila está num lado e o que vem é o outro."""
        if not self.fila:
            return None
        f, prox = self.fila.atual(), self.fila.proxima()
        if f.get("lado") and prox and prox.get("lado") and f.get("arq") and prox.get("arq") \
                and Path(f["arq"]).parent == Path(prox["arq"]).parent:
            return prox
        return None

    def comeca_virada(self):
        de = self.fila.atual()["lado"]
        self.fila.pos += 1
        para = self.fila.atual()["lado"]
        self.n_toca += 1  # o que ainda vier do lado que acabou é descartado
        self.virada = {"de": de, "para": para, "k": -5, "mostrado": None}  # -5: um instante parado antes de virar
        self.seg, self.dur, self.tocando = 0.0, self.fila.atual()["dur"], False
        self.depois_de_trocar()
        self.atualiza_tela(tudo=True)

    def marca_atual(self, f):
        """Qual música do lado está tocando, pelo tempo."""
        marcas = f.get("marcas") or []
        if not marcas or self.virada:
            return None
        return max((i for i, m in enumerate(marcas) if m["t"] <= self.seg + 0.5), default=0)

    def anda_virada(self):
        """No terminal, a animação da virada na caixa da capa do player, um quadro por vez; o
        último (o disco parado no lado novo) fica até o play. Na janela, ela desenha sozinha."""
        v = self.virada
        if not v or self.ponte or self.w("#paginas").current != "agora":
            return
        capa = self.w("#np_vinil", LogoDisco)  # no lugar do disco que gira
        larg, alt = capa.styles.width, capa.styles.height
        if not visivel(capa) or not larg or not alt:
            return
        self._vinil_mostrado = None  # depois da virada, o disco volta a ser desenhado
        chave = (int(larg.value), int(alt.value), self.cfg["cores"]["fundo"], v["de"], v["para"])
        quadros = self.quadros_vir.get(chave)
        if quadros is None:
            if ("pedindo", chave) not in self.quadros_vir:
                self.n_capa += 1
                self.quadros_vir[("pedindo", chave)] = True
                self.quadros_vir[("pedido", self.n_capa)] = chave
                self.motor_cmd(c="virada", id=self.n_capa, de=v["de"], para=v["para"], larg=chave[0],
                               alt=chave[1], fundo=chave[2], modo=MODO_CAPA)
            return
        if not quadros:
            return
        k = min(max(v["k"], 0), len(quadros) - 1)
        if v["mostrado"] != (chave, k):
            v["mostrado"] = (chave, k)
            capa.update(texto_celulas(quadros[k]))
        if v["k"] < len(quadros) - 1:
            v["k"] += 1

    # ---------- retomar: a fila e o ponto onde parou ----------

    def guarda_retomar(self):
        """Guarda o que está tocando (a cada 30 s e ao sair). CD fica de fora: pode não estar lá."""
        if self._retomar:  # ainda não leu a biblioteca: não apaga o que guardou da última vez
            return
        f = self.fila
        arqs = [x.get("arq") for x in f.faixas] if f else []
        estado = {"arqs": arqs, "ordem": f.ordem, "pos": f.pos, "modo": f.modo, "nome": f.nome,
                  "aleatorio": f.aleatorio, "seg": round(self.seg, 1), "tocando": self.tocando} \
            if arqs and all(arqs) else None
        if estado != self.cfg.get("retomar"):
            if estado:
                self.cfg["retomar"] = estado
            else:
                self.cfg.pop("retomar", None)
            grava_config(self.cfg)

    def retoma(self):
        """Ao abrir, a fila volta pausada no ponto onde parou; p continua. Depois de trocar o
        idioma, continua tocando: a música só deu uma pausa."""
        r, self._retomar = self.cfg.get("retomar") if self._retomar else None, False
        if not r or self.fila:
            return
        try:
            faixas = [self.faixa_de_arquivo(a) for a in r["arqs"]]
            ordem, pos = [k for k in r["ordem"]], r["pos"]
            if sorted(ordem) != list(range(len(faixas))) or faixas[ordem[pos]].get("falta"):
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError):  # o arquivo saiu, ou a configuração é antiga
            self.cfg.pop("retomar", None)
            return
        # as que sumiram saem do que ainda ia tocar
        ordem = ordem[:pos + 1] + [k for k in ordem[pos + 1:] if not faixas[k].get("falta")]
        fila = Fila(faixas, r.get("modo", "album"), nome=r.get("nome", ""))
        fila.ordem, fila.pos, fila.aleatorio = ordem, pos, bool(r.get("aleatorio"))
        self.fila = fila
        continua = bool(r.get("tocando")) and self.reiniciado
        f, prox = fila.atual(), fila.proxima()
        self.n_toca += 1
        self.seg, self.dur, self.tocando = float(r.get("seg") or 0), f["dur"], continua
        self.motor_cmd(c="toca", n=self.n_toca, uri=f["uri"], seg=self.seg, pausado=not continua,
                       prox=prox["uri"] if prox and not self.lado_seguinte() else None)
        self.depois_de_trocar()

    def depois_de_trocar(self):
        self.radio_info()
        self.atualiza_tocando()
        self.marca_tocando()
        if bool(self.fila) != self._menu_com_fila:  # "Tocando agora" entra ou sai do menu
            self._menu_com_fila = bool(self.fila)
            self.w("#menu", Menu).monta()
        if not self.fila:
            self.guarda_retomar()  # parou de propósito ou acabou: da próxima vez não volta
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
        (self.w("#np_play") if self.mini else self.lista_np()).focus()

    def action_tela_tocando(self):
        self.abre_tela_tocando()

    def fecha_tela_tocando(self):
        if not self.np_aberto:
            return
        self.muda_mini(False)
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
        if self.mini:  # primeiro volta do mini para o player
            self.muda_mini(False)
        else:
            self.fecha_tela_tocando()

    def atualiza_espectro(self):
        """O motor só mede o áudio com as barras, a cascata ou os medidores à vista."""
        na_tela = bool(self.fila) and self.w("#paginas").current == "agora"
        v = self.visual_np()
        quer, vu = na_tela and v in ("barras", "cascata"), na_tela and v == "vu"
        if self.motor and self.motor.poll() is None and self._esp != (self.motor, quer, vu):
            self._esp = (self.motor, quer, vu)
            self.motor_cmd(c="espectro", liga=quer)
            self.motor_cmd(c="niveis", liga=vu)

    def tipo_np(self):
        return "vinil" if self.np_vinil_modo else "cd"

    def visual_np(self):
        """O visual à mostra: o escolhido; o disco enquanto vira de lado; no mini player, só imagem."""
        if self.virada or (self.mini and self.np_vinil_modo):
            return "disco"
        return "capa" if self.mini else self.visuais[self.tipo_np()]

    def action_troca_visual(self):
        if self.mini:
            return
        ids = [v for v, _ in VISUAIS]
        tipo = self.tipo_np()
        self.visuais[tipo] = ids[(ids.index(self.visuais[tipo]) + 1) % len(ids)]
        self.cfg["visuais"] = self.visuais
        grava_config(self.cfg)
        self.np_tam, self._larg_fila = None, None
        self.ajusta_np()
        self.atualiza_tela(tudo=True)
        self.atualiza_espectro()

    def mostra_visual(self):
        """Deixa à direita só o visual escolhido, e a lista e os créditos à esquerda."""
        v = self.visual_np()
        for nome, id_ in (("barras", "#np_esp"), ("cascata", "#np_cascata"), ("vu", "#np_vu"), ("fita", "#np_fita"),
                          ("notas", "#np_notas_caixa"), ("disco", "#np_vinil")):
            self.w(id_).display = v == nome
        capa = self.w("#np_capa", Capa)
        if v == "capa" and self.np_alb:
            self.mostra_capa(capa, self.np_alb, self.np_tam)
        else:
            capa.alvo, capa.display = None, False
        if v == "notas":
            f = self.ficha_completa(self.np_alb) if self.np_alb else {"tem": False}
            self.w("#np_notas").update(texto_ficha(f) if f.get("tem") else tr("sem créditos para este disco."))
        self.w("#np_fila_t").display = self.w("#np_fila").display = not self.mini

    def ajusta_np(self):
        """Os tamanhos do player: o lado do visual, a imagem do maior tamanho que cabe nele."""
        pag = self.w("#agora")
        if not visivel(pag):
            return
        if self.mini and self.ponte:  # sem barra de título, o resto do mini player arrasta a janela
            self.ponte.manda(mini_fixas=[self.w("#np_prog").region.y, self.w("#np_teclas").region.y])
        r = pag.content_region
        W, H = r.width, r.height
        if W < 20 or H < 6:
            return
        razao = self.razao or razao_celula()
        alto = H if self.mini else max(4, H - 6)  # sem o visor, o tempo e as teclas
        limite = int(W * 0.45) if self.mini else max(24, int(W * 0.52))
        nada = self.visual_np() == "nada"
        linhas = min(alto, 12 if self.mini else 60)
        cols = round(linhas * razao)
        if cols > limite:
            cols = limite
            linhas = round(cols / razao)
        tam = (cols, linhas) if linhas >= 4 and cols >= 8 else None
        # em número: uma coluna "auto" mediria o conteúdo, e as barras e os medidores não têm tamanho
        lado = 0 if nada else cols if self.mini else limite
        self.w("#np_dir").styles.width = lado
        pag.styles.grid_columns = f"1fr {lado}"
        if tam and tam != self.vinil_tam:
            disco_ = self.w("#np_vinil", LogoDisco)
            disco_.styles.width, disco_.styles.height = tam
            self.vinil_tam = tam
            self.vinil_k, self._vinil_mostrado = 0, None
            disco_.update("")
        larg_fila = self.w("#np_fila", OptionList).size.width
        if tam != self.np_tam or larg_fila != self._larg_fila:
            self.np_tam, self._larg_fila = tam, larg_fila
            self.atualiza_tela(tudo=True)

    def lista_np(self):
        return self.w("#np_fila", OptionList)

    def lista_np_t(self):
        return self.w("#np_fila_t")

    def aplica_modo_np(self, vinil):
        if vinil == self.np_vinil_modo:
            return
        self.np_vinil_modo = vinil
        self.np_tam, self._larg_fila = None, None
        self.call_after_refresh(self.ajusta_np)


    # ---------- o mini player ----------

    MINI = (84, 12)  # colunas e linhas da janela no mini player

    def action_volume(self, passo):
        if isinstance(self.screen, ModalScreen):
            return
        self.muda_volume(self.volume + passo)
        if not self.np_aberto:  # no player, o visor já mostra
            self.notify(tr("volume: {n}%", n=self.volume), timeout=1.5, categoria="player")

    def muda_volume(self, v):
        self.volume = max(0, min(100, int(v)))
        self.cfg["volume"] = self.volume
        grava_config(self.cfg)
        if self.motor and self.motor.poll() is None:  # senão, vale quando o motor abrir
            self.motor_cmd(c="volume", v=self.volume / 100)
        self.atualiza_tocando()

    def action_mini(self):
        if isinstance(self.screen, ModalScreen):
            return
        if not self.fila:
            self.notify(tr("nada tocando."), timeout=3, categoria="player")
            return
        self.muda_mini(not self.mini)

    @on(Button.Pressed, "#np_mini")
    def _np_mini(self):
        self.muda_mini(not self.mini)

    def muda_mini(self, liga):
        """A janela encolhe só com o player (ou volta ao tamanho de antes). No terminal, a tela não
        muda de tamanho: fica só o player compacto."""
        if liga == self.mini:
            return
        if liga:
            self.fecha_escolha(devolve_foco=False)
            self.abre_tela_tocando()
        self.mini = liga
        self.screen_stack[0].set_class(liga, "mini")
        self.w("#np_mini", Button).label = "[ ▣ ]" if liga else tr("[ mini ]")
        self.mostra_visual()
        self.w("#np_creditos").display = not liga and bool(self.w("#np_creditos").renderable)
        if self.ponte:
            self.ponte.manda(mini=dict(zip(("cols", "linhas"), self.MINI)) if liga else None)
        self.np_tam, self._larg_fila = None, None
        self.ajusta_layout()
        self.atualiza_espectro()
        if liga:
            self.w("#np_play").focus()
        elif self.fila and self.np_aberto:
            self.lista_np().focus()
        self.call_after_refresh(self.ajusta_np)

    # ---------- os controles de mídia do sistema ----------

    def liga_mpris(self):
        if self.is_headless and not os.environ.get("ROKUON_TESTE_MPRIS"):
            return  # os testes automáticos não aparecem nos controles do sistema

        def na_interface(acao):
            return lambda *a: self.call_from_thread(acao, *a)

        def alterna_se(queria_tocando):
            def faz():
                if self.fila and self.tocando != queria_tocando:
                    self.action_pausa()
            return faz

        def busca(seg):
            dur = self.dur or (self.fila.atual()["dur"] if self.fila else 0)
            if dur:
                self.busca_fracao(seg / dur)
                self.mpris.buscou(self.seg)
        self.mpris = mpris.Mpris({"anterior": na_interface(self.action_anterior), "proxima": na_interface(self.action_proxima),
                                  "alterna": na_interface(self.action_pausa), "toca": na_interface(alterna_se(True)),
                                  "pausa": na_interface(alterna_se(False)), "para": na_interface(self.action_parar),
                                  "busca": na_interface(busca), "traz": na_interface(self.traz_janela),
                                  "sai": na_interface(self.action_sair),
                                  "volume": na_interface(lambda v: self.muda_volume(round(v * 100)))}, pode_trazer=bool(self.ponte))

    def traz_janela(self):
        if self.ponte:
            self.ponte.manda(traz=True)

    def avisa_mpris(self):
        """Diz aos controles de mídia o que está tocando (eles só avisam o sistema quando muda)."""
        if not self.mpris:
            return
        if not self.fila:
            self.mpris.atualiza("Stopped", None, False, 0.0, self.volume / 100)
            return
        f = self.fila.atual()
        mi = self.marca_atual(f)
        alb = self.album_de(f) or {}
        marca = f["marcas"][mi] if mi is not None else {}
        lado = self.virada and self.virada["para"]
        self.mpris.atualiza("Playing" if self.tocando else "Paused", {
            "id": f"{self.n_toca}_{mi or 0}", "dur": self.dur or f["dur"], "capa": alb.get("capa"),
            "titulo": tr("lado {x}", x=lado) if lado else marca.get("titulo") or dado(f["titulo"]),
            "artista": marca.get("artista") or dado(f.get("artista", "")), "album": dado(f.get("album", ""))},
            bool(self.fila.proxima()), self.seg, self.volume / 100)

    def selo_de(self, alb, lado=None):
        """A arte do selo: a foto do selo do lado que toca (selo-A.jpg), selo.jpg (ou .png) na pasta
        do álbum, se houver; senão a capa."""
        alb = alb or {}
        pasta = Path(alb["pasta"]) if alb.get("pasta") else Path(alb["capa"]).parent if alb.get("capa") else None
        if not pasta:
            return None
        nomes = ([f"selo-{lado}.jpg"] if lado else []) + ["selo.jpg", "selo.png"]
        return next((str(pasta / n) for n in nomes if (pasta / n).exists()), alb.get("capa"))

    def pede_disco_vinil(self):
        selo = self.np_selo
        if selo in self.vinil_png or self.vinil_png.get(("pedindo", selo)):
            return
        self.vinil_png[("pedindo", selo)] = True
        self.motor_cmd(c="disco_vinil", selo=selo)

    def gira_vinil(self):
        """No terminal, o disco do vinil gira trocando os quadros que o motor desenhou."""
        if self.ponte or self.visual_np() != "disco" or self.virada or not self.vinil_tam:
            return
        w = self.w("#np_vinil", LogoDisco)
        if not visivel(w):
            return
        png = self.vinil_png.get(self.np_selo)
        if not png:
            self.pede_disco_vinil()
            return
        chave = ("vinil", self.vinil_tam, self.cfg["cores"]["fundo"], png[0])
        quadros = self.logo_quadros.get(chave)
        if quadros is None:
            if ("pedindo", chave) not in self.logo_quadros:
                self.n_capa += 1
                self.logo_quadros[("pedindo", chave)] = True
                self.logo_quadros[("pedido", self.n_capa)] = chave
                larg, alt = self.vinil_tam
                self.motor_cmd(c="logo", id=self.n_capa, svg=png[0], brilho=png[1], larg=larg, alt=alt,
                               fundo=chave[2], modo=MODO_CAPA)
            return
        if not quadros:
            return
        if self.tocando:  # pausado, o disco para onde estava
            self.vinil_k = (self.vinil_k + 1) % len(quadros)
        if self._vinil_mostrado != (chave, self.vinil_k):
            self._vinil_mostrado = (chave, self.vinil_k)
            w.update(texto_celulas(quadros[self.vinil_k % len(quadros)]))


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
        if not self.fila or e.option_index >= len(self.np_opcoes):
            return
        oque, v = self.np_opcoes[e.option_index]
        if oque == "marca":  # as músicas do lado só informam: no vinil se escolhe o lado, não a faixa
            return
        elif 0 < v < len(self.fila.ordem) - self.fila.pos:
            self.fila.pos += v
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
        vir = self.virada
        self.w("#np_play").set_class(self.tocando, "ativa")
        self.w("#np_pausa").set_class(not self.tocando and not vir, "ativa")
        mi = self.marca_atual(f)
        marcas = f.get("marcas") or []
        if tudo or self.np_faixa is not f or mi != self.np_marca:
            self.np_faixa, self.np_marca = f, mi
            fila = self.fila
            lado = tr("lado {x}", x=f['lado']) if f.get("lado") else ""
            self.w("#np_album").update(escape(" · ".join(filter(None, [dado(f["album"]), f.get("ano"), lado]))))
            self.w("#np_artista").update(escape(marcas[mi]["artista"] if mi is not None and marcas[mi]["artista"]
                                                else dado(f["artista"])))
            alb = self.album_de(f)
            self.aplica_modo_np(bool(f.get("lado")))
            self.np_alb, self.np_selo = alb, self.selo_de(alb, f.get("lado"))
            if vir:
                vir["mostrado"] = None
            self.mostra_visual()
            # no vinil, o espaço é das músicas do lado (os créditos ficam na ficha técnica)
            cred = [] if f.get("lado") else self.creditos_faixa(f, alb)[:5]
            papeis = [escape(minuscula(dado(p))) for p, _ in cred]
            col = max([14] + [cell_len(p) + 2 for p in papeis])  # o nome nunca encosta no papel
            texto_cred = "\n".join(f"[dim]{ajusta(p, col)}[/]{escape(v)}" for p, (_, v) in zip(papeis, cred))
            if vir:
                texto_cred = tr("o disco virou.  [b]▶[/b] toca o lado {x}", x=escape(vir['para']))
            self.w("#np_creditos").update(texto_cred)
            self.w("#np_creditos").display = bool(texto_cred) and not self.mini and self.visual_np() != "notas"
            alea = self.w("#np_alea", Button)
            alea.display = fila.modo == "playlist"
            alea.label = tr("random 入") if fila.aleatorio else tr("random 切")
            lista = self.lista_np()
            larg = max(12, lista.size.width - 12)
            corta = lambda t, n=larg: escape(t if cell_len(t) <= n else set_cell_size(t, n - 1) + "…")
            restam = fila.ordem[fila.pos:]
            lista.clear_options()
            self.np_opcoes, self.np_scan = [], None
            if marcas:  # lado de vinil: as músicas dele, a que toca marcada; depois, os outros lados
                for i, m in enumerate(marcas):
                    pos = escape((m.get("pos") or f"{f['lado']}{i + 1}").ljust(3))
                    if i == mi:
                        texto = f"[b]再生中  {pos} {corta(m['titulo'], larg - 4)}[/b]   {tempo(m['dur'])}"
                        self.np_scan = (len(self.np_opcoes), texto)
                    else:
                        texto = f"[dim]{pos}[/] {corta(m['titulo'], larg - 4)}   [dim]{tempo(m['dur'])}[/]"
                        texto = f"[dim]{texto}[/]" if mi is not None and i < mi else texto
                    lista.add_option(texto)
                    self.np_opcoes.append(("marca", m["t"]))
            for j, i in enumerate(restam):
                if marcas and j == 0:
                    continue
                x = fila.faixas[i]
                dur = tempo(x["dur"])
                if j == 0:
                    texto = f"[b]再生中  {corta(dado(x['titulo']))}[/b]   {dur}"
                    self.np_scan = (len(self.np_opcoes), texto)
                else:
                    texto = f"[dim]{j:>2}[/]  {corta(dado(x['titulo']))}   [dim]{dur}[/]"
                lista.add_option(texto)
                self.np_opcoes.append(("fila", j))
            if vir:
                self.np_scan = None
            lista.highlighted = mi or 0
            resto = sum(fila.faixas[i]["dur"] for i in restam[1:])
            self.lista_np_t().update(f"もうすぐ  {tempo(resto)}" if len(restam) > 1 else "")
            titulo = tr("lado {x}", x=vir['para']) if vir else marcas[mi]["titulo"] if mi is not None else dado(f["titulo"])
            self.np_titulo_txt = f"[b]{escape(titulo)}[/b]"
            self.anda_scan(passo=0)
        dur = self.dur or f["dur"]
        if mi is not None:
            n = marcas[mi].get("pos") or f"{f['lado']}{mi + 1}"
        else:
            n = f.get("lado") or f.get("n") or self.fila.pos + 1
        n = f"{n:02d}" if isinstance(n, int) else n.rjust(2)
        estado = "◑ 裏返し" if vir else "▶ 再生" if self.tocando else "▮▮ 一時停止"
        estado += " " * (12 - cell_len(estado))  # o kanji ocupa duas colunas
        self.w("#np_visor").update(f"{estado}  {n}   {mmss2(self.seg)} / {mmss2(dur)}   {tr('vol {n}', n=self.volume)}")
        self.w("#np_prog", ProgressBar).update(progress=min(self.seg / dur, 1) * 100 if dur else 0)
        if self.mini:
            prox = self.a_seguir(f, mi)
            self.w("#np_a_seguir").update(tr("a seguir: {x}", x=escape(prox)) if prox else "")

    def a_seguir(self, f, mi):
        """O que toca depois: a próxima música do lado do vinil, ou a próxima da fila."""
        marcas = f.get("marcas") or []
        if mi is not None and mi + 1 < len(marcas):
            return marcas[mi + 1]["titulo"]
        prox = self.fila.proxima()
        if not prox:
            return ""
        return tr("lado {x}", x=prox["lado"]) if prox.get("lado") else dado(prox["titulo"])

    def atualiza_tocando(self):
        self.avisa_mpris()
        caixa = self.w("#tocando")
        if not self.fila or self.np_aberto:  # no player, a barra de baixo seria repetida
            caixa.remove_class("ativa")
            self.atualiza_tela()
            return
        caixa.add_class("ativa")
        f = self.fila.atual()
        mi = self.marca_atual(f)
        nome = tr("lado {x} · ▶ para tocar", x=self.virada['para']) if self.virada else \
            f["marcas"][mi]["titulo"] if mi is not None else dado(f["titulo"])
        self.w("#bt_nome", Letreiro).muda(nome)
        self.w("#bt_comp", Letreiro).muda(dado(self.compositor(f)))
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
        self.virada, self.np_faixa = None, None
        if self.motor and self.motor.poll() is None:
            self.motor_cmd(c="para")
        self.fila = None
        self.depois_de_trocar()

    def action_pausa(self):
        if self.virada:  # o disco já virou: o play começa o outro lado
            self.toca_atual()
        elif self.fila:
            self.motor_cmd(c="pausa")

    def action_parar(self):
        if self.fila:
            self.para_musica()

    def action_proxima(self):
        if not self.fila:
            return
        if self.virada:  # o próximo é o lado que já está virado para cima
            self.toca_atual()
        elif self.fila.proxima():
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
        if self.fila and not self.virada:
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
        self.notify(tr("random 入 ON") if self.fila.aleatorio else tr("random 切 OFF"), categoria="player")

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
            self.notify(tr("o arquivo desta faixa não existe mais."), severity="warning")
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
            self.w("#pl_titulo").update(tr("nenhuma playlist"))
            return
        self.pl_faixas = [self.faixa_de_arquivo(a) for a in le_m3u(nome)]
        fx = self.pl_faixas
        self.w("#pl_titulo").update(escape(nome))
        faltam = sum(1 for f in fx if f.get("falta"))
        self.w("#pl_meta").update(" · ".join(filter(None, [
            trn("1 faixa", "{n} faixas", len(fx)),
            tempo(sum(f["dur"] for f in fx)) if fx else "",
            trn("1 faixa sem arquivo", "{n} faixas sem arquivo", faltam) if faltam else ""]))
            if fx else tr("playlist vazia: use o + nas faixas de um álbum para adicionar."))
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
            self.notify(tr("o arquivo desta faixa não existe mais."), severity="warning")
            return
        fx = self.tocaveis()
        self.toca(Fila(fx, "playlist", fx.index(escolhida), nome=self.pl_nome))

    def nova_playlist(self):
        def criada(nome):
            self.mostra_playlists(nome)
            self.vai_para(f"pl:{nome}")
        self.pede_nome_playlist(criada)

    def pede_nome_playlist(self, depois, texto=tr("nome:"), valor=""):
        def resp(nome):
            if not nome:
                return
            nome = disco.nome_seguro(nome)
            if nome != valor and (PLAYLISTS / f"{nome}.m3u8").exists():
                self.notify(tr("já existe a playlist {x}.", x=escape(nome)), severity="warning")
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
        self.pede_nome_playlist(feito, tr("nome:"), antigo)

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
                    self.notify(erro_(erro), severity="error")
                    return
                self.notify(tr("{x} foi para a lixeira.", x=escape(nome)))
                if self.pl_nome == nome:
                    self.pl_nome = None
                self.mostra_playlists()
        self.push_screen(Confirma(tr("remover playlist {x}? (não deleta os arquivos fonte)", x=escape(nome)),
                                  tr("remover")), resp)

    def adiciona_album(self, painel):
        if painel.album:
            b = painel.query_one(".b_pl").region
            self.adiciona(painel.album["faixas"], tr("o álbum {x}", x=dado(painel.album['album'])),
                          (b.x, b.y + 1), painel.query_one(".b_pl"))

    def adiciona_faixa(self, lista, k):
        fx = self.faixas_de(lista)
        if k is None or k >= len(fx):
            return
        r = lista.content_region
        x = r.x + (lista.col_mais or 0) - int(lista.scroll_offset.x)
        y = r.y + k - int(lista.scroll_offset.y)
        self.adiciona([fx[k]], dado(fx[k]["titulo"]), (x, y + 1), lista)

    def adiciona(self, faixas, oque, ancora, volta):
        """Abre o menu flutuante de playlists junto de `ancora` (x, y na tela)."""
        if any(not f.get("arq") for f in faixas):
            self.notify(tr("faixas do CD entram em playlists depois de extraídas."), severity="warning")
            return
        nomes = nomes_playlists()
        self._escolha = (faixas, nomes, volta)
        caixa = self.w("#escolha")
        self.w("#escolha_titulo").update(tr("adicionar {x} a:", x=escape(oque)))
        lista = self.w("#escolha_lista", OptionList)
        lista.clear_options()
        lista.add_options([tr("[b]+[/b] nova playlist")] +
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
            self.notify(tr("já estava em {x}.", x=escape(nome)))
        else:
            self.notify(tr("{n} faixas em {x}.", n=len(novas), x=escape(nome)) if len(novas) > 1
                        else tr("Adicionada a {x}.", x=escape(nome)))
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
        erro = disco.plat.ejeta(disco.DEV)
        if erro:
            self.call_from_thread(self.notify, erro_(erro), severity="error")

    def action_cancelar(self):
        if self.proc:
            def resp(sim):
                if sim and self.proc:
                    self.proc.terminate()
            fica = "-r" in self.args_tarefa  # com "Ignorar falhas" o parcial fica para retomar
            self.push_screen(Confirma(tr("você escolheu cancelar; arquivo incompleto fica guardado para retomar, confirma?") if fica
                                      else tr("você escolheu cancelar; arquivo incompleto será apagado, confirma?"),
                                      tr("cancelar tarefa"), tr("continuar")), resp)

    def action_sair(self):
        if self.gravando:
            self.push_screen(Confirma(tr("gravando o lado {x}. o que já foi gravado fica salvo.", x=self.gravando),
                                      tr("parar e sair"), tr("continuar")), lambda sim: sim and self.exit())
            return
        if not self.proc:
            self.exit()
            return

        def resp(sim):
            if sim:
                if self.proc:
                    self.proc.terminate()
                self.exit()
        self.push_screen(Confirma(tr("tarefa em andamento; todo progresso será perdido."), tr("sair"), tr("continuar")),
                         resp)

    def tipo_tarefa(self):
        return tr({"mkv": "conversão", "importa-iso": "importação", "importa-musica": "importação",
                   "finaliza-vinil": "montagem do vinil", "recorta-lado": "corte do silêncio"}.get(
                       self.args_tarefa[:1][0] if self.args_tarefa else "", "gravação"))

    def ocupado(self):
        if self.proc:
            self.notify(tr("espere a tarefa terminar ou cancele com F9."), severity="warning")
        return bool(self.proc)

    # ---------- assistir ----------

    @on(Button.Pressed, "#b_importar_iso")
    @on(Button.Pressed, "#b_importar_iso2")
    def importa_iso(self):
        def recebeu(arq):
            if arq:
                self.inicia(tr("importando {x}", x=Path(arq).name), ["importa-iso", "--", arq])
        self.pede_arquivo(tr("importar ISO ou MKV"), recebeu, tipos=["iso", "mkv"])

    def importa_iso_musica(self):
        """Os FLACs de dentro de uma ISO (disco de dados) vão para o catálogo."""
        def recebeu(arq):
            if arq:
                self.inicia(tr("importando {x}", x=Path(arq).name), ["importa-musica", "--", arq])
        self.pede_arquivo(tr("importar ISO de música"), recebeu, tipos=["iso"])

    def lixeira(self, caminho):
        """Manda para a lixeira (dá para desfazer pelo Arquivos). Devolve o erro, ou None."""
        return disco.plat.lixeira(caminho)

    def pede_selos(self, alb):
        """As fotos dos selos de um vinil do catálogo, um lado por foto: viram a arte que gira no player."""
        pasta = Path(alb["pasta"])
        letras = sorted({m[1] for f in pasta.glob("Lado *.flac") if (m := re.fullmatch(r"Lado ([A-L])\.flac", f.name))}) \
            or ["A", "B"]

        def chegou(fotos):
            if not isinstance(fotos, list):
                return
            self.recorta_selos(alb, dict(zip(letras, fotos)))
        self.fotos_do_disco(tr("selos de {x}", x=dado(alb["album"])), tr("o rótulo do centro, um lado por foto"),
                            chegou, passos=[tr("selo do lado {x}", x=x) for x in letras])

    @work(thread=True, group="selos")
    def recorta_selos(self, alb, selos):
        ev, _ = roda_json("selos", alb["pasta"], *(f"{x}={f}" for x, f in selos.items()))
        self.call_from_thread(self.selos_prontos, alb, ev.get("feitos") or [], len(selos))

    def selos_prontos(self, alb, feitos, n):
        if feitos:
            self.vinil_png.clear()  # o disco que gira é desenhado de novo, com os selos
            self.notify(tr("selos prontos: {x}", x=", ".join(tr("lado {x}", x=x) for x in feitos)))
        if len(feitos) < n:
            self.notify(tr("não deu para achar o selo em todas as fotos: tire de mais perto, com o selo inteiro."),
                        severity="warning")
        if self.np_alb is alb or (self.np_alb and self.np_alb.get("pasta") == alb.get("pasta")):
            self.atualiza_tocando()

    def corta_silencio(self, alb):
        if not alb or not alb.get("faixas") or self.ocupado():
            return
        pasta = str(Path(alb["faixas"][0]["arq"]).parent)

        def vai(sim):
            if sim:
                self.inicia(tr("cortando o silêncio de {x}", x=dado(alb['album'])), ["recorta-lado", pasta])
        self.push_screen(Confirma(tr("cada lado é medido, e sai o silêncio antes de a agulha arranhar o disco e "
                                     "depois da última música. as marcas das músicas acompanham. os arquivos "
                                     "antigos vão para a lixeira."), tr("cortar")), vai)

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
                self.notify(erro_(erro), severity="error")
                return
            pai = pasta.parent  # a pasta do artista, se ficou vazia, vai junto
            try:
                if pai != self.musicas and pai.is_dir() and not any(pai.iterdir()):
                    pai.rmdir()
            except OSError:
                pass
            self.notify(tr("{x} foi para a lixeira.", x=escape(dado(alb['album']))))
            self.le_biblioteca()
        self.push_screen(Confirma(tr("remover {x}? os arquivos vão para a lixeira.", x=escape(dado(alb['album']))), tr("remover")), resp)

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
                self.notify(erro_(erro), severity="error")
                return
            self.notify(tr("{x} foi para a lixeira.", x=escape(arq.name)))
            self.atualiza_origens()
        self.push_screen(Confirma(tr("remover {x}? o arquivo vai para a lixeira.", x=escape(arq.name)), tr("remover")), resp)

    @on(Button.Pressed, "#b_tocar")
    def tocar(self):
        video = self.w("#painel_video", PainelVideo).video
        if not video:
            return
        v = video["arq"]
        self.abre_vlc(v)

    def abre_vlc(self, *arquivo):
        """Abre o DVD (ou um vídeo) no VLC; se não der, mostra o erro do disco."""
        r = subprocess.run([*CMD_DISCO, "tocar-dvd", *arquivo], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, errors="replace")
        if r.returncode:
            erro = (r.stderr.strip().splitlines() or [tr("VLC não abriu.")])[-1]
            erro = erro.removeprefix("Erro: ").removeprefix("erro: ")
            self.notify(erro_(erro), severity="error")
        else:
            self.notify(tr("abrindo no VLC..."))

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
            self.notify(tr("escolha pelo menos uma faixa."), severity="warning")
            return
        args = ["rip-cd", "--faixas", ",".join(map(str, faixas))]
        k = self.w("#c_edicao", Select).value
        if isinstance(k, int) and self.edicoes[k].get("foto"):  # fora do disc ID: o disco não a acha sozinho
            args += ["--edicao-json", json.dumps(self.edicoes[k], ensure_ascii=False)]
        elif isinstance(k, int) and self.edicoes[k]["id"]:
            args += ["--edicao", str(k + 1)]
        for campo in ("artista", "album"):
            v = self.w(f"#c_{campo}").value.strip()
            if v:
                args.append(f"--{campo}={v}")
        if self.w("#c_ejetar").value:
            args.append("-e")
        self.inicia(trn("gravando 1 faixa", "gravando {n} faixas", len(faixas)), args)

    @on(Button.Pressed, "#b_iso")
    def cria_iso(self):
        nome = disco.nome_seguro(self.info.get("rotulo") or "disco")
        args = ["iso"]
        if self.w("#i_resgate").value:
            args.append("-r")
        if self.w("#i_ejetar").value:
            args.append("-e")
        self.inicia(tr("gravando {x}.iso", x=nome), args + ["--", nome])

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
            tr("converte só o título mais longo, com todos os áudios e legendas.") if menor
            else tr("aperte ler títulos para ver o que há no disco."))

    def origem_mkv(self):
        v = self.w("#k_origem", Select).value
        if not isinstance(v, str):
            vazios = ([tr("drive vazio")] if self.info.get("tipo") != "dvd" else []) + \
                ([tr("videoteca vazia")] if not any(self.videos.glob("*.iso")) else [])
            self.notify((("; ".join(vazios) + ".").capitalize() if vazios else tr("escolha uma origem.")),
                        severity="warning")
            return None
        return [] if v == "drive" else ["--", v]

    @on(Button.Pressed, "#b_titulos")
    def le_titulos(self):
        origem = self.origem_mkv()
        if origem is None or self.ocupado():
            return
        self.w("#k_aviso").update(tr("lendo os títulos... uma ISO leva segundos; o disco, até um minuto."))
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
            # o MakeMKV dá os idiomas em inglês: em português, pelo IDIOMAS; nas outras línguas, como vêm
            idi = lambda xs: ", ".join(dict.fromkeys(IDIOMAS.get(x, x) if idiomas.atual() == "pt" else x
                                                     for x in xs)) or tr("nenhuma")
            extra = "  [green]" + tr("filme") + "[/]" if n == maior else ""
            lista.add_option((f"{t['duracao']}  {gb(t['bytes'])}  " + tr("áudio: {x}", x=escape(idi(t['audio'])))
                              + "  " + tr("legendas: {x}", x=escape(idi(t['legendas']))) + extra, int(n), n == maior))
        self.w("#k_aviso").update(trn("{n} título com 10 minutos ou mais. Já vem marcado.",
                                      "{n} títulos com 10 minutos ou mais. O mais longo já vem marcado.", len(tits)))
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
                self.notify(tr("escolha pelo menos um título."), severity="warning")
                return
            args = ["mkv", "-t", ",".join(map(str, tits))]
        self.inicia(tr("convertendo para MKV"), args + origem)

    def inicia(self, nome, args):
        if self.ocupado():
            return
        le_drive = args[0] in ("rip-cd", "iso") or (args[0] == "mkv" and "--" not in args)
        if self.tocando_cd() and le_drive:
            self.para_musica()
            self.notify(tr("CD parado para liberar o drive."))
        self.proc = subprocess.Popen([*CMD_DISCO, *args], env=AMBIENTE, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", start_new_session=True)
        self.args_tarefa = args
        self.refresh_bindings()
        self.trava(True)
        self.w("#tarefa").add_class("ativa")
        self.w("#nome_tarefa").update(f"[b]{escape(nome)}[/]")
        self.w("#resta").update(tr("começando"))
        self.w("#np_mini_tarefa").update("● …")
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
        self.call_from_thread(self.acabou, final or {"ev": "erro", "texto": tr("a tarefa parou de repente")})

    def evento(self, d):
        if d["ev"] == "prog":
            self.w("#p_total", ProgressBar).update(progress=d["frac"] * 100)
            self.w("#np_mini_tarefa").update(f"● {round(d['frac'] * 100)}%")
            tem = d.get("frac_item") is not None
            self.w("#linha_item").display = tem
            if tem:
                self.w("#p_item", ProgressBar).update(progress=d["frac_item"] * 100)
            item = f"  [dim]{escape(msg(d['item']))}[/]" if d["item"] else ""
            self.w("#nome_tarefa").update(f"[b]{escape(self.nome_tarefa)}[/]{item}")
            self.w("#resta").update(f"{d['n']}/{d['de']}" if d.get("de", 0) > 1 else "")
            self.w("#t_total").update(tempo(d["resta"]) if d.get("resta") is not None else "")
            self.w("#t_item").update(tempo(d["resta_item"]) if d.get("resta_item") is not None else "")
        elif d["ev"] == "msg":
            self.w("#log").write(escape(msg(d["texto"])))

    def acabou(self, d):
        self.proc = None
        self.refresh_bindings()
        self.w("#np_mini_tarefa").update("")
        d["texto"] = minuscula(msg(d.get("texto", "")))
        cor, texto = {"fim": ("green", d.get("texto", "")), "cancelado": ("yellow", tr("tarefa cancelada.")),
                      "erro": ("red", tr("erro: {x}", x=d.get('texto', '')))}[d["ev"]]
        self.w("#log").write(f"[b {cor}]{escape(texto)}[/]"
                                     + (f"\n{escape(d['caminho'])}" if d.get("caminho") else ""))
        self.w("#resta").update({"fim": tr("完了 concluído"), "cancelado": tr("中止 cancelado")}.get(d["ev"], tr("エラー erro")))
        self.n_fim = getattr(self, "n_fim", 0) + 1
        self.set_timer(20 if d["ev"] == "erro" else 6, lambda n=self.n_fim: self.esconde_tarefa(n))
        self.w("#t_total").update("")
        self.w("#t_item").update("")
        if d["ev"] == "fim":
            self.w("#p_total", ProgressBar).update(progress=100)
        self.notify(escape(texto), severity={"fim": "information", "cancelado": "warning"}.get(d["ev"], "error"),
                    timeout=10)
        if d["ev"] != "cancelado" and not self.is_headless:  # os testes não enchem a área de avisos
            disco.plat.notifica(self.nome_tarefa, texto)
        if self.args_tarefa[:1] == ["finaliza-vinil"] and d["ev"] == "fim":
            self.fim_vinil(d.get("caminho"))
        if self.args_tarefa[:1] in (["rip-cd"], ["importa-musica"], ["finaliza-vinil"], ["recorta-lado"],
                                    ["retag"]):  # o álbum novo aparece em Álbuns
            if self.args_tarefa[0] in ("importa-musica", "retag") and d.get("caminho"):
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

    # ---------- gravar vinil: um lado de cada vez, pela interface de áudio ----------

    QUALIDADES = [("24-96", 24, 96000, tr("24 bits · 96 kHz")), ("24-48", 24, 48000, tr("24 bits · 48 kHz")),
                  ("16-44", 16, 44100, tr("16 bits · 44,1 kHz (como o CD)"))]

    @work(thread=True, exclusive=True, group="entradas")
    def le_entradas(self):
        ev, _ = roda_json("entradas")
        self.call_from_thread(self.mostra_entradas, ev.get("entradas") or [])

    def mostra_entradas(self, lista):
        self.vin["entradas"] = lista
        if isinstance(self.screen, Radio):
            self.screen.atualiza()
        sel = self.w("#v_entrada", Select)
        antes = self.cfg.get("vinil_entrada")
        sel.set_options([(tr(e["nome"]), e["id"]) for e in lista])
        if lista:
            # a escolhida não está ligada: usa outra (de preferência uma interface de 24 bits) sem
            # esquecer a escolha, que volta quando ela for ligada de novo
            achou = any(e["id"] == antes for e in lista)
            self.vin["provisoria"] = not achou and bool(antes)
            sel.value = antes if achou else max(lista, key=lambda e: max(e["bits"]))["id"]

    @on(Select.Changed, "#v_entrada")
    def troca_entrada(self, e):
        ent = self.entrada_vinil()
        sel = self.w("#v_qualidade", Select)
        if not ent:
            sel.set_options([])
            return
        opcoes = [(nome, k) for k, bits, taxa, nome in self.QUALIDADES if bits in ent["bits"] and taxa in ent["taxas"]]
        sel.set_options(opcoes)
        antes = self.cfg.get("vinil_qualidade", "24-96")
        if opcoes:
            sel.value = antes if any(k == antes for _, k in opcoes) else opcoes[0][1]
        if self.vin.pop("provisoria", False):
            self.notify(tr("a entrada escolhida não está ligada: usando {x}.", x=escape(tr(ent['nome']))), severity="warning")
        else:
            self.cfg["vinil_entrada"] = ent["id"]
            grava_config(self.cfg)
        self.reinicia_medidor()

    @on(Select.Changed, "#v_qualidade")
    def troca_qualidade(self, e):
        if isinstance(e.value, str):
            ent = self.entrada_vinil()
            # numa entrada provisória (a escolhida está desligada), a qualidade salva também fica
            if ent and ent["id"] == self.cfg.get("vinil_entrada"):
                self.cfg["vinil_qualidade"] = e.value
                grava_config(self.cfg)
            self.reinicia_medidor()

    @on(Checkbox.Changed, "#v_subsonico")
    def troca_subsonico(self, e):
        self.reinicia_medidor()

    def entrada_vinil(self):
        v = self.w("#v_entrada", Select).value
        return next((e for e in self.vin["entradas"] if e["id"] == v), None)

    def args_captura(self, saida=None):
        ent = self.entrada_vinil()
        q = self.w("#v_qualidade", Select).value
        _, bits, taxa, _ = next((x for x in self.QUALIDADES if x[0] == q), self.QUALIDADES[0])
        args = ["grava-vinil", f"--entrada={ent['id']}", f"--taxa={taxa}", f"--bits={bits}"]
        args += [] if self.w("#v_subsonico", Checkbox).value else ["--sem-subsonico"]
        if disco.RadioSaida.pode():  # a rádio pode entrar no ar no meio de um lado
            args.append(f"--radio={disco.socket_radio()}")
        return args + ([f"--saida={saida}"] if saida else [])

    def confere_medidor(self):
        """O medidor de nível só fica ligado com a página do vinil à vista (e nunca durante a
        gravação, que mede sozinha): nada fica aberto à toa."""
        if not self.vin["entradas"] and self.w("#paginas").current == "vinil" and not self.vin.get("lendo"):
            self.vin["lendo"] = True
            self.le_entradas()
        no_ar = self.radio.get("fonte") == "vinil"  # a rádio do vinil ouve pelo medidor
        quer = (((self.w("#paginas").current == "vinil" and not self.np_aberto) or no_ar) and not self.gravando
                and not self.vin.get("falhou")  # depois de um erro, só religa quando algo mudar
                and self.entrada_vinil() is not None and isinstance(self.w("#v_qualidade", Select).value, str))
        cap = self.captura
        ligado = cap is not None and cap.poll() is None
        if quer and not ligado:
            self.inicia_captura(self.args_captura())
        elif not quer and ligado and not self.gravando:
            self.para_captura(cap)

    def reinicia_medidor(self):
        self.vin_teste, self.vin_picos = None, []
        self.vin.pop("falhou", None)  # entrada ou qualidade nova: o medidor tenta de novo
        cap = self.captura
        if cap and cap.poll() is None and not self.gravando:
            self.para_captura(cap)  # o confere_medidor liga de novo com as opções novas

    def inicia_captura(self, args, gravacao=False):
        self.captura = subprocess.Popen([*CMD_DISCO, *args], env=AMBIENTE, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        if gravacao:
            self.proc_grav = self.captura
        self.le_captura(self.captura)

    def para_captura(self, proc):
        try:
            proc.stdin.write("para\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    @work(thread=True, group="captura")
    def le_captura(self, proc):
        for linha in proc.stdout:
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            self.call_from_thread(self.evento_captura, proc, d)
        proc.wait()
        self.call_from_thread(self.captura_parou, proc)

    def evento_captura(self, proc, d):
        if d.get("ev") == "nivel":
            self.vin_nivel = d
            if self.gravando:
                self.vin_maximo = max(self.vin_maximo if self.vin_maximo is not None else -99, *d["pico"])
            elif max(d["pico"]) > -45:  # só conta com o disco tocando (não o chiado da entrada)
                # o terceiro pico mais alto: o estalo de um disco gasto é um instante só, a música repete
                self.vin_picos = sorted(self.vin_picos + [max(d["pico"])])[-3:]
                self.vin_teste = self.vin_picos[0]
            if self.w("#paginas").current == "vinil":
                self.mostra_medidor()
        elif d.get("ev") == "gravado" and proc is self.proc_grav:
            lado = self.gravando
            arq = Path(d["arq"])
            if arq.name.endswith(".novo.flac"):  # a regravação terminou: substitui a anterior
                final = arq.with_name(f"lado-{lado}.flac")
                if final.exists() and disco.plat.lixeira(final):
                    final.rename(final.with_name(f"lado-{lado}.antigo-{time.strftime('%H%M%S')}.flac"))
                final.with_name(final.name + ".niveis.json").unlink(missing_ok=True)
                arq.rename(final)
                arq.with_name(arq.name + ".niveis.json").rename(final.with_name(final.name + ".niveis.json"))
                arq = final
            self.vin["gravados"][lado] = {"arq": str(arq), "seg": d["seg"], "clipes": d.get("clipes", 0)}
            aviso = tr("lado {x} gravado: {y}.", x=lado, y=tempo(d['seg']))
            if d.get("sozinho"):
                aviso += tr(" parou sozinho, no tempo máximo de um lado.")
            if d.get("clipes"):
                aviso += trn(" clipou em 1 momento: baixe o ganho e grave de novo.",
                         " clipou em {n} momentos: baixe o ganho e grave de novo.", d['clipes'])
            self.notify(escape(aviso), severity="warning" if d.get("clipes") else "information", timeout=10)
            self.gravando = None
            self.radio_info()
            self.proximo_lado()
        elif d.get("ev") == "erro":
            if proc is not self.proc_grav:
                self.vin["falhou"] = True
            self.notify(tr("erro: {x}", x=escape(minuscula(msg(d.get('texto', ''))))), severity="error", timeout=10)

    def captura_parou(self, proc):
        if proc is self.captura:
            self.captura = None
        if proc is self.proc_grav:
            self.proc_grav = None
            if self.gravando:  # morreu gravando, sem o "gravado"
                self.notify(tr("a gravação do lado {x} parou.", x=self.gravando), severity="error")
                self.gravando = None
                self.radio_info()
        self.vin_nivel = None
        self.atualiza_vinil()

    def mostra_medidor(self):
        med = self.w("#v_medidor")
        d = self.vin_nivel
        larg = max(10, med.size.width - 26)  # o número e o aviso de clipe cabem na linha
        if not d:
            med.update(tr("[dim]medidor desligado[/]"))
            return
        amarelo = self.get_css_variables().get("warning", "yellow")
        agora = time.monotonic()
        linhas = []
        for k, (nome, pico, rms) in enumerate(zip("LR", d["pico"], d["rms"])):
            if pico > -0.1:  # o aviso fica uns segundos: um clipe dura um instante
                self.vin_clipe[k] = agora + 3
            # a escala abre mais espaço perto do topo, como num medidor de verdade: -60 dB no começo,
            # -20 em 44%, -6 em 81%, -3 em 90%
            pos = lambda db: int(larg * min(max((db + 60) / 60, 0), 1) ** 2)
            cheio, media = pos(pico), pos(rms)
            clipou = self.vin_clipe[k] > agora
            zona = pos(-3)  # de -3 dB para cima: a faixa amarela, onde já é alto demais
            celula = lambda i: "█" if i < media else "▒" if i < cheio else "·"

            def trecho(a, b):
                txt = "".join(celula(i) for i in range(a, b))
                cheias = len(txt.rstrip("·"))
                return txt[:cheias], txt[cheias:]
            cor, vazio = trecho(0, zona)
            cor2, vazio2 = trecho(zona, larg)
            barra = cor + (f"[dim]{vazio}[/]" if vazio else "")
            barra += (f"[{amarelo}]{cor2}[/]" if cor2 else "") + (f"[dim {amarelo}]{vazio2}[/]" if vazio2 else "")
            alerta = f" [b {amarelo}]{tr('▲ clipe')}[/]" if clipou else ""
            linhas.append(f"{nome} {barra} {pico:6.1f} dB{alerta}")
        if self.gravando:
            estado = tr("gravando lado {x}[/b]  {y}", x=escape(self.gravando), y=tempo(d['seg'])) if d.get("agulha") \
                else tr("lado {x}: esperando a agulha[/b]", x=escape(self.gravando))
            dica = tr("[b]● {x}   pico máximo {y} dB", x=estado, y=f"{self.vin_maximo:.1f}")
            n = d.get("clipes", 0)
            dica += (f" · [b {amarelo}]" + trn("▲ clipou 1 vez: baixe o ganho e grave o lado de novo",
                                             "▲ clipou {n} vezes: baixe o ganho e grave o lado de novo", n)
                     + "[/]") if n else tr(" · sem clipe")
        else:
            dica = self.veredito_nivel()
        med.update("\n".join(linhas + [dica]))

    def veredito_nivel(self):
        """O teste do ganho: com o disco tocando sem gravar, o pico mais alto até agora diz se
        o ganho da interface está bom (perto de -6 dB) antes de gravar."""
        t = self.vin_teste
        if t is None:
            return tr("[dim]antes de gravar, toque a parte mais forte do disco e acerte o ganho na interface[/]")
        if t > -1:
            amarelo = self.get_css_variables().get("warning", "yellow")
            nota = f"[b {amarelo}]{tr('▲ alto demais: baixe o ganho e toque de novo')}[/]"
        elif t > -3:
            nota = tr("no limite: baixe um pouco o ganho")
        elif t >= -10:
            nota = tr("[b]bom[/b]: pode gravar")
        else:
            nota = tr("baixo: pode subir o ganho")
        return tr("[dim]teste sem gravar[/]  pico máximo {x} dB · {y}", x=f"{t:.1f}", y=nota)

    @on(Button.Pressed, "#v_zera")
    def zera_teste(self):
        self.vin_teste, self.vin_picos = None, []
        if self.vin.pop("falhou", None):  # o medidor tinha parado num erro: tenta de novo
            self.confere_medidor()
        if self.vin_nivel:
            self.mostra_medidor()

    def letras_vinil(self):
        return [chr(ord("A") + k) for k in range(self.w("#v_nlados", Select).value or 2)]

    @on(Select.Changed, "#v_nlados")
    def troca_nlados(self, e):
        self.proximo_lado()

    @on(Select.Changed, "#v_lado")
    def troca_lado(self, e):
        self.atualiza_vinil()

    def proximo_lado(self):
        """O próximo lado a gravar: o primeiro que ainda falta (ou o último, se já foram todos)."""
        letras = self.letras_vinil()
        sel = self.w("#v_lado", Select)
        sel.set_options([(tr("lado {x}", x=x) + ("  ✓" if x in self.vin["gravados"] else ""), x) for x in letras])
        sel.value = next((x for x in letras if x not in self.vin["gravados"]), letras[-1])
        self.atualiza_vinil()

    def atualiza_vinil(self):
        letras, grav = self.letras_vinil(), self.vin["gravados"]
        partes = []
        for x in letras:
            if x == self.gravando:
                partes.append(f"[b]{x} ●[/b]")
            elif x in grav:
                partes.append(f"[b]{x}[/b] {tempo(grav[x]['seg'])}" + (" [b]![/b]" if grav[x]["clipes"] else ""))
            else:
                partes.append(f"[dim]{x} —[/]")
        self.w("#v_lados").update(tr("lados:  {x}", x="   ".join(partes)))
        lado = self.w("#v_lado", Select).value
        gravar = self.w("#v_gravar", Button)
        gravar.label = (tr("● gravar lado {x} de novo", x=lado) if lado in grav else tr("● gravar lado {x}", x=lado)) \
            if isinstance(lado, str) else tr("● gravar")
        gravar.disabled = bool(self.gravando) or self.entrada_vinil() is None or not isinstance(lado, str)
        self.w("#v_parar").disabled = not self.gravando
        self.w("#v_concluir").disabled = bool(self.gravando) or not grav or bool(self.proc)
        self.w("#v_descartar").disabled = bool(self.gravando) or not grav
        for w in ("#v_entrada", "#v_qualidade", "#v_subsonico", "#v_nlados", "#v_lado"):
            self.w(w).disabled = bool(self.gravando)
        self.w("#v_zera").disabled = bool(self.gravando)
        self.w("#v_foto").disabled = self.lendo_foto
        self.mostra_faixas_vinil()

    @on(Button.Pressed, "#v_gravar")
    def pede_gravar(self):
        self.grava_lado()  # o teste de nível é só uma dica no medidor: nunca impede de gravar

    def grava_lado(self):
        lado = self.w("#v_lado", Select).value
        if self.gravando or not isinstance(lado, str) or self.entrada_vinil() is None:
            return
        if not self.vin["sessao"]:
            self.vin["sessao"] = str(disco.DADOS / "vinil" / time.strftime("%Y%m%d-%H%M%S"))
            Path(self.vin["sessao"]).mkdir(parents=True, exist_ok=True)
        self.gravando, self.vin_maximo = lado, None
        self.atualiza_vinil()
        self.radio_info()
        # regravando: a versão anterior fica até a nova terminar (e então vai para a lixeira)
        nome = f"lado-{lado}.novo.flac" if lado in self.vin["gravados"] else f"lado-{lado}.flac"
        self.comeca_gravacao(self.args_captura(str(Path(self.vin["sessao"]) / nome)))

    @work(thread=True, exclusive=True, group="gravacao")
    def comeca_gravacao(self, args):
        cap = self.captura
        if cap and cap.poll() is None:  # o medidor solta a entrada antes de a gravação abrir
            self.para_captura(cap)
            try:
                cap.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cap.kill()
        self.call_from_thread(self.inicia_captura, args, True)

    @on(Button.Pressed, "#v_parar")
    def para_lado(self):
        if self.gravando and self.captura:
            self.w("#v_parar").disabled = True
            self.para_captura(self.captura)

    @on(Button.Pressed, "#v_descartar")
    def descarta_vinil(self):
        """Joga fora a gravação inteira (todos os lados), pela lixeira: dá para desfazer."""
        def resp(sim):
            if not sim:
                return
            if self.vin["sessao"] and Path(self.vin["sessao"]).exists():
                erro = disco.plat.lixeira(self.vin["sessao"])
                if erro:
                    self.notify(tr("erro: {x}. nada foi apagado.", x=escape(minuscula(erro))), severity="error")
                    return
            self.vin.update(sessao=None, gravados={}, selos={})
            self.proximo_lado()
            self.notify(tr("a gravação foi para a lixeira."))
        lados = [x for x in self.letras_vinil() if x in self.vin["gravados"]]
        nomes = tr(" e ").join(", ".join(lados).rsplit(", ", 1))
        self.push_screen(Confirma(trn("jogar fora a gravação inteira (o lado {x})? vai para a lixeira. para gravar só um lado de novo, "
                                      "escolha o lado e toque em gravar.",
                                      "jogar fora a gravação inteira (os lados {x})? vai para a lixeira. para gravar só um lado de novo, "
                                      "escolha o lado e toque em gravar.", len(lados), x=nomes), tr("descartar tudo")), resp)

    # --- a ficha: pela foto (capa, contracapa ou selo) ou à mão ---

    @on(Button.Pressed, "#b_cd_foto")
    def foto_cd(self):
        if self.info.get("tipo") != "cd":
            self.notify(tr("coloque o CD no drive para buscar pela foto."), severity="warning")
            return
        self.pede_fotos()

    @on(Button.Pressed, "#v_foto")
    def foto_vinil(self):
        self.fotos_do_disco(tr("buscar o vinil"), tr("primeiro os selos (o rótulo do centro), um lado por foto"),
                            self.busca_foto_vinil, passos=[tr("selo do lado {x}", x=x) for x in self.letras_vinil()])

    def busca_foto_vinil(self, fotos):
        if not fotos or self.lendo_foto:
            return
        if isinstance(fotos, list):  # as primeiras são os selos, na ordem dos lados: giram no player
            letras = self.letras_vinil()
            self.vin["selos"] = dict(zip(letras, fotos))
            # o modelo lê até 3 fotos: os selos do primeiro disco e a capa, se veio (os outros selos
            # só giram no player)
            fotos = (fotos[:2] + fotos[len(letras):])[:disco.MAX_FOTOS]
        busca = self.args_busca(fotos)
        if busca is None:
            return
        self.lendo_foto = True
        self.atualiza_vinil()
        self.notify(tr("procurando no MusicBrainz, no Discogs e na Wikipédia…") if isinstance(fotos, dict)
                    else tr("lendo a foto e procurando no MusicBrainz, no Discogs e na Wikipédia…"), categoria="busca")
        self.le_foto_vinil(busca)

    @work(thread=True, group="foto")
    def le_foto_vinil(self, fotos):
        with self.trava_mb:
            ev, erro = roda_json("foto", "--vinil", *fotos)
        self.call_from_thread(self.foto_vinil_chegou, ev, erro)

    def foto_vinil_chegou(self, ev, erro):
        self.lendo_foto = False
        self.atualiza_vinil()
        if not ev:
            self.notify(erro_(erro), severity="error", timeout=10)
            return
        self.vin["edicoes"] = ev["edicoes"]
        sel = self.w("#v_edicao", Select)
        sel.set_options([(" ".join(f"{x['artista']} - {x['album']} {x['data']} {x.get('pais', '')}".split())
                          + f" · {ORIGEM_EDICAO.get(x['foto'], x['foto'])}"
                          + "".join(f" + {o}" for o in x.get("completada") or []), k)
                         for k, x in enumerate(self.vin["edicoes"])])
        self.w("#v_linha_edicao").display = True
        sel.value = 0
        conta = {}
        for x in self.vin["edicoes"]:
            if x["foto"] not in ("lida", "digitada"):
                conta[x["foto"]] = conta.get(x["foto"], 0) + 1
        achadas = ", ".join(tr("{n} no {x}", n=n, x=ORIGEM_EDICAO[o]) if o != "wikipedia" else tr("{n} na Wikipédia", n=n)
                            for o, n in conta.items())
        total = sum(conta.values())
        digitada = any(x["foto"] == "digitada" for x in self.vin["edicoes"])
        self.notify(trn("1 edição em vinil: {x}.", "{n} edições em vinil: {x}.", total, x=achadas) if total else
                    tr("nenhuma edição achada: a ficha ficou com o que você digitou.") if digitada else
                    tr("nenhuma edição achada: a ficha ficou com o que a foto mostra."), timeout=8)

    @on(Select.Changed, "#v_edicao")
    def troca_edicao_vinil(self, e):
        if not isinstance(e.value, int) or e.value >= len(self.vin["edicoes"]):
            return
        x = self.vin["edicoes"][e.value]
        self.w("#v_artista").value, self.w("#v_album").value = x["artista"], x["album"]
        self.w("#v_ano").value = x["data"][:4]
        n = len(x["lados"]) if x.get("lados") else 2 * len(x.get("discos") or [None])
        n = min(max(n + n % 2, 2), 8)  # lados em pares: um disco tem dois
        if n != self.w("#v_nlados", Select).value:
            self.w("#v_nlados", Select).value = n
        self.atualiza_vinil()
        if self.radio.get("fonte") == "vinil":
            self.radio_info()

    def edicao_vinil(self):
        k = self.w("#v_edicao", Select).value
        return self.vin["edicoes"][k] if isinstance(k, int) and k < len(self.vin["edicoes"]) else None

    def faixas_por_lado(self, ed):
        """{letra: [{pos, titulo, artista, dur}]}. Sem as letras na ficha, cada disco se divide
        entre os seus dois lados pela duração gravada do primeiro (ou ao meio, antes de gravar)."""
        if not ed:
            return {}
        if ed.get("lados"):
            return ed["lados"]
        letras, saida = self.letras_vinil(), {}
        for k, fx in enumerate(ed.get("discos") or []):
            if 2 * k >= len(letras):
                break
            l1, l2 = letras[2 * k], letras[2 * k + 1] if 2 * k + 1 < len(letras) else None
            corte = (len(fx) + 1) // 2
            gravado = self.vin["gravados"].get(l1, {}).get("seg")
            if gravado and all(f.get("dur") for f in fx):
                soma, melhor = 0, None
                for i in range(1, len(fx)):
                    soma += fx[i - 1]["dur"]
                    erro = abs(soma - gravado)
                    if melhor is None or erro < melhor[0]:
                        melhor = (erro, i)
                corte = melhor[1] if melhor else corte
            for letra, parte in ((l1, fx[:corte]), (l2, fx[corte:])):
                if letra:
                    saida[letra] = [{**f, "pos": f.get("pos") or f"{letra}{j + 1}"} for j, f in enumerate(parte)]
        return saida

    def mostra_faixas_vinil(self):
        lados = self.faixas_por_lado(self.edicao_vinil())
        if not lados:
            self.w("#v_faixas").update("")
            return
        linhas = []
        for letra, fx in lados.items():
            linhas.append(tr("[b]lado {x}[/b]  {y}", x=escape(letra), y="  ·  ".join(escape(f["titulo"]) for f in fx)))
        self.w("#v_faixas").update("\n".join(linhas))

    @on(Button.Pressed, "#v_concluir")
    def conclui_vinil(self):
        grav = self.vin["gravados"]
        if not grav or self.gravando or self.ocupado():
            return
        ed = self.edicao_vinil() or {}
        lados = self.faixas_por_lado(ed)
        letras = [x for x in self.letras_vinil() if x in grav]
        ficha = {"artista": self.w("#v_artista").value.strip() or "Artista desconhecido",
                 "album": self.w("#v_album").value.strip() or "Disco sem nome",
                 "ano": self.w("#v_ano").value.strip(), "mbid": ed.get("id"), "selo": ed.get("selo", ""),
                 "catalogo": ed.get("catalogo", ""), "cortar": True, "creditos": ed.get("creditos"),
                 "fonte": ed.get("fonte") or ed.get("url"), "capa_url": ed.get("capa_url"),
                 "selos": {x: f for x, f in (self.vin.get("selos") or {}).items() if x in letras},
                 "lados": [{"lado": x, "arq": grav[x]["arq"], "faixas": lados.get(x, [])} for x in letras]}
        faltam = [x for x in self.letras_vinil() if x not in grav]
        arq = Path(self.vin["sessao"]) / "ficha.json"
        arq.write_text(json.dumps(ficha, ensure_ascii=False))

        def vai(sim=True):
            if sim:
                self.inicia(tr("montando {x}", x=dado(ficha['album'])), ["finaliza-vinil", str(arq)])
                self.atualiza_vinil()
        if faltam:
            self.push_screen(Confirma(trn("falta o lado {x}. concluir assim mesmo?", "faltam os lados {x}. concluir assim mesmo?",
                                          len(faltam), x=', '.join(faltam)), tr("concluir")), vai)
        else:
            vai()

    def fim_vinil(self, caminho):
        """O álbum foi para o catálogo: a gravação bruta da sessão pode sair."""
        if self.vin["sessao"]:
            shutil.rmtree(self.vin["sessao"], ignore_errors=True)
        self.vin.update(sessao=None, gravados={}, edicoes=[], selos={})
        self.w("#v_edicao", Select).set_options([])
        self.w("#v_linha_edicao").display = False
        for c in ("#v_artista", "#v_album", "#v_ano"):
            self.w(c).value = ""
        self.importado = caminho
        self.proximo_lado()

    # ---------- programas ----------

    @on(Button.Pressed, "#b_deps")
    @work(thread=True, group="deps", exclusive=True)
    def le_deps(self):
        ev, erro = roda_json("deps")
        sem = {"VLC": tr("DVDs não abrem"), "MakeMKV": tr("sem MKV sem perda"), "HandBrake": tr("sem MKV menor"),
               "ddrescue": tr("sem “Ignorar falhas” na ISO")}
        linhas = [f"[green]✔[/] [b]{i['nome'].ljust(10)}[/] {tr(i['para'])}" if i["ok"] else
                  f"[yellow]⚠[/] [b]{i['nome'].ljust(10)}[/] " + tr("não instalado: {x}", x=sem.get(i['nome'], tr(i['para'])))
                  for i in ev.get("itens", [])]
        self.call_from_thread(self.w("#d_lista").update, "\n".join(linhas) or erro_(erro))


if __name__ == "__main__":
    app = Discos()
    app.run()
    if app.reiniciar:  # no mesmo terminal e na mesma janela
        os.environ["ROKUON_REINICIO"] = "1"
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
