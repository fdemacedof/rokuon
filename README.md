# 録音 ROKUON

Toca, extrai e copia CDs e DVDs no Linux, numa interface de terminal (Textual)
que também abre numa janela própria, com as capas em imagem.

- **Toca** CDs e os álbuns extraídos, sem pausa entre faixas (GStreamer), com capa,
  ano e ficha técnica do MusicBrainz. Playlists em `.m3u8`, com modo aleatório.
  DVDs abrem no VLC.
- **Extrai** CDs para FLAC, com tags e capa do MusicBrainz.
- **Cria ISO** de DVD ou de disco de dados.
- **Converte DVD para MKV**, sem perda (MakeMKV) ou em H.265 (HandBrake).

## Uso

```sh
rokuon            # janela própria, com as capas em imagem
disco             # a mesma interface direto no terminal
disco --help      # linha de comando: info, rip-cd, iso, mkv, tocar-dvd...
disco deps        # mostra os programas opcionais que faltam
```

## Instalar

O projeto é Python puro e vem empacotado para Debian/Ubuntu:

```sh
dpkg-buildpackage -b -us -uc     # gera ../rokuon_<versão>_all.deb
sudo apt install ../rokuon_*_all.deb
```

As dependências estão em `debian/control`. O MakeMKV não está nos repositórios;
para MKV sem perda, instale-o pelo Flatpak:

```sh
flatpak install --user flathub com.makemkv.MakeMKV
```

## Arquivos

| Arquivo     | O que é |
|-------------|---------|
| `disco`     | linha de comando e motor: drive, extração, MusicBrainz, tocador, ISO e MKV |
| `tui.py`    | interface (Textual) |
| `janela.py` | janela GTK com terminal VTE embutido que desenha as capas por cima |
| `debian/`   | empacotamento, ícone, atalho e página de manual |

## Licença

GPL-3.0 ou posterior; veja [LICENSE](LICENSE). Os kanji do ícone são contornos da
fonte Noto Sans CJK JP (SIL Open Font License 1.1).
