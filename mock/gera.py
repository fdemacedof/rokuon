#!/usr/bin/env python3
"""Gera a caixa de areia (.sandbox/) com dados falsos para testar a interface do ROKUON:
álbuns de CD (gravados 主, importados, coletânea, sem dados, títulos longos e japoneses),
vinis (2 e 4 lados, com as músicas marcadas no CUESHEET), vídeos (ISO e MKV, com e sem capa),
playlists, fichas técnicas, CDs para o drive falso, o vinil que a "interface USB" toca e as
fotos para a busca por foto.

Tudo é sintético: o áudio são tons, as capas são formas desenhadas aqui e os nomes são
inventados. Nada de terceiros.

    python3 mock/gera.py            # cria o que falta
    python3 mock/gera.py --limpa    # apaga a .sandbox e cria de novo
"""
import array
import importlib.machinery
import importlib.util
import json
import math
import random
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SB = RAIZ / ".sandbox"
TAXA = 44100
random.seed(7)

sys.path.insert(0, str(RAIZ))
_spec = importlib.util.spec_from_loader("disco", importlib.machinery.SourceFileLoader("disco", str(RAIZ / "disco")))
disco = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(disco)


# ---------- áudio ----------

NOTAS = {"C": 261.63, "D": 293.66, "E": 329.63, "F": 349.23, "G": 392.0, "A": 440.0, "B": 493.88}


def padrao(semente, compasso=2.0, vol=0.22):
    """Um compasso de arpejo (estéreo, 16 bits), diferente para cada música."""
    rnd = random.Random(semente)
    escala = list(NOTAS.values())
    base = [rnd.choice(escala) * rnd.choice((0.5, 1, 1)) for _ in range(8)]
    n = int(TAXA * compasso)
    passo = n // len(base)
    amostras = array.array("h", bytes(4 * n))
    for k, f in enumerate(base):
        for i in range(passo):
            t = i / TAXA
            env = min(1.0, i / 400) * math.exp(-3.2 * t)
            v = vol * env * (math.sin(2 * math.pi * f * t) + 0.35 * math.sin(4 * math.pi * f * t))
            amostras[2 * (k * passo + i)] = int(32767 * v)
            amostras[2 * (k * passo + i) + 1] = int(32767 * v * 0.9)
    return amostras.tobytes()


def silencio(seg, chiado=False):
    n = int(TAXA * seg)
    a = array.array("h", bytes(4 * n))
    if chiado:  # o chiado e os estalos do vinil entre as músicas
        rnd = random.Random(int(seg * 1000))
        for i in range(0, 2 * n, 2):
            v = int(rnd.gauss(0, 60))
            if rnd.random() < 0.0004:
                v = rnd.choice((-1, 1)) * rnd.randint(3000, 9000)
            a[i], a[i + 1] = v, v
    return a.tobytes()


def musica(semente, seg):
    p = padrao(semente)
    vezes = max(1, round(seg / 2.0))
    return p * vezes


def escreve_flac(pcm, destino, tags):
    """PCM estéreo de 16 bits -> FLAC, com as tags (troca_tags do próprio disco)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    wav = destino.with_suffix(".wav")
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(pcm)
    Gst = disco.inicia_gst()
    p = Gst.parse_launch("filesrc name=src ! wavparse ! audioconvert ! flacenc ! filesink name=dst")
    p.get_by_name("src").set_property("location", str(wav))
    p.get_by_name("dst").set_property("location", str(destino))
    p.set_state(Gst.State.PLAYING)
    m = p.get_bus().timed_pop_filtered(Gst.CLOCK_TIME_NONE, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    p.set_state(Gst.State.NULL)
    wav.unlink()
    if m.type == Gst.MessageType.ERROR:
        raise SystemExit(f"erro ao gravar {destino}: {m.parse_error()[0].message}")
    disco.troca_tags(destino, {k: str(v) for k, v in tags.items() if v not in (None, "")})


def niveis(pcm):
    """rms e pico em dB a cada 0,1 s (como o medidor do disco)."""
    a = array.array("h")
    a.frombytes(pcm)
    passo = int(TAXA * disco.PASSO_NIVEL) * 2
    rms, pico = [], []
    for i in range(0, len(a), passo):
        janela = a[i:i + passo:8]
        if not janela:
            break
        q = math.sqrt(sum(x * x for x in janela) / len(janela)) / 32768
        m = max(abs(x) for x in janela) / 32768
        rms.append(round(20 * math.log10(max(q, 1e-5)), 1))
        pico.append(round(20 * math.log10(max(m, 1e-5)), 1))
    return rms, pico


# ---------- capas ----------

def capa(destino, titulo, sub, cores, forma="circulos", lado=600):
    from PIL import Image, ImageDraw, ImageFont
    destino.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (lado, lado), cores[0])
    d = ImageDraw.Draw(img)
    rnd = random.Random(titulo)
    if forma == "circulos":
        for _ in range(9):
            r = rnd.randint(40, 220)
            x, y = rnd.randint(0, lado), rnd.randint(0, lado)
            d.ellipse((x - r, y - r, x + r, y + r), outline=rnd.choice(cores[1:]), width=rnd.randint(4, 18))
    elif forma == "listras":
        for k in range(0, lado, 30):
            d.rectangle((0, k, lado, k + 14), fill=cores[1 + (k // 30) % (len(cores) - 1)])
    else:  # blocos
        for _ in range(14):
            x, y = rnd.randint(0, lado - 80), rnd.randint(0, lado - 80)
            d.rectangle((x, y, x + rnd.randint(40, 200), y + rnd.randint(40, 200)), fill=rnd.choice(cores[1:]))
    fonte = None
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"):
        if Path(f).exists():
            fonte, menor = ImageFont.truetype(f, 34), ImageFont.truetype(f, 22)
            break
    if fonte is None:
        fonte = menor = ImageFont.load_default()
    d.rectangle((0, lado - 120, lado, lado), fill=(0, 0, 0))
    d.text((24, lado - 108), titulo[:30], font=fonte, fill=(240, 240, 240))
    d.text((24, lado - 56), sub[:44], font=menor, fill=(190, 190, 190))
    img.save(destino, quality=88)


# ---------- o que vai na caixa de areia ----------

MUSICA, VIDEOS, DADOS, MOCK = SB / "Musica", SB / "Videos", SB / "data" / "rokuon", SB / "mock"

CDS_BIBLIOTECA = [
    # (artista, álbum, ano, faixas [(título, artista, compositor, seg)], extras)
    ("Quarteto Maré Alta", "Cartografia do Vento", 1998,
     [("Abertura em Ré", "", "Lia Moreno", 34), ("Rosa dos Ventos", "", "Lia Moreno, Tiago Brás", 41),
      ("Ladeira", "", "Tiago Brás", 28), ("Noturno de Cais", "", "Lia Moreno", 45),
      ("Baião Torto", "", "Duda Saraiva", 30), ("Maré Vazante", "", "Lia Moreno", 38),
      ("Ciranda Breve", "", "Duda Saraiva", 22), ("Coda", "", "Tiago Brás", 26)],
     {"gravado": True, "discid": "MockMareAlta0000000000000000-", "selo": "Selo Imaginário",
      "catalogo": "SI-0042", "capa": ("circulos", ["#14324a", "#f2c14e", "#f78154", "#4d9078"])}),
    ("Vários", "Coletânea Noturna", 2003,
     [("Luz de Poste", "Clara Nunez Silva", "", 32), ("Último Ônibus", "Os Insones", "", 27),
      ("Café às Três", "Banda Lâmpada", "", 36), ("Telhado", "Mira & Os Gatos", "", 29),
      ("Madrugada Azul", "Clara Nunez Silva & Os Insones", "", 40)],
     {"capa": ("blocos", ["#0b0c10", "#45a29e", "#66fcf1", "#c5c6c7"])}),
    ("Artista desconhecido", "CD 1a2b3c4d", "",
     [("Faixa 1", "", "", 25), ("Faixa 2", "", "", 31), ("Faixa 3", "", "", 22), ("Faixa 4", "", "", 35)],
     {"gravado": True, "discid": "MockDesconhecido0000000000000-"}),
    ("架空楽団", "夜明けのサウンドトラック 25周年記念スペシャルエディション", 2011,
     [("序曲", "", "山田 架空", 30), ("風の通り道", "", "山田 架空", 33), ("夜明け", "", "山田 架空", 37)],
     {"capa": ("listras", ["#1d1d1d", "#e63946", "#f1faee", "#a8dadc"]), "texto": "Yoake no Soundtrack"}),
    ("Luiza Prado Trio", "Um Álbum com um Título Comprido Demais para Caber no Cartão da Lista", 2016,
     [(f"Estudo nº {k} para Piano, Contrabaixo e Bateria em Compasso Irregular", "", "Luiza Prado", 20 + k)
      for k in range(1, 13)],
     {"capa": ("circulos", ["#2b2d42", "#8d99ae", "#edf2f4", "#ef233c"]), "selo": "Discos do Quintal"}),
]

VINIS_BIBLIOTECA = [
    # (artista, álbum, ano, {lado: [(pos, título, seg)]}, extras)
    ("Banda Sinfônica Ventania", "Frevos de Laboratório", 1979,
     {"A": [("A1", "Frevo do Osciloscópio", 30), ("A2", "Passo Quântico", 26), ("A3", "Marcha da Resistência", 34),
            ("A4", "Ventania", 28)],
      "B": [("B1", "Frevo de Bloco Imaginário", 32), ("B2", "Capacitor", 24), ("B3", "Último Dia de Carnaval", 38)]},
     {"selo": "Selo Imaginário", "catalogo": "SI-79001",
      "capa": ("listras", ["#ffbe0b", "#fb5607", "#ff006e", "#8338ec", "#3a86ff"])}),
    ("Coletivo Fio Terra", "Antologia em Quatro Lados", 1985,
     {"A": [("A1", "Fio Terra", 26), ("A2", "Curto-Circuito", 22)],
      "B": [("B1", "Neutro", 28), ("B2", "Fase", 24)],
      "C": [("C1", "Disjuntor", 30)],
      "D": [("D1", "Aterramento", 25), ("D2", "Volts", 21), ("D3", "Fim de Linha", 27)]},
     {}),  # sem capa: o player mostra o selo vazio
]

CDS_DRIVE = {
    # o CD que já está na biblioteca (mesmo disc ID): usa a capa do álbum
    "gravado": {"de": 0},
    # um CD novo, com duas edições para escolher
    "novo": {"artista": "Orquestra de Bolso", "album": "Miniaturas", "discid": "MockMiniaturas000000000000000-",
             "faixas": [("Prelúdio de Bolso", 24), ("Valsa Mínima", 31), ("Scherzo Portátil", 27),
                        ("Noturno Compacto", 35), ("Final Dobrável", 29)],
             "edicoes": [("2001", "BR"), ("2003", "PT")]},
    # um CD que o "MusicBrainz" não conhece: botões de busca por foto e dados à mão
    "desconhecido": {"discid": "MockSemDados00000000000000000-",
                     "faixas": [("", 28), ("", 33), ("", 25), ("", 30)]},
}

VINIL_GRAVACAO = {  # o disco que a "interface USB" toca: o que a busca por foto acha
    "artista": "Sexteto Fictício", "album": "Ao Vivo no Clube", "ano": "1976",
    "lados": {"A": [("A1", "Abertura no Clube", 28), ("A2", "Samba do Microfone", 32),
                    ("A3", "Balada da Mesa 7", 36), ("A4", "Intervalo", 18)],
              "B": [("B1", "Choro do Garçom", 30), ("B2", "Pedido Especial", 26), ("B3", "Saideira", 34)]},
}


def album_cd(art, alb, ano, faixas, ex):
    pasta = MUSICA / disco.nome_seguro(art) / (disco.nome_seguro(alb) + (f" ({ano})" if ano else ""))
    if len(list(pasta.glob("*.flac"))) == len(faixas):
        return pasta
    print("  álbum:", art, "-", alb)
    for n, (tit, fart, comp, seg) in enumerate(faixas, 1):
        tags = {"TITLE": tit, "ARTIST": fart or art, "ALBUMARTIST": art, "ALBUM": alb, "DATE": ano,
                "TRACKNUMBER": n, "TRACKTOTAL": len(faixas), "DISCNUMBER": 1, "COMPOSER": comp,
                "LABEL": ex.get("selo"), "CATALOGNUMBER": ex.get("catalogo")}
        if ex.get("gravado"):
            tags.update({"ENCODED-BY": "ROKUON", "DISCID": ex["discid"][:8], "MUSICBRAINZ_DISCID": ex["discid"]})
        escreve_flac(musica(f"{alb}{n}", seg), pasta / f"{n:02d} - {disco.nome_seguro(tit)}.flac", tags)
    if ex.get("capa"):
        forma, cores = ex["capa"]
        capa(pasta / "cover.jpg", ex.get("texto") or alb, ex.get("texto") and str(ano) or f"{art} · {ano}", cores, forma)
    return pasta


def lado_pcm(musicas, semente):
    """Um lado de vinil: a descida da agulha, as músicas com pausas de chiado e o sulco final."""
    pcm, marcas, t = silencio(3.0, True), [], 3.0
    for k, (pos, tit, seg) in enumerate(musicas):
        if k:
            pcm += silencio(2.5, True)
            t += 2.5
        trecho = musica(f"{semente}{pos}", seg)
        marcas.append({"pos": pos, "titulo": tit, "artista": "", "t": t})
        pcm += trecho
        t += len(trecho) / (4 * TAXA)
    pcm += silencio(4.0, True)
    return pcm, marcas


def album_vinil(art, alb, ano, lados, ex):
    pasta = MUSICA / disco.nome_seguro(art) / (disco.nome_seguro(alb) + f" ({ano})")
    if all((pasta / f"Lado {x}.flac.niveis.json").exists() for x in lados):
        return pasta
    print("  vinil:", art, "-", alb)
    for k, (letra, musicas) in enumerate(lados.items(), 1):
        pcm, marcas = lado_pcm(musicas, alb)
        arq = pasta / f"Lado {letra}.flac"
        escreve_flac(pcm, arq, {
            "TITLE": f"Lado {letra}", "ARTIST": art, "ALBUMARTIST": art, "ALBUM": alb, "DATE": ano,
            "TRACKNUMBER": k, "TRACKTOTAL": len(lados), "DISCNUMBER": (k + 1) // 2,
            "DISCTOTAL": (len(lados) + 1) // 2, "LADO": letra, "MEDIA": "Vinyl", "ENCODED-BY": "ROKUON",
            "LABEL": ex.get("selo"), "CATALOGNUMBER": ex.get("catalogo"),
            "CUESHEET": disco.cue_lado(arq.name, art, alb, marcas)})
        rms, pico = niveis(pcm)
        Path(str(arq) + ".niveis.json").write_text(json.dumps({"passo": disco.PASSO_NIVEL, "rms": rms, "pico": pico}))
    if ex.get("capa"):
        forma, cores = ex["capa"]
        capa(pasta / "cover.jpg", alb, f"{art} · {ano}", cores, forma)
    return pasta


def cds_do_drive(biblioteca):
    for nome, d in CDS_DRIVE.items():
        pasta = MOCK / "cds" / nome
        if (pasta / "cd.json").exists():
            continue
        print("  CD do drive:", nome)
        pasta.mkdir(parents=True, exist_ok=True)
        if "de" in d:  # o mesmo disco de um álbum da biblioteca
            art, alb, ano, faixas, ex = CDS_BIBLIOTECA[d["de"]]
            orig = biblioteca[d["de"]]
            durs = {}
            for n, f in enumerate(sorted(orig.glob("*.flac")), 1):
                shutil.copyfile(f, pasta / f"{n:02d}.flac")
                durs[n] = round(disco.abre_flac(f)[1], 2)
            edicoes = [{"id": None, "artista": art, "album": alb, "data": str(ano), "pais": "BR", "disco": 1,
                        "discos": 1, "faixas": {n: (t, fa) for n, (t, fa, _, _) in enumerate(faixas, 1)}}]
            discid = ex["discid"]
        else:
            durs, edicoes, discid = {}, [], d["discid"]
            for n, (tit, seg) in enumerate(d["faixas"], 1):
                escreve_flac(musica(f"{nome}{n}", seg), pasta / f"{n:02d}.flac",
                             {"TITLE": tit or f"Faixa {n}", "TRACKNUMBER": n})
                durs[n] = round(disco.abre_flac(pasta / f"{n:02d}.flac")[1], 2)
            for data, pais in d.get("edicoes", []):
                edicoes.append({"id": None, "artista": d["artista"], "album": d["album"], "data": data, "pais": pais,
                                "disco": 1, "discos": 1,
                                "faixas": {n: (t, "") for n, (t, _) in enumerate(d["faixas"], 1)}})
            if not edicoes:  # como o disco faz quando o MusicBrainz não conhece o CD
                edicoes = [{"id": None, "artista": "Artista desconhecido", "album": f"CD {discid[:8]}", "data": "",
                            "disco": 1, "discos": 1, "faixas": {n: (f"Faixa {n}", "") for n in durs}}]
        (pasta / "cd.json").write_text(json.dumps(
            {"duracoes": durs, "edicoes": edicoes, "discid": discid, "toc": None}, ensure_ascii=False, indent=1))


def vinil_da_interface():
    pasta = MOCK / "vinil"
    if (pasta / "lados.json").exists():
        return
    print("  vinil da interface USB:", VINIL_GRAVACAO["album"])
    pasta.mkdir(parents=True, exist_ok=True)
    lados = {}
    for letra, musicas in VINIL_GRAVACAO["lados"].items():
        pcm, marcas = lado_pcm(musicas, VINIL_GRAVACAO["album"])
        escreve_flac(pcm, pasta / f"lado-{letra}.flac", {})
        rms, pico = niveis(pcm)
        lados[letra] = {"arq": str(pasta / f"lado-{letra}.flac"), "rms": rms, "pico": pico,
                        "seg": round(len(pcm) / (4 * TAXA), 1)}
    (pasta / "lados.json").write_text(json.dumps(lados))


def fotos():
    pasta = MOCK / "fotos"
    if pasta.exists():
        return
    print("  fotos para a busca por foto")
    capa(pasta / "capa.jpg", VINIL_GRAVACAO["album"], VINIL_GRAVACAO["artista"], ["#3d405b", "#e07a5f", "#f2cc8f", "#81b29a"])
    capa(pasta / "contracapa.jpg", "Lado A · Lado B", "músicas e créditos", ["#f4f1de", "#3d405b", "#81b29a"], "listras")
    capa(pasta / "cd-encarte.jpg", "Miniaturas?", "encarte do CD sem dados", ["#264653", "#2a9d8f", "#e9c46a"], "blocos")


def videos():
    VIDEOS.mkdir(parents=True, exist_ok=True)
    gravados = []
    lista = [("A Casa do Farol (1987).mkv", "circulos", True), ("Expedição Polar 2004.iso", "blocos", True),
             ("RELATORIO_ANUAL.iso", None, False), ("Curta Experimental (2019).mkv", "listras", False)]
    for nome, forma, gravado in lista:
        arq = VIDEOS / nome
        if arq.exists():
            continue
        print("  vídeo:", nome)
        if arq.suffix == ".iso":
            tmp = SB / "tmp-iso"
            tmp.mkdir(parents=True, exist_ok=True)
            (tmp / "LEIAME.TXT").write_text("ISO de teste do ROKUON (mock).\n")
            rot = disco.nome_seguro(arq.stem).upper().replace(" ", "_")[:32]
            r = subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-V", rot, "-o", str(arq), str(tmp)],
                               capture_output=True)
            shutil.rmtree(tmp, ignore_errors=True)
            if r.returncode:
                arq.write_bytes(b"\0" * 2048 * 64)  # sem xorriso: um arquivo qualquer com o nome certo
        else:
            Gst = disco.inicia_gst()
            try:
                p = Gst.parse_launch(
                    "videotestsrc num-buffers=120 pattern=smpte ! video/x-raw,width=320,height=240,framerate=24/1 ! "
                    "vp8enc deadline=1 ! mux. audiotestsrc num-buffers=220 ! audioconvert ! vorbisenc ! mux. "
                    "matroskamux name=mux ! filesink name=dst")
                p.get_by_name("dst").set_property("location", str(arq))
                p.set_state(Gst.State.PLAYING)
                p.get_bus().timed_pop_filtered(Gst.CLOCK_TIME_NONE, Gst.MessageType.EOS | Gst.MessageType.ERROR)
                p.set_state(Gst.State.NULL)
            except Exception:  # sem o vp8enc: um arquivo qualquer com o nome certo
                arq.write_bytes(b"\x1a\x45\xdf\xa3" + b"\0" * 4096)
        if forma:
            capa(arq.with_suffix(".jpg"), arq.stem, "pôster de teste", ["#111111", "#e76f51", "#2a9d8f", "#e9c46a"],
                 forma, lado=600)
        if gravado:
            gravados.append(nome)
    for ext in ("iso", "mkv"):  # moldes para o "gravar ISO" e o "converter" do backend falso
        molde = MOCK / f"molde.{ext}"
        if not molde.exists():
            shutil.copyfile(next(VIDEOS.glob(f"*.{ext}")), molde)
    if gravados:
        DADOS.mkdir(parents=True, exist_ok=True)
        (DADOS / "gravados.json").write_text(json.dumps(sorted(gravados), ensure_ascii=False))


def playlists(biblioteca, vinis):
    pasta = DADOS / "playlists"
    if pasta.exists():
        return
    print("  playlists")
    pasta.mkdir(parents=True, exist_ok=True)

    def m3u(nome, arqs):
        linhas = ["#EXTM3U"]
        for a in arqs:
            tags, dur = disco.abre_flac(a)
            linhas += [f"#EXTINF:{int(dur)},{tags.get('ARTIST', '')} - {tags.get('TITLE', a.stem)}", str(a)]
        (pasta / f"{nome}.m3u8").write_text("\n".join(linhas) + "\n")
    m3u("Domingo", sorted(biblioteca[0].glob("*.flac"))[:3] + sorted(biblioteca[1].glob("*.flac"))[:2])
    m3u("Para estudar", sorted(biblioteca[4].glob("*.flac"))[:6])
    (pasta / "Vazia.m3u8").write_text("#EXTM3U\n")


def fichas(biblioteca, vinis):
    pasta = DADOS / "fichas"
    if pasta.exists():
        return
    print("  fichas técnicas")
    pasta.mkdir(parents=True, exist_ok=True)
    art, alb, _, _, ex = CDS_BIBLIOTECA[0]
    (pasta / f"{disco.nome_seguro(ex['discid'])}.json").write_text(json.dumps({
        "versao": 1, "album": alb, "artista": art, "mbid": None, "discid": ex["discid"],
        "atualizado": "2026-12-09T12:00:00", "fonte": "",
        "geral": [["Produção", "Lia Moreno"], ["Gravação", "Estúdio Faz de Conta"], ["Violão", "Tiago Brás"],
                  ["Contrabaixo", "Duda Saraiva"], ["Flauta", "Lia Moreno"], ["Bateria", "Rui Calado"]],
        "faixas": {"02": [["Arranjo", "Tiago Brás"], ["Participação", "Coral da Esquina"]],
                   "04": [["Piano", "Ana Lume"]]}}, ensure_ascii=False, indent=1))
    art, alb, ano, _, _ = VINIS_BIBLIOTECA[0]
    (pasta / f"{disco.nome_seguro(vinis[0].name)}.json").write_text(json.dumps({
        "versao": 1, "album": alb, "artista": art, "mbid": None, "discid": None,
        "atualizado": "2026-12-09T12:00:00", "fonte": "",
        "geral": [["Regência", "Maestro Inventado"], ["Arranjo (metais)", "Zé Trombone"], ["Capa", "Ateliê Mock"]],
        "faixas": {"01": [["Sax alto", "Nina Palheta"], ["A2 Composição", "Ventania & Cia"]],
                   "02": [["Trompete", "Formiguinha"], ["B3 Voz", "Coral do Bairro"]]}}, ensure_ascii=False, indent=1))


def sandbox_config():
    cfg = SB / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "user-dirs.dirs").write_text(f'XDG_MUSIC_DIR="{MUSICA}"\nXDG_VIDEOS_DIR="{VIDEOS}"\n')
    for p in (SB / "data", SB / "cache", MUSICA, VIDEOS):
        p.mkdir(parents=True, exist_ok=True)
    drive = MOCK / "drive.json"
    if not drive.exists():
        MOCK.mkdir(parents=True, exist_ok=True)
        drive.write_text(json.dumps({"estado": 1}))


def main():
    if "--limpa" in sys.argv and SB.exists():
        shutil.rmtree(SB)
    print("gerando", SB)
    sandbox_config()
    biblioteca = [album_cd(*a) for a in CDS_BIBLIOTECA]
    vinis = [album_vinil(*v) for v in VINIS_BIBLIOTECA]
    cds_do_drive(biblioteca)
    vinil_da_interface()
    fotos()
    videos()
    playlists(biblioteca, vinis)
    fichas(biblioteca, vinis)
    (MOCK / "fotos-vinil.json").write_text(json.dumps(VINIL_GRAVACAO, ensure_ascii=False))
    print("pronto.")


if __name__ == "__main__":
    main()
