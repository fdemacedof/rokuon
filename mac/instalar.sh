#!/bin/sh
# ROKUON no macOS (beta): instala as dependências pelo Homebrew, cria o ambiente Python em
# .venv e os comandos `rokuon` (janela) e `disco` (terminal). Pode rodar de novo à vontade.
set -e
cd "$(dirname "$0")/.."
PASTA=$(pwd)

if ! command -v brew >/dev/null 2>&1; then
    echo "erro: instale o Homebrew antes (https://brew.sh) e rode de novo."
    exit 1
fi

echo "== dependências (Homebrew)"
brew install python@3.14 pygobject3 gtk+3 vte3 gstreamer libdiscid librsvg adwaita-icon-theme xorriso

echo "== fontes"
for f in font-3270 font-spleen font-gnu-unifont font-ocr font-ibm-plex-mono font-dejavu; do
    brew install --cask "$f" || echo "aviso: a fonte $f não instalou (a janela usa outra)"
done
# a Glass TTY VT220 não está no Homebrew: vem do autor, em domínio público (Unlicense)
mkdir -p "$HOME/Library/Fonts"
if [ ! -f "$HOME/Library/Fonts/Glass_TTY_VT220.ttf" ]; then
    curl -fsSL -o "$HOME/Library/Fonts/Glass_TTY_VT220.ttf" \
        https://raw.githubusercontent.com/svofski/glasstty/master/Glass_TTY_VT220.ttf \
        || echo "aviso: a Glass TTY VT220 não baixou (a janela usa outra fonte)"
fi

echo "== ambiente Python (.venv)"
PY="$(brew --prefix python@3.14)/bin/python3.14"
# --system-site-packages: o PyGObject (gi) vem do Homebrew, não do pip
"$PY" -m venv --system-site-packages .venv
.venv/bin/pip install --quiet --upgrade textual pillow
.venv/bin/python - <<'PY'
import gi
for nome, versao in (("Gtk", "3.0"), ("Vte", "2.91"), ("Gst", "1.0")):
    gi.require_version(nome, versao)
from gi.repository import Gtk, Vte, Gst  # noqa: F401
import textual, PIL  # noqa: F401
print("ok: GTK, VTE, GStreamer, Textual e PIL")
PY

echo "== comandos"
BIN="$(brew --prefix)/bin"
printf '#!/bin/sh\nexec "%s/.venv/bin/python" "%s/disco" janela "$@"\n' "$PASTA" "$PASTA" > "$BIN/rokuon"
printf '#!/bin/sh\nexec "%s/.venv/bin/python" "%s/disco" "$@"\n' "$PASTA" "$PASTA" > "$BIN/disco"
chmod +x "$BIN/rokuon" "$BIN/disco"

echo
echo "pronto. Abra com:  rokuon        (janela, com as capas)"
echo "               ou:  disco         (no terminal)"
echo "Opcionais: brew install --cask vlc · brew install handbrake ddrescue · MakeMKV em makemkv.com"
