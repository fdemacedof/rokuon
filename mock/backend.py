"""Backend falso do ROKUON (rodado pelo mock/disco) para testar a interface sem hardware nem serviços de fora.

A interface chama o backend pela variável DISCO_BACKEND (o rodar.sh aponta para cá). Os
comandos que precisam de drive, interface de áudio, Ollama ou MusicBrainz são simulados com
os dados da .sandbox (gerados pelo mock/gera.py); o resto vai para o disco de verdade.

Simulados: faixas, rip-cd, iso, mkv, titulos, tocar-dvd, foto, leitor, recebe-fotos, entradas,
grava-vinil, ficha, deps, o motor (só troca cdda://N pelo arquivo do CD falso) e a rádio, que fica
na rede de casa (sem a Funnel) e toca o vinil falso no lugar da interface.
ROKUON_MOCK_VELOCIDADE (padrão 4) acelera a gravação do vinil e as tarefas.
"""
import ctypes
import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
REAL = RAIZ / "disco"
SB = Path(os.environ.get("ROKUON_SANDBOX") or RAIZ / ".sandbox")
MOCK = SB / "mock"
VELOCIDADE = float(os.environ.get("ROKUON_MOCK_VELOCIDADE") or 4)

args = sys.argv[1:]
cmd = args[0] if args else ""
SIMULADOS = {"faixas", "rip-cd", "iso", "mkv", "titulos", "tocar-dvd", "foto", "leitor", "recebe-fotos", "entradas",
             "grava-vinil", "ficha", "deps", "motor", "radio", "radio-amigos"}
if cmd not in SIMULADOS:
    os.execv(str(REAL), [str(REAL), *args])  # o resto é o disco de verdade, sobre a .sandbox

sys.path.insert(0, str(RAIZ))
_spec = importlib.util.spec_from_loader("disco", importlib.machinery.SourceFileLoader("disco", str(REAL)))
disco = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(disco)
evento, avisa = disco.evento, disco.avisa


def opcao(nome, padrao=None):
    """--nome=valor ou --nome valor."""
    for k, x in enumerate(args):
        if x == nome and k + 1 < len(args):
            return args[k + 1]
        if x.startswith(nome + "="):
            return x.split("=", 1)[1]
    return padrao


def posicionais():
    """Os argumentos sem opção (depois de --, tudo)."""
    saida, pula = [], False
    com_valor = {"--faixas", "--edicao", "--edicao-json", "--pasta", "--entrada", "--taxa", "--bits", "--saida",
                 "--album", "--artista", "--mbid", "--discid", "--duracoes", "--dica", "--cores", "-p", "-m", "-t", "--codigo"}
    for k, x in enumerate(args[1:], 1):
        if pula:
            pula = False
            continue
        if x == "--":
            return saida + args[k + 1:]
        if x in com_valor:
            pula = True
        elif not x.startswith("-"):
            saida.append(x)
    return saida


def drive():
    try:
        return json.loads((MOCK / "drive.json").read_text())
    except (OSError, ValueError):
        return {"estado": 1}


def cd_atual():
    nome = drive().get("cd")
    if not nome:
        raise disco.Erro("não há CD no drive falso (mock/drive cd ...).")
    d = json.loads((MOCK / "cds" / nome / "cd.json").read_text())
    d["pasta"] = MOCK / "cds" / nome
    d["duracoes"] = {int(k): v for k, v in d["duracoes"].items()}
    for e in d["edicoes"]:
        e["faixas"] = {int(k): v for k, v in e["faixas"].items()}
    return d


def espera(seg):
    time.sleep(seg / VELOCIDADE)


def tarefa(total_seg, itens, ao_fim=None):
    """Uma tarefa longa de mentira: o progresso anda pelos itens [(nome, peso)]."""
    pesos = sum(p for _, p in itens) or 1
    prog, feito = disco.Progresso(pesos), 0
    prog.de = len(itens)
    for prog.n, (nome, peso) in enumerate(itens, 1):
        prog.item = nome
        passos = max(4, int(total_seg * peso / pesos * 4))
        for k in range(1, passos + 1):
            espera(total_seg * peso / pesos / passos)
            prog.mostra(feito + peso * k / passos, k / passos, forca=True)
        feito += peso
    prog.fim()


# ---------- CD ----------

def faixas():
    d = cd_atual()
    espera(2)  # o MusicBrainz demora um pouco
    evento("faixas", duracoes=d["duracoes"], edicoes=d["edicoes"], discid=d["discid"], toc=d.get("toc"))


def rip_cd():
    d = cd_atual()
    if opcao("--edicao-json"):
        alb = json.loads(opcao("--edicao-json"))
        alb["faixas"] = {int(k): v for k, v in alb["faixas"].items()}
    else:
        alb = d["edicoes"][int(opcao("--edicao", 1)) - 1]
    alb["artista"] = opcao("--artista") or alb["artista"]
    alb["album"] = opcao("--album") or alb["album"]
    quais = [int(x) for x in (opcao("--faixas") or ",".join(map(str, d["duracoes"]))).split(",")]
    ano = (alb.get("data") or "")[:4]
    pasta = Path(disco.pasta_xdg("MUSIC")) / disco.nome_seguro(alb["artista"]) / \
        (disco.nome_seguro(alb["album"]) + (f" ({ano})" if ano else ""))
    titulo = lambda n: (alb["faixas"].get(n) or (f"Faixa {n}", ""))[0]
    tarefa(3 * len(quais), [(f"{n:02d} {titulo(n)}", d["duracoes"][n]) for n in quais])
    pasta.mkdir(parents=True, exist_ok=True)
    for n in quais:
        t, artista = alb["faixas"].get(n) or (f"Faixa {n}", "")
        arq = pasta / f"{n:02d} - {disco.nome_seguro(t)}.flac"
        shutil.copyfile(d["pasta"] / f"{n:02d}.flac", arq)
        disco.troca_tags(arq, {"TITLE": t, "ARTIST": artista or alb["artista"], "ALBUMARTIST": alb["artista"],
                               "ALBUM": alb["album"], "DATE": ano or None, "TRACKNUMBER": str(n),
                               "ENCODED-BY": "ROKUON", "DISCID": d["discid"][:8], "MUSICBRAINZ_DISCID": d["discid"],
                               "COMPOSER": (alb.get("autores") or {}).get(str(n)) or (alb.get("autores") or {}).get(n)})
    if "-e" in args:
        (MOCK / "drive.json").write_text(json.dumps({"estado": 2}))
    disco.termina(f"{len(quais)} faixas extraídas e conferidas.", pasta)


# ---------- DVD e discos de dados ----------

def iso():
    nome = (posicionais() or ["disco"])[-1]
    destino = Path(disco.pasta_xdg("VIDEOS")) / f"{disco.nome_seguro(nome)}.iso"
    tamanho = drive().get("bytes") or 4_300_000_000
    tarefa(12, [(destino.name, tamanho)])
    shutil.copyfile(MOCK / "molde.iso", destino)
    disco.registra_gravado(destino)
    if "-e" in args:
        (MOCK / "drive.json").write_text(json.dumps({"estado": 2}))
    disco.termina("ISO criada, tamanho conferido.", destino)


def mkv():
    p = posicionais()
    nome = Path(p[-1]).stem if p else (drive().get("rotulo") or "dvd")
    saida = Path(disco.pasta_xdg("VIDEOS")) / f"{disco.nome_seguro(nome)}.mkv"
    if saida.exists():
        raise disco.Erro(f"{saida} já existe.")
    tarefa(16, [("título 1 de 1: análise", 1), ("título 1 de 1: codificação", 6)])
    shutil.copyfile(MOCK / "molde.mkv", saida)
    disco.registra_gravado(saida)
    disco.termina("filme convertido em H.265.", saida)


def titulos():
    """Os títulos do DVD (o MakeMKV lê no disco de verdade): o filme, os extras e um trailer."""
    espera(4)
    p = posicionais()
    nome = Path(p[-1]).stem if p else (drive().get("rotulo") or "dvd")
    t = lambda dur, seg, gb, cap, aud, leg: {"duracao": dur, "seg": seg, "bytes": int(gb * 1024 ** 3), "capitulos": cap,
                                             "audio": aud, "legendas": leg}
    evento("titulos", nome=nome, titulos={
        0: t("1:42:10", 6130, 5.8, "24", ["Portuguese", "English"], ["Portuguese", "English", "Spanish"]),
        1: t("0:21:37", 1297, 1.1, "6", ["Portuguese"], ["Portuguese"]),
        2: t("0:02:05", 125, 0.1, "1", ["English"], [])})


def tocar_dvd():
    alvo = posicionais()[0] if posicionais() else "o DVD do drive falso"
    print(f"(mock) aqui o VLC abriria {alvo}.", file=sys.stderr)


# ---------- busca por foto ----------

def foto():
    digitado = not posicionais()  # pelo nome: sem a leitura da foto
    if not digitado:
        avisa("lendo a foto...")
        espera(6)
    avisa("procurando no MusicBrainz...")
    espera(3)
    avisa("procurando na Wikipédia...")
    espera(2)
    if "--vinil" in args:
        v = json.loads((MOCK / "fotos-vinil.json").read_text())
        faixas_lidas = [(t, "") for lado in v["lados"].values() for _, t, _ in lado[:2]]  # a foto só mostra algumas
        lido = {"artista": v["artista"], "album": v["album"], "ano": v["ano"], "faixas": faixas_lidas,
                "posicoes": [p for lado in v["lados"].values() for p, _, _ in lado[:2]],
                "autores": ["" for _ in faixas_lidas]}
        lados = {le: [{"pos": p, "titulo": t, "artista": "", "dur": s} for p, t, s in fx] for le, fx in v["lados"].items()}
        cred = {"geral": [["Produção", "Clube do Mock"], ["Gravação", "Fita Mágica"], ["Voz", "Diva Inventada"]],
                "lados": {"A": [["A2 Composição", "Zeca Exemplo"], ["A3 Piano", "Teclas Ferreira"]],
                          "B": [["Contrabaixo", "Grave Silva"], ["B3 Composição", "Zeca Exemplo, Nina Teste"]]}}
        edicoes = [
            {"id": None, "artista": v["artista"], "album": v["album"], "data": "", "pais": "BR", "selo": "Discos Mock",
             "catalogo": "DM-1976", "foto": "musicbrainz", "lados": lados, "creditos": cred,
             "fonte": "https://example.org/wikipedia-mock", "completada": ["Wikipédia"]},
            {"id": None, "artista": v["artista"], "album": v["album"], "data": v["ano"], "pais": "", "selo": "",
             "catalogo": "", "foto": "wikipedia", "url": "https://example.org/wikipedia-mock", "capa_url": None,
             "lados": lados, "creditos": {"geral": [], "lados": {}}},
            disco.edicao_vinil_lida(lido)]
        edicoes[0]["data"] = v["ano"]  # completada pela Wikipédia
        if digitado:
            edicoes[-1]["foto"] = "digitada"
        evento("foto", lido=lido, edicoes=edicoes)
        return
    durs = [float(x) for x in (opcao("--duracoes") or "30,30,30,30").split(",")]
    durs = {n: s for n, s in enumerate(durs, 1)}
    titulos = ["Achado na Foto", "Segunda Linha do Encarte", "Faixa com Nome Longo para Testar o Layout da Tela",
               "Quarta", "Quinta", "Sexta", "Sétima", "Oitava", "Nona", "Décima", "Décima Primeira", "Décima Segunda"]
    faixas = {n: (titulos[(n - 1) % len(titulos)], "") for n in durs}
    lido = {"artista": "Grupo da Foto", "album": "Encontrado", "ano": "2001",
            "faixas": list(faixas.values()), "posicoes": [], "autores": ["Fulano Mock"] * len(faixas)}
    edicoes = [
        {"id": None, "artista": "Grupo da Foto", "album": "Encontrado", "data": "2001-05-10", "pais": "BR",
         "disco": 1, "discos": 1, "faixas": faixas, "foto": "musicbrainz", "diferenca": 1.4, "codigo": False},
        {"id": None, "artista": "Grupo da Foto", "album": "Encontrado (Edição Especial)", "data": "2001", "pais": "",
         "disco": 1, "discos": 1, "faixas": faixas, "autores": {n: "Fulano Mock, Beltrana Teste" for n in faixas},
         "selo": "", "catalogo": "", "foto": "wikipedia", "diferenca": 4.0,
         "url": "https://example.org/wikipedia-mock", "capa_url": None},
        disco.edicao_lida(lido, durs, opcao("--discid") or "")]
    if digitado:
        edicoes[-1]["foto"] = "digitada"
    evento("foto", lido=lido, edicoes=edicoes)


def leitor():
    evento("leitor", modelo=disco.modelo_escolhido())  # o escolhido, como se estivesse instalado


def recebe_fotos():
    """O QR do celular: mostra um endereço de mentira e 'recebe' duas fotos depois de uns segundos."""
    pasta = Path(opcao("--pasta") or (SB / "cache" / "fotos-celular" / "mock"))
    pasta.mkdir(parents=True, exist_ok=True)
    evento("endereco", url="HTTP://192.0.2.10:8765/MOCK-TOKEN", porta=8765)  # 192.0.2.x: endereço de exemplo
    parar = threading.Event()

    def le_stdin():
        for linha in sys.stdin:
            if linha.strip() == "para":
                break
        parar.set()
    threading.Thread(target=le_stdin, daemon=True).start()
    for k, nome in enumerate(("capa.jpg", "contracapa.jpg"), 1):
        if parar.wait(4):
            return
        shutil.copyfile(MOCK / "fotos" / nome, pasta / nome)
        evento("foto", arq=str(pasta / nome), n=k)
    parar.wait()


# ---------- vinil: a "interface USB" toca o disco de mock/vinil ----------

def entradas():
    evento("entradas", entradas=[
        {"id": "mock-usb", "nome": "Interface USB de teste (mock)", "bits": [16, 24], "taxas": [44100, 48000, 96000]},
        {"id": "mock-interna", "nome": "Placa interna (mock)", "bits": [16], "taxas": [44100, 48000]}])


def grava_vinil():
    lados = json.loads((MOCK / "vinil" / "lados.json").read_text())
    saida = opcao("--saida")
    letra = "A"
    if saida:
        nome = Path(saida).name  # lado-A.flac ou lado-A.novo.flac
        letra = nome[5:6] if nome.startswith("lado-") else "A"
    letras = sorted(lados)
    lado = lados[letra] if letra in lados else lados[letras[(ord(letra) - 65) % len(letras)]]
    parar = threading.Event()

    def le_stdin():
        for linha in sys.stdin:
            if linha.strip() == "para":
                break
        parar.set()
    threading.Thread(target=le_stdin, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: parar.set())
    radio = None
    if opcao("--radio"):  # a "interface USB" também toca para a rádio: o lado do vinil falso, de verdade
        arq = MOCK / "vinil" / f"lado-{letra}.flac"
        radio = subprocess.Popen([str(REAL), "grava-vinil", f"--entrada=arquivo:{arq if arq.exists() else MOCK / 'vinil' / 'lado-A.flac'}",
                                  "--taxa=44100", f"--radio={opcao('--radio')}"], stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
    rms, pico = lado["rms"], lado["pico"]
    k, agulha, clipes = 0, None, 0
    while not parar.is_set():
        if k < len(rms):
            r, p = rms[k], pico[k]
        else:  # o sulco final: chiado até alguém apertar parar
            r, p = -62.0, -48.0
        if not saida:  # só o medidor: o disco tocando em loop, sem a descida da agulha
            k = (k + 1) % len(rms) or 30
        else:
            k += 1
        if agulha is None and (r > -50 or not saida):
            agulha = k
        evento("nivel", pico=[p, round(p - 0.4, 1)], rms=[r, round(r - 0.6, 1)],
               seg=round((k - agulha) * disco.PASSO_NIVEL, 1) if agulha is not None else 0,
               clipes=clipes, agulha=agulha is not None)
        time.sleep(disco.PASSO_NIVEL / VELOCIDADE)
    if radio:
        radio.terminate()
        try:
            radio.wait(timeout=5)
        except subprocess.TimeoutExpired:
            radio.kill()
    if saida:
        shutil.copyfile(lado["arq"], saida)
        Path(saida + ".niveis.json").write_text(json.dumps({"passo": disco.PASSO_NIVEL, "rms": rms, "pico": pico}))
        ini, fim = disco.corte_vinil(rms)
        evento("gravado", arq=saida, seg=round(fim - ini, 1), clipes=clipes, sozinho=False)


# ---------- ficha técnica e programas ----------

FICHAS = {
    "Coletânea Noturna": {
        "tem": True, "mbid": None, "titulo": "Coletânea Noturna", "artista": "Vários",
        "dados": [["Gravadora", "Selo da Madrugada  ·  SM-303"], ["Lançamento", "2003  ·  BR"], ["Formato", "CD"]],
        "geral": [["Produção", "Noé Vigília"], ["Masterização", "Estúdio Lua Cheia"]],
        "faixas": [{"n": "01", "titulo": "Luz de Poste", "creditos": [["Composição", "Clara Nunez Silva"]]},
                   {"n": "05", "titulo": "Madrugada Azul", "creditos": [["Composição", "Clara Nunez Silva"],
                                                                         ["Arranjo", "Os Insones"]]}]},
    "Cartografia do Vento": {
        "tem": True, "mbid": None, "titulo": "Cartografia do Vento", "artista": "Quarteto Maré Alta",
        "dados": [["Gravadora", "Selo Imaginário  ·  SI-0042"], ["Lançamento", "1998  ·  BR"], ["Formato", "CD"]],
        "geral": [["Composição", "Lia Moreno, Tiago Brás, Duda Saraiva"]], "faixas": []},
}


def ficha():
    espera(1)
    evento("ficha", **FICHAS.get(opcao("--album") or "", {"tem": False}))


def deps():
    evento("deps", itens=[
        {"nome": "VLC", "ok": True, "para": "tocar CDs e DVDs", "como": "sudo apt install vlc"},
        {"nome": "MakeMKV", "ok": True, "para": "MKV sem perda", "como": "flatpak install --user flathub com.makemkv.MakeMKV"},
        {"nome": "HandBrake", "ok": False, "para": "MKV menor", "como": "sudo apt install handbrake-cli"},
        {"nome": "ddrescue", "ok": True, "para": "ISO de disco riscado", "como": "sudo apt install gddrescue"}])


# ---------- o motor: o de verdade, com o CD do drive falso no lugar do cdda:// ----------

def motor():
    def morre_junto():  # o motor de verdade não fica aberto se este processo morrer
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    p = subprocess.Popen([str(REAL), "motor"], stdin=subprocess.PIPE, text=True,
                         preexec_fn=morre_junto if sys.platform.startswith("linux") else None)
    signal.signal(signal.SIGTERM, lambda *_: p.terminate())

    def troca(m):
        try:
            return (cd_atual()["pasta"] / f"{int(m[1]):02d}.flac").as_uri()
        except (disco.Erro, OSError, ValueError):
            return m[0]
    import re
    try:
        for linha in sys.stdin:
            p.stdin.write(re.sub(r"cdda://(?:[^\"/]*/)?(\d+)", troca, linha))
            p.stdin.flush()
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
        sys.exit(p.wait())


# ---------- rádio: sem a Funnel (nada sai da rede de casa) e com o vinil falso ----------

def radio():
    import argparse
    entrada = opcao("--entrada", "tocando")
    if entrada.startswith("mock-"):  # a "interface USB": o lado A do vinil falso, em volta
        entrada = "arquivo:" + str(MOCK / "vinil" / "lado-A.flac")
    a = argparse.Namespace(entrada=entrada, taxa=int(opcao("--taxa", 48000)), kbps=int(opcao("--kbps", 192)),
                           porta=int(opcao("--porta", disco.PORTA_RADIO)), publico=False, titulo=opcao("--titulo"),
                           artista=opcao("--artista"), capa=opcao("--capa"), cores=opcao("--cores"), mic=opcao("--mic"))
    disco.cmd_radio(a)


def radio_amigos():
    import argparse
    original = disco.url_radio
    disco.url_radio = lambda publico=True, porta=None: original(False, porta or disco.PORTA_RADIO)
    disco.cmd_radio_amigos(argparse.Namespace(novo=opcao("--novo"), tira=opcao("--tira")))


try:
    {"faixas": faixas, "rip-cd": rip_cd, "iso": iso, "mkv": mkv, "titulos": titulos, "tocar-dvd": tocar_dvd, "foto": foto,
     "leitor": leitor, "recebe-fotos": recebe_fotos, "entradas": entradas, "grava-vinil": grava_vinil,
     "ficha": ficha, "deps": deps, "motor": motor, "radio": radio, "radio-amigos": radio_amigos}[cmd]()
except disco.Erro as e:
    if disco.JSON:
        evento("erro", texto=str(e))
    else:
        print(f"erro: {e}", file=sys.stderr)
    sys.exit(1)
except KeyboardInterrupt:
    sys.exit(130)
