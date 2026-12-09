#!/bin/sh
# Roda o ROKUON na caixa de areia (.sandbox): sem os seus dados, sem drive e sem serviços de fora.
#   ./rodar.sh            interface no terminal
#   ./rodar.sh janela     janela GTK
#   ./rodar.sh <comando>  linha de comando do disco (ex.: ./rodar.sh --help)
# O disco do drive falso se troca em outro terminal: mock/drive cd novo (veja mock/drive sem nada).
set -e
cd "$(dirname "$0")"
[ -f .sandbox/mock/drive.json ] || python3 mock/gera.py
SB="$PWD/.sandbox"
mkdir -p "$SB/home"
export HOME="$SB/home" ROKUON_SANDBOX="$SB" \
       XDG_CONFIG_HOME="$SB/config" XDG_DATA_HOME="$SB/data" XDG_CACHE_HOME="$SB/cache" \
       DISCO_DEV=/dev/mock-drive ROKUON_MOCK_DRIVE="$SB/mock/drive.json" DISCO_BACKEND="$PWD/mock/disco"
exec ./disco "$@"
