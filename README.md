# 録音 ROKUON

Uma aplicação de visual minimalista para **ler, gravar e catalogar CDs e DVDs** no Linux.

Põe o disco no drive e o ROKUON toca, extrai para arquivo e organiza a sua coleção,
com capa, ano e ficha técnica de cada álbum. A interface é feita de texto, com bordas
finas, poucas cores e nada de enfeite. Abre numa janela própria em que as capas
aparecem em imagem de verdade.

![A tela de reprodução tocando "Spock na escada", do Lagoa da Canoa Município de Arapiraca, de Hermeto Pascoal](docs/reproducao.png)

## O que faz

### Ler

- Toca CDs e os álbuns já extraídos, sem pausa entre as faixas (GStreamer).
- Ao tocar, abre uma tela de reprodução limpa: capa grande, tempo, barras com as
  frequências do áudio e as próximas faixas.
- Álbuns tocam sempre na ordem; dá para começar de qualquer faixa ou ouvir uma avulsa.
- DVDs, ISOs e vídeos abrem no VLC.

### Gravar

- **CD → FLAC**: áudio sem perda, com tags e capa do MusicBrainz.
- **Disco → ISO**: cópia exata de DVD ou disco de dados, com modo de resgate
  (ddrescue) para disco riscado.
- **DVD → MKV**: sem perda (MakeMKV) ou recomprimido em H.265 (HandBrake).

### Catalogar

- A biblioteca é a sua pasta de músicas: os álbuns aparecem com capa, ano,
  gravadora e número de catálogo.
- Ficha técnica do MusicBrainz: lançamento, formato e créditos faixa a faixa.
- Capas na proporção do disco: quadradas para CD e vinil, em pé para DVD. Sem
  capa, é só clicar na caixa vazia e escolher uma imagem.
- Playlists em `.m3u8` comuns, que qualquer outro tocador lê. Só elas têm
  modo aleatório.

![A biblioteca: álbuns, capa, dados do disco e faixas](docs/tocando.png)

A ficha técnica vem do MusicBrainz:

![Ficha técnica do MusicBrainz](docs/ficha.png)

O + ao lado de cada faixa abre as playlists ali mesmo, sem sair da tela:

![O + de cada faixa abre as playlists ao lado](docs/mais.png)

## Do seu jeito

As divisórias entre o menu, a lista de álbuns e a capa se arrastam com o mouse.
Arrastar até o fim (ou dar um clique duplo na divisória) recolhe o painel; F2, F3
e F4 fazem o mesmo pelo teclado. O arranjo fica salvo.

Sem drive ligado, o ROKUON abre direto na biblioteca e não fala do drive: o aviso
só aparece quando você tenta ler um CD ou DVD.

## Também no terminal

`disco` abre a mesma interface direto no terminal. Ali a capa é desenhada com
blocos (sextantes, 2×3 pontos por caractere).

![A interface no terminal, com a capa desenhada em blocos](docs/terminal.png)

## Uso

```sh
rokuon            # janela própria, com as capas em imagem
disco             # a mesma interface no terminal
disco --help      # linha de comando: info, rip-cd, ficha, iso, titulos, mkv...
disco deps        # mostra os programas opcionais que faltam
```

| Tecla | No tocador | Nas listas de faixas |
|---|---|---|
| `t` | abre a tela de reprodução (Esc volta) | |
| `p` | toca / pausa | Enter: toca a partir daqui |
| `[` `]` | faixa anterior / próxima | `s`: só esta faixa |
| `←` `→` | volta / avança 10 s | `+`: põe numa playlist |
| `x` | para | `c`: abre a capa · `C`: troca |
| `a` | aleatório (só em playlist) | Del: tira da playlist · Alt+↑↓: muda a ordem |

## Instalar

O projeto é Python puro e vem empacotado para Debian/Ubuntu:

```sh
dpkg-buildpackage -b -us -uc     # gera ../rokuon_<versão>_all.deb
sudo apt install ../rokuon_*_all.deb
```

As dependências estão em `debian/control` (Textual, GStreamer, GTK 3 e VTE, PIL).
O MakeMKV não está nos repositórios; para MKV sem perda, instale-o pelo Flatpak:

```sh
flatpak install --user flathub com.makemkv.MakeMKV
```

DVDs comerciais costumam ser criptografados (CSS): para tocá-los, instale
também o `libdvd-pkg`.

## Arquivos

| Arquivo     | O que é |
|-------------|---------|
| `disco`     | linha de comando e motor: drive, extração, MusicBrainz, tocador, ISO e MKV |
| `tui.py`    | interface (Textual) |
| `janela.py` | janela GTK com terminal VTE embutido, que desenha as capas por cima |
| `debian/`   | empacotamento, ícone, atalho e página de manual |

## Licença

GPL-3.0 ou posterior; veja [LICENSE](LICENSE). Os kanji do ícone são contornos da
fonte Noto Sans CJK JP (SIL Open Font License 1.1).
