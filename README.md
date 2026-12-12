# 録音 ROKUON

**Português** · [English](README.en.md)

Uma aplicação de visual minimalista e retrô para **ler, gravar e catalogar CDs, vinis e DVDs**
no Linux. *Rokuon* (録音) quer dizer "gravação".

![Abertura do ROKUON](docs/abertura.png)

Põe o disco no drive, ou a agulha no vinil, e o ROKUON toca, grava em arquivo e organiza
a sua coleção, com capa, ano e ficha técnica de cada álbum. A interface é toda em texto,
com cara de terminal antigo: fonte de fósforo (Glass TTY VT220), linhas de varredura de
CRT e temas de cores. Abre numa janela própria em que as capas aparecem em imagem de
verdade.

![O catálogo: um cartão por disco, a capa, os dados e as faixas](docs/catalogo.png)

## O que faz

### Ler
- Toca CDs e os álbuns do catálogo, sem pausa entre as faixas (GStreamer).
- O player tem as faixas e os créditos à esquerda, o visual à direita e, embaixo, um visor
  de videocassete (`▶ 再生  07  01:07 / 04:05`) com as teclas
  `[ ◀◀ ] [ ▶ ] [ ▮▮ ] [ ■ ] [ ▶▶ ]`. `v` troca o visual: capa, disco girando, barras,
  cascata, créditos, ponteiros de VU, rolos de fita ou nada (um para CD, outro para vinil).
- `-` e `=` mudam o volume. A fila e a posição ficam guardadas e voltam, em pausa, na
  próxima vez (menos o CD, que pode não estar no drive).
- **Mini player**: `m` encolhe a janela para só o player, com a próxima faixa e a tarefa em
  andamento. A música aparece nos controles de mídia do sistema (no GNOME, nas notificações).
- **Vinil** toca como vinil: um arquivo por lado, com as músicas do lado numa lista à
  esquerda (a atual marcada pelo tempo; só informam, não dá para pular para uma música: no vinil se escolhe o lado) e o disco grande girando
  com a foto do selo daquele lado (ou a capa, se não houver foto). No fim do lado, o disco aparece virando e espera o play, como na
  vitrola.
- DVDs, ISOs e MKVs abrem no VLC.

| ![O player de CD](docs/player.png) | ![O vinil girando, com as músicas do lado](docs/vinil.png) |
|---|---|

### Gravar
- **CD → FLAC**: áudio sem perda, com tags e capa do MusicBrainz.
- **Busca por nome ou foto**, no topo de CD → FLAC e de Vinil → FLAC, antes de gravar:
  digite o álbum (e, se quiser, o artista e o código de barras ou o nº de catálogo), ou
  mande fotos da capa, contracapa, encarte ou do disco, pelo celular (QR) ou do computador
  (escolha ou arraste para a janela). Pelo nome, a resposta vem em
  segundos; pela foto, um modelo de visão local (Ollama) lê o texto e os compositores. As edições do MusicBrainz com as mesmas durações do CD entram
  na frente, depois os álbuns da Wikipédia (pt e en) com a lista de faixas; sem nenhum, a
  ficha fica com o que a foto mostra. `↗ MusicBrainz` abre o site para associar o disco à
  edição, e da próxima vez ele é reconhecido sozinho. Um CD já gravado que ficou sem dados
  ("Artista desconhecido") também tem o botão: escolha a edição, corrija o que precisar
  (artista, álbum, ano e, em cada faixa, título, artista e compositores; numa coletânea, o
  artista do álbum é "Vários"), e as tags, os nomes e a pasta mudam, sem
  mexer no áudio. Sem foto que sirva, `dados à mão` abre a mesma tela em branco.
- **Vinil → FLAC**: com uma interface de áudio USB ligada ao toca-discos (em ferramentas).
  - **Antes de gravar**, o medidor de nível mostra cada canal ao vivo, com a faixa
    amarela perto de 0 dB e o aviso de clipe, e um teste de nível sem gravar ajuda a
    acertar o ganho.
  - **A gravação** começa quando a agulha toca o disco. As pausas entre as músicas não
    param nada: ela para no "parar" ou sozinha, 5 s depois do tempo máximo de um lado de
    LP (30 min).
  - **Antes de tudo**, diga quantos lados (2 num LP, 4 num álbum duplo) e busque o disco:
    o celular pede a foto do selo de cada lado, na ordem (A, B, C…), e depois a capa, se
    quiser. Cada selo é recortado da foto e gira no player, no seu lado. Num vinil já no
    catálogo, `fotos dos selos` faz o mesmo.
  - **Os dados** vêm da busca pelo nome ou pelas fotos dos selos e da capa,
    no MusicBrainz, no Discogs e na Wikipédia. Um completa o outro: o ano, as músicas de cada lado, a capa e a
    ficha técnica (créditos do disco, de cada lado e de cada música).
  - **Ao concluir**, os lados viram `Lado A.flac`, `Lado B.flac`… (C, D… num álbum duplo),
    em 24 bits até 192 kHz. O silêncio antes da agulha e o sulco final são cortados.
  - **As músicas** não são divididas em arquivos, para não quebrar o lado: entram como
    marcas de tempo (um CUESHEET embutido no FLAC, que outros tocadores também leem). As
    marcas saem das durações da ficha, das pausas entre as músicas ou das quedas de
    volume.
  - **Depois**, "cortar silêncio" refaz o corte de um lado já gravado, e regravar um lado
    só troca a versão anterior no fim (a antiga vai para a lixeira).
- **Disco → ISO**: cópia exata de DVD ou disco de dados; "ignorar falhas" lê
  discos riscados com o ddrescue.
- **DVD → MKV**: sem perda (MakeMKV) ou recomprimido em H.265 (HandBrake). No DVD,
  `↓ gravar` oferece ISO, MKV ou os dois.
- O que você gravou com o ROKUON ganha o selo azul `主` (dono) no catálogo.

| ![A busca antes de gravar: pelo nome ou pelas fotos dos selos](docs/busca.png) | ![Gravando o lado A, com os dados do Discogs](docs/gravar-vinil.png) |
|---|---|

### Catalogar
- **Álbuns**: a sua pasta de músicas, um cartão por disco. A ficha técnica junta o
  MusicBrainz (achado pelo id ou pelo nome), outras edições do mesmo disco e as tags
  dos arquivos.
- **Ficha dos seus discos**: nos discos que você gravou (`主`), dá para completar a
  ficha com os créditos do disco ou de cada faixa. Fica num JSON por disco em
  `~/.local/share/rokuon/fichas/` e vale na frente do MusicBrainz.
- **Importar**: a pasta de um álbum em FLAC, ou os FLACs de dentro de uma ISO, com os
  nomes tirados das tags (`Músicas/<artista>/<álbum> (<ano>)/07 - <título>.flac`) e a
  capa embutida quando a pasta não tem uma.
- **Videoteca**: as ISOs e MKVs da pasta de vídeos, em cartões com título e ano e o
  pôster do filme, buscado na Wikipedia; importa de outro lugar.
- **Playlists** em `.m3u8` comuns, que qualquer tocador lê; random só nelas.
- **Busca**: `/` procura em álbum, artista, ano, faixas, selo, número de catálogo e
  créditos, sem ligar para acentos. Aceita termos como `ano:1970-1979`, `selo:`, `comp:`,
  `tipo:vinil`, `sem:capa`, `tam:>1gb` e `-palavra`. `f` troca o filtro rápido e `o` a
  ordem (artista, título, mais novos).
- Remover manda para a lixeira.

![A videoteca: um cartão por vídeo, com capa](docs/videoteca.png)

| Ficha técnica | Playlists |
|---|---|
| ![Ficha técnica](docs/ficha.png) | ![O + de cada faixa abre as playlists](docs/playlist.png) |

### Transmitir
- **Rádio para os amigos**: a caixinha `((·)) rádio`, embaixo da do drive, põe no ar o vinil
  ou o que toca no computador (CD, catálogo), em MP3 192 kbps, pela
  [Tailscale Funnel](https://tailscale.com/kb/1223/funnel): o link abre de qualquer lugar,
  sem os amigos instalarem nada.
- **Gravar no ar**: com a rádio do vinil ligada, dá para gravar os lados normalmente (e
  entrar no ar no meio de um); a rádio recebe uma cópia do som que nunca segura a gravação.
- **Um link por amigo**: escreva o nome, e o link e o QR aparecem só dessa vez (fica
  guardado só o hash, em `~/.config/rokuon/radio-amigos.json`). Tirar o amigo corta o som
  e o chat na hora.
- **A página** mostra a capa (ou o selo do lado que está gravando), o que toca, quem está
  ouvindo e um **chat**: cada mensagem leva o nome do link de quem mandou; as mensagens
  chegam no ROKUON como aviso, e você responde na janela da rádio.

| ![A rádio no ar, gravando o vinil, com o chat](docs/radio.png) | <img src="docs/radio-amigo.png" alt="A página que o amigo abre no celular" width="260"> |
|---|---|

## Do seu jeito

- **Idioma**: português, English ou 日本語 (em Configurações). O que vai gravado nos
  arquivos fica em português.
- **Temas**: 20 prontos (mainframe, VT220 âmbar, fósforo P1, ciano CRT…), dezenas de
  cores para bordas, fundo e texto, qualquer cor em `# hex` e "salvar tema atual".
- **Fonte**: Glass TTY VT220, IBM 3270, Spleen, GNU Unifont, OCR-A ou IBM Plex Mono, no tamanho
  escolhido (de 80% a 200%; na janela, também com Ctrl+= e Ctrl+-).
- **Layout**: as divisórias (e a borda do menu) se arrastam; F2, F3 e F4 recolhem
  menu, lista e capa; tudo cresce com a janela.
- **Busca por foto**: o modelo que lê as fotos (rápido 4B, melhor 8B, o padrão, ou o mais
  forte, 30B, que roda na memória e leva minutos).
- **Avisos**: em Configurações → avisos, escolha todos, nenhum ou só os marcados (player,
  ações, buscas, chat da rádio, avisos), em caixa ou numa barra no alto, na cor da paleta
  ou em vermelho, âmbar, verde ou azul. Os erros aparecem sempre.
- **Teclado ou mouse**: as setas andam pela tela inteira e tudo é clicável.
- **Manual** no estilo dos detonados antigos, em Ajuda.

![Temas e cores](docs/cores.png)

### Também no terminal

`disco` abre a mesma interface direto no terminal, com a capa desenhada em blocos.

![A interface no terminal](docs/terminal.png)

## Em desenvolvimento

Funciona, mas é novo ou ainda está em teste:

- **Vinil** (gravar e tocar): testado com poucos discos e uma interface de áudio só.
- **Busca por foto**: o modelo de visão local às vezes lê errado (um título sem o logo,
  nomes da contracapa tomados por faixas). Confira a ficha antes de concluir. O recorte
  do selo não acha selos pretos (aí o player usa a capa).
- **Discogs e Wikipédia no vinil**: num vinil que também está no MusicBrainz, a ficha
  técnica mostra os créditos de cada lado junto com os da primeira faixa.
- **Rádio**: o link público foi testado só de dentro da Tailscale, e gravar com a rádio no
  ar, só com arquivos no lugar da interface de áudio.
- **Manual** (Ajuda): ainda não fala do volume nem dos visuais novos.
- **Visuais, volume e mini player**: testados com sons de teste, ainda pouco com música de
  verdade. A tradução para o japonês precisa de revisão.
- **macOS**: beta (veja abaixo).

## Instalar

Baixe o `.deb` da [última versão](https://github.com/fdemacedof/rokuon/releases/latest) e:

```sh
sudo apt install ./rokuon_1.3_all.deb
```

Ou gere a partir do código:

```sh
dpkg-buildpackage -b -us -uc     # gera ../rokuon_<versão>_all.deb
sudo apt install ../rokuon_*_all.deb
```

As dependências estão em `debian/control` (Textual, GStreamer, GTK 3 e VTE, PIL,
fontes Glass TTY e IBM 3270, xorriso). Opcionais: VLC (assistir), HandBrake (MKV
menor), ddrescue (ignorar falhas), MakeMKV pelo Flatpak (MKV sem perda):

```sh
flatpak install --user flathub com.makemkv.MakeMKV
```

DVDs comerciais costumam ser criptografados (CSS): para tocá-los, instale também o
`libdvd-pkg`.

A busca por foto precisa do [Ollama](https://ollama.com) rodando no computador, com um
modelo de visão (sem ele, a busca fica só pelo nome):

```sh
ollama pull qwen3-vl:8b-instruct     # o padrão; o 4b-instruct é mais leve, o 30b-a3b-instruct lê melhor
```

O modelo se troca em Configurações → busca por foto. Outro endereço: variável
`ROKUON_OLLAMA` (padrão `http://127.0.0.1:11434`); `ROKUON_MODELO` passa por cima da
escolha.

A rádio precisa da [Tailscale](https://tailscale.com) com a Funnel ligada na sua rede (na
primeira vez, `sudo tailscale set --operator=$USER`). Ela usa a porta 10000 da Funnel.

A busca no Discogs precisa de uma chave da API ([discogs.com/settings/developers](https://www.discogs.com/settings/developers)):
a chave e o segredo de um app, ou um token pessoal, em `~/.config/rokuon/.env`:

```sh
DISCOGS_KEY=...
DISCOGS_SECRET=...
# ou, no lugar das duas, um token pessoal: DISCOGS_TOKEN=...
```

Sem a chave, o vinil é buscado só no MusicBrainz e na Wikipédia.

### macOS (beta)

Ainda em teste: escrito no Linux. No primeiro teste num Mac a janela abriu, mas o som e os
MKVs não tocavam; a correção está nesta versão e ainda não foi conferida num Mac. Precisa do
[Homebrew](https://brew.sh); em Macs com chip Apple (macOS 15 ou mais novo) as dependências vêm
prontas, em Macs Intel o GTK e o VTE são compilados na instalação (demora).

```sh
git clone https://github.com/fdemacedof/rokuon.git
cd rokuon
sh mac/instalar.sh     # GTK, VTE, GStreamer, libdiscid, fontes e os comandos rokuon e disco
rokuon
```

No Mac o CD de áudio é lido pelos AIFF que o sistema mostra no Finder (sem a correção de erros
do cdparanoia) e o id do disco vem do libdiscid. Se algo falhar, a janela guarda o erro em
`~/.cache/rokuon/janela.log`.

## Ligar o toca-discos

Toca-discos → pré de fono → interface de áudio USB → computador.

- **Cabos:** o RCA **branco** é o canal esquerdo (L, entrada 1) e o **vermelho** é o direito (R,
  entrada 2). Trocados, os lados do estéreo saem invertidos.
- **Pré de fono:** obrigatório (embutido no toca-discos, no amplificador ou à parte). Sem ele o
  som sai fraco, sem graves e com agudos exagerados.
- **Fio de terra** do toca-discos ligado no pré ou no amplificador, senão aparece um zumbido.
- **Entrada da interface em `line`.** Não use **Hi-Z** (`inst`), que é para guitarra e baixo:
  o sinal estoura. Deixe o **48 V** (phantom power) **desligado**: ele é só para microfones
  de condensador e pode estalar ou danificar o equipamento.
- **Ganho:** ajuste olhando o medidor do ROKUON, com a agulha no trecho mais alto do disco,
  sem chegar ao vermelho.
- **Disco mono:** a gravação é sempre estéreo; num disco mono os dois canais saem quase
  iguais. Se a interface tem uma chave **mono** que soma os canais na entrada, ligue-a só
  para discos mono (o ROKUON mostra se os dois ponteiros andam iguais) e desligue nos
  estéreo. Na dúvida, procure a edição mono do disco no MusicBrainz ou no Discogs: as
  durações das músicas diferem da estéreo.

## Uso

```sh
rokuon            # janela própria, com as capas em imagem
disco             # a mesma interface no terminal
disco --help      # linha de comando: info, rip-cd, ficha, foto, iso, mkv, importa-iso...
./rodar.sh        # no código: a interface com dados falsos, sem drive nem os seus arquivos
```

O `rodar.sh` usa a pasta `.sandbox`, gerada pelo `mock/gera.py`, com álbuns, vinis e vídeos
inventados, e um drive falso, que se troca com `mock/drive` (`mock/drive cd novo`,
`mock/drive dvd`...).

## Arquivos

| Arquivo     | O que é |
|-------------|---------|
| `disco`     | linha de comando e motor: drive, gravação, MusicBrainz, tocador, importação |
| `tui.py`    | interface (Textual) |
| `janela.py` | janela GTK com terminal VTE embutido: capas, disco girando e tela de CRT |
| `plataforma.py` | o que muda entre Linux e macOS: drive, lixeira, notificações, programas de fora |
| `idiomas.py` | inglês e japonês: as traduções e o manual |
| `mpris.py`  | os controles de mídia do sistema (MPRIS) |
| `mock/`, `rodar.sh` | testes da interface sem hardware: dados falsos, drive e backend falsos; `mock/confere_idiomas.py` confere as traduções |
| `mac/`      | instalação no macOS (beta) |
| `debian/`   | empacotamento, ícone, atalho e página de manual |

## Licença

GPL-3.0 ou posterior; veja [LICENSE](LICENSE). Os kanji do ícone são contornos da
fonte Noto Sans CJK JP (SIL Open Font License 1.1).

by フェリペ・フェレイラ
