"""O que depende do sistema operacional: drive, lixeira, abrir arquivos, notificações, pastas,
fontes e programas de fora. O resto do ROKUON só fala com o sistema por aqui.

Linux: udev, ioctl no /dev/sr0, eject, gio, xdg-*, notify-send, apt, Flatpak (MakeMKV).
macOS: drutil, diskutil, osascript, open, Homebrew, o MakeMKV.app. A parte do Mac foi escrita
sem um Mac para testar: o que estiver errado aparece no primeiro teste de verdade.
"""
import ctypes
import ctypes.util
import fcntl
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

MAC = sys.platform == "darwin"

# estados do drive (os mesmos números do ioctl CDROM_DRIVE_STATUS do Linux)
SEM_DRIVE, VAZIO, ABERTO, LENDO, PRONTO = 0, 1, 2, 3, 4

# testes da interface (mock/): o drive é um JSON, trocado pelo mock/drive, sem hardware
MOCK_DRIVE = os.environ.get("ROKUON_MOCK_DRIVE")


def _mock_drive():
    try:
        return json.loads(Path(MOCK_DRIVE).read_text())
    except (OSError, ValueError):
        return {"estado": VAZIO}


def _roda(cmd, timeout=15):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


# ---------- drive ----------

def _drutil():
    """`drutil status` do macOS: {"_drive": há drive, "Type": "CD-ROM" | "DVD-ROM" | "No Media
    Inserted"..., "Name": "/dev/diskN" quando há disco}."""
    r = _roda(["drutil", "status"])
    txt = r.stdout if r else ""
    tipo = re.search(r"Type:\s*(.+?)(?:\s{2,}|$)", txt, re.M)
    nome = re.search(r"Name:\s*(/dev/\S+)", txt)
    return {"_drive": bool(re.search(r"Vendor|Type:", txt)), "Type": tipo.group(1).strip() if tipo else "",
            "Name": nome.group(1) if nome else ""}


def dispositivo():
    """O drive padrão: /dev/sr0 no Linux; no Mac, o /dev/diskN que o drutil informa (muda a
    cada disco), ou um nome que não existe quando não há disco."""
    if not MAC:
        return "/dev/sr0"
    return _drutil().get("Name") or "/dev/sem_disco"


def estado_drive(dev):
    """SEM_DRIVE, VAZIO, ABERTO, LENDO ou PRONTO."""
    if MOCK_DRIVE:
        return int(_mock_drive().get("estado", VAZIO))
    if MAC:
        if dev.startswith("/dev/sem_drive"):  # os testes usam este nome para simular sem drive
            return SEM_DRIVE
        d = _drutil()
        if not d.get("_drive"):
            return SEM_DRIVE
        tipo = d.get("Type", "")
        if not tipo or "No Media" in tipo:
            return VAZIO
        return PRONTO if d.get("Name") else LENDO
    try:
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return SEM_DRIVE
    try:
        return fcntl.ioctl(fd, 0x5326, 0)
    except OSError:
        return SEM_DRIVE
    finally:
        os.close(fd)


def _diskutil(dev):
    r = _roda(["diskutil", "info", "-plist", dev])
    try:
        return plistlib.loads(r.stdout.encode()) if r and r.returncode == 0 else {}
    except ValueError:
        return {}


def info_disco(dev):
    """O disco no drive: {"audio": faixas de áudio, "dvd": bool, "rotulo": str, "fs": "udf" |
    "iso9660" | "", "volume": onde o sistema montou (no Mac, o CD de áudio vira AIFFs)}."""
    if MOCK_DRIVE:
        d = _mock_drive()
        return {"audio": d.get("audio", 0), "dvd": bool(d.get("dvd")), "rotulo": d.get("rotulo", ""),
                "fs": d.get("fs", ""), "volume": ""}
    if MAC:
        d, u = _drutil(), _diskutil(dev)
        fs = (u.get("FilesystemType") or u.get("FilesystemName") or "").lower()
        volume = u.get("MountPoint") or ""
        audio = len(_faixas_aiff(volume)) if fs == "cddafs" and volume else 0
        return {"audio": audio, "dvd": "DVD" in d.get("Type", ""),
                "rotulo": u.get("VolumeName") or "", "fs": "iso9660" if fs == "cd9660" else fs,
                "volume": volume}
    r = _roda(["udevadm", "info", "-q", "property", "-n", dev])
    i = dict(l.split("=", 1) for l in (r.stdout if r else "").splitlines() if "=" in l)
    return {"audio": int(i.get("ID_CDROM_MEDIA_TRACK_COUNT_AUDIO", 0)), "dvd": "ID_CDROM_MEDIA_DVD" in i,
            "rotulo": i.get("ID_FS_LABEL", ""), "fs": i.get("ID_FS_TYPE", ""), "volume": ""}


def tamanho_disco(dev):
    """Bytes do disco inteiro."""
    if MOCK_DRIVE:
        return int(_mock_drive().get("bytes", 0))
    if MAC:
        u = _diskutil(dev)
        return int(u.get("TotalSize") or u.get("Size") or 0)
    return int(Path(f"/sys/block/{Path(dev).resolve().name}/size").read_text()) * 512


def dispositivo_bruto(dev):
    """De onde ler o disco byte a byte para a ISO. No Mac, o /dev/rdiskN (bem mais rápido),
    depois de desmontar o volume, que senão fica preso pelo Finder."""
    if MAC:
        _roda(["diskutil", "unmountDisk", dev], timeout=60)
        return dev.replace("/dev/disk", "/dev/rdisk")
    return dev


def ejeta(dev):
    """Abre a bandeja. Devolve o erro, ou None."""
    if MOCK_DRIVE:
        Path(MOCK_DRIVE).write_text(json.dumps({"estado": ABERTO}))
        return None
    cmd = ["drutil", "eject"] if MAC else ["eject", dev]
    r = _roda(cmd, timeout=60)
    if r is None:
        return f"falta o {cmd[0]}"
    return (r.stderr.strip() or "ejeção falhou") if r.returncode else None


# ---------- CD de áudio ----------

def _faixas_aiff(volume):
    """No Mac, o CD de áudio aparece como um volume com um AIFF por faixa ("1 Audio Track.aiff"),
    em ordem de número ("10" depois de "2")."""
    def numero(f):
        m = re.match(r"\d+", f.name)
        return (int(m.group()) if m else 0, f.name)
    return sorted(Path(volume).glob("*.aiff"), key=numero) if volume else []


def _aiff(dev, faixa, info=None):
    if not info or not info.get("volume"):  # o drive pode ter mudado de /dev/diskN
        info = info_disco(dispositivo())
    faixas = _faixas_aiff(info["volume"])
    if not 1 <= faixa <= len(faixas):
        raise OSError(f"o CD não tem a faixa {faixa}")
    return faixas[faixa - 1]


def fonte_cd(dev, faixa, info=None, nome="fonte"):
    """Elemento do GStreamer que lê uma faixa do CD (para gravar em FLAC). No Linux, o
    cdparanoia, com correção de erros; no Mac, o AIFF que o sistema mostra no volume do CD."""
    if MAC:
        return f'filesrc name={nome} location="{_aiff(dev, faixa, info)}" ! aiffparse'
    return f"cdparanoiasrc name={nome} device={dev} track={faixa} paranoia-mode=full"


def uri_tocavel(dev, uri):
    """O player usa cdda://N para as faixas do CD. No Linux o GStreamer lê isso direto; no Mac
    a faixa vira o AIFF correspondente."""
    if MAC and uri and uri.startswith("cdda://"):
        try:
            return _aiff(dev, int(uri[7:])).as_uri()
        except (OSError, ValueError):
            return uri
    return uri


def _libdiscid():
    nome = ctypes.util.find_library("discid")
    for caminho in filter(None, (nome, "/opt/homebrew/lib/libdiscid.dylib", "/usr/local/lib/libdiscid.dylib")):
        try:
            return ctypes.CDLL(caminho)
        except OSError:
            continue
    return None


def indice_cd(dev):
    """(discid do MusicBrainz, {faixa: segundos}) pelo libdiscid. No Linux devolve None e o
    índice vem do próprio GStreamer (cdparanoiasrc); no Mac é o único caminho."""
    if not MAC:
        return None
    lib = _libdiscid()
    if lib is None:
        raise OSError("falta o libdiscid: brew install libdiscid")
    lib.discid_new.restype = ctypes.c_void_p
    lib.discid_free.argtypes = [ctypes.c_void_p]
    lib.discid_read_sparse.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint]
    lib.discid_get_id.argtypes = lib.discid_get_error_msg.argtypes = [ctypes.c_void_p]
    lib.discid_get_id.restype = lib.discid_get_error_msg.restype = ctypes.c_char_p
    lib.discid_get_first_track_num.argtypes = lib.discid_get_last_track_num.argtypes = [ctypes.c_void_p]
    lib.discid_get_track_length.argtypes = [ctypes.c_void_p, ctypes.c_int]
    d = lib.discid_new()
    try:
        # o libdiscid do Mac aceita o /dev/diskN ou o número do drive; sem nome, usa o padrão
        if not any(lib.discid_read_sparse(d, x, 0) for x in (dispositivo().encode(), None)):
            raise OSError(f"índice do CD ilegível ({lib.discid_get_error_msg(d).decode(errors='replace')})")
        primeira, ultima = lib.discid_get_first_track_num(d), lib.discid_get_last_track_num(d)
        durs = {n: lib.discid_get_track_length(d, n) / 75 for n in range(primeira, ultima + 1)}
        return lib.discid_get_id(d).decode(), durs
    finally:
        lib.discid_free(d)


# ---------- arquivos e avisos ----------

def pasta_usuario(tipo):
    """MUSIC ou VIDEOS: a pasta de músicas ou de vídeos do usuário."""
    if MAC:
        return Path.home() / {"MUSIC": "Music", "VIDEOS": "Movies"}.get(tipo, "")
    r = _roda(["xdg-user-dir", tipo])
    return Path((r.stdout.strip() if r else "") or Path.home())


def entradas_audio():
    """Entradas de áudio para gravar vinil: [{id, nome, taxas, bits, usb}], as USB (interfaces de
    áudio) primeiro. No Linux, pelo /proc/asound (placas com captura) e lidas direto pelo ALSA."""
    if MAC:
        return []  # a fazer: osxaudiosrc
    saida = []
    for placa in sorted(Path("/proc/asound").glob("card[0-9]*")):
        try:
            cid = (placa / "id").read_text().strip()
            linha = next((l for l in Path("/proc/asound/cards").read_text().splitlines()
                          if l.split("[")[0].strip() == placa.name[4:]), "")
        except OSError:
            continue
        nome = linha.split(":", 1)[-1].split(" - ", 1)[-1].strip() or cid
        for pcm in sorted(placa.glob("pcm*c")):
            info = (pcm / "info").read_text(errors="replace") if (pcm / "info").exists() else ""
            sub = re.search(r"^id: (.*)$", info, re.M)
            sub = sub[1].strip() if sub else ""
            if "DMIC" in sub:  # o microfone embutido do notebook não serve para vinil
                continue
            taxas, bits = [44100, 48000], [16]
            stream = placa / "stream0"
            if stream.exists():  # USB: o que a interface diz que aceita na captura
                txt = stream.read_text(errors="replace").split("Capture:", 1)[-1]
                taxas = sorted({int(t) for t in re.findall(r"\d{5,6}", " ".join(re.findall(r"Rates: (.*)", txt)))})
                bits = sorted({int(b) for b in re.findall(r"Bits: (\d+)", txt)}) or [16]
            dev = re.sub(r"\D", "", pcm.name)
            saida.append({"id": f"hw:CARD={cid},DEV={dev}", "nome": nome if dev == "0" else f"{nome} ({sub})",
                          "taxas": taxas, "bits": bits, "usb": stream.exists()})
    saida.sort(key=lambda e: not e["usb"])
    return saida


def fonte_entrada(entrada):
    """Elemento do GStreamer que lê a entrada, sem passar pelo servidor de som (o áudio chega intacto)."""
    return f'alsasrc device="{entrada}"'


def lixeira(caminho):
    """Manda para a lixeira (dá para desfazer). Devolve o erro, ou None."""
    if MAC:
        r = _roda(["osascript", "-e", "on run argv", "-e",
                   'tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)',
                   "-e", "end run", str(caminho)], timeout=60)
        if r is None:
            return "lixeira indisponível (falta o osascript)"
    else:
        r = _roda(["gio", "trash", "--", str(caminho)], timeout=60)
        if r is None:
            return "lixeira indisponível (falta o gio)"
    return (r.stderr.strip().splitlines() or ["não foi para a lixeira"])[-1] if r.returncode else None


def abre(caminho):
    """Abre um arquivo no programa padrão. Devolve o erro, ou None."""
    cmd = "open" if MAC else "xdg-open"
    try:
        subprocess.Popen([cmd, str(caminho)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return f"{cmd} não encontrado."
    return None


def notifica(titulo, texto):
    """Aviso do sistema (fora da janela), quando há como."""
    if MAC:
        cmd = ["osascript", "-e", "on run argv", "-e",
               'display notification (item 2 of argv) with title "ROKUON" subtitle (item 1 of argv)',
               "-e", "end run", titulo, texto]
    elif shutil.which("notify-send"):
        cmd = ["notify-send", "-a", "ROKUON", titulo, texto]
    else:
        return
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def familias_fontes():
    """Famílias de fonte instaladas (pelo fontconfig, que o Pango usa nos dois sistemas), ou None."""
    r = _roda(["fc-list", ":", "family"], timeout=10)
    if r is None:
        return None
    return {f.strip() for linha in r.stdout.splitlines() for f in linha.split(",")}


# ---------- programas de fora ----------

MAKEMKV_FLATPAK = "com.makemkv.MakeMKV"
MAKEMKV_MAC = "/Applications/MakeMKV.app/Contents/MacOS/makemkvcon"
VLC_MAC = "/Applications/VLC.app/Contents/MacOS/VLC"

# pacote de cada programa: (apt, Homebrew)
PACOTES = {
    "vlc": ("vlc", "--cask vlc"),
    "handbrake": ("handbrake-cli", "handbrake"),
    "ddrescue": ("gddrescue", "ddrescue"),
    "xorriso": ("xorriso", "xorriso"),
    "libdvd": ("libdvd-pkg", "libdvdcss"),
    "textual": ("python3-textual", "textual"),
    "fonts-3270": ("fonts-3270", "--cask font-3270"),
    "fonts-spleen": ("fonts-spleen", "--cask font-spleen"),
    "fonts-unifont": ("fonts-unifont", "--cask font-gnu-unifont"),
    "fonts-ocr-a": ("fonts-ocr-a", "--cask font-ocr"),
    "fonts-ibm-plex": ("fonts-ibm-plex", "--cask font-ibm-plex-mono"),
}


def como_instalar(programa):
    """O comando que instala um programa, no jeito do sistema."""
    if programa == "fonts-glasstty" and MAC:
        return "rode mac/instalar.sh (baixa a Glass TTY VT220)"
    if programa == "textual" and MAC:
        return "rode mac/instalar.sh"
    if programa == "makemkv":
        if MAC:
            return "baixe o MakeMKV em makemkv.com"
        como = f"flatpak install --user flathub {MAKEMKV_FLATPAK}"
        return como if shutil.which("flatpak") else f"sudo apt install flatpak; depois {como}"
    apt, brew = PACOTES.get(programa, (programa, programa))
    return f"brew install {brew}" if MAC else f"sudo apt install {apt}"


def tem_makemkv():
    if MAC:
        return os.access(MAKEMKV_MAC, os.X_OK)
    if not shutil.which("flatpak"):  # sem flatpak não há MakeMKV; o subprocess quebraria
        return False
    return subprocess.run(["flatpak", "info", MAKEMKV_FLATPAK], capture_output=True).returncode == 0


def makemkvcon(pastas):
    """Começo da linha de comando do makemkvcon, com acesso às pastas (o Flatpak pede)."""
    if MAC:
        return [MAKEMKV_MAC]
    return (["flatpak", "run", "--die-with-parent", "--command=makemkvcon"]
            + [f"--filesystem={x}" for x in pastas] + [MAKEMKV_FLATPAK])


def tem_tela():
    """Se dá para abrir a janela gráfica: no Linux, só com X ou Wayland; no Mac, sempre."""
    return MAC or bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def vlc():
    """O VLC, ou None se não estiver instalado."""
    if MAC and os.access(VLC_MAC, os.X_OK):
        return VLC_MAC
    return shutil.which("vlc")
