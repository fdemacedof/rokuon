"""Os idiomas da interface: português (o idioma do código), inglês e japonês.

O texto em português é a chave: tr("tocar") devolve "play" ou "再生" (o que não está no catálogo
fica em português). O idioma vem da configuração e vale do começo ao fim do processo; trocar reinicia
a interface (veja Discos.escolhe_idioma no tui.py).

Três funções, porque o texto chega de três jeitos:
  tr / trn   o texto da própria interface
  msg        as frases prontas que o backend (disco) manda, com os dados no meio
  dado       o que vem gravado nas tags e fichas (papéis, "Faixa 3"): traduz só para mostrar.
             Nos arquivos e nas comparações do código continua em português.

Os dois primeiros catálogos são {"pt": ("en", "ja")}. mock/confere_idiomas.py confere que nada ficou
de fora.
"""
import json
import os
import re
from pathlib import Path

IDIOMAS = [("pt", "português"), ("en", "English"), ("ja", "日本語")]
_POS = {"en": 0, "ja": 1}
_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rokuon" / "config.json"


def _da_config():
    try:
        return json.loads(_CONFIG.read_text()).get("idioma", "pt")
    except (OSError, ValueError, AttributeError):
        return "pt"


_atual = "pt"


def define(idioma=None):
    """Muda o idioma do processo; sem argumento, relê o da configuração."""
    global _atual
    idioma = idioma or _da_config()
    _atual = idioma if idioma in _POS or idioma == "pt" else "pt"


def atual():
    return _atual


def _preenche(s, kw):
    return re.sub(r"\{(\w+)\}", lambda m: str(kw[m[1]]) if m[1] in kw else m[0], s) if kw else s


def tr(texto, **kw):
    par = TEXTOS.get(texto) if _atual != "pt" else None
    return _preenche(par[_POS[_atual]] if par else texto, kw)


def trn(um, varios, n, **kw):
    """Singular ou plural pelo n (que também entra no texto como {n})."""
    return tr(um if n == 1 else varios, n=n, **kw)


# ---------- o texto da interface ----------

TEXTOS = {
    'avisos': ('notifications', '通知'),
    'player: volume, ordem, aleatório': ('player: volume, order, shuffle', 'プレーヤー: 音量・順序・シャッフル'),
    'ações: link copiado, capa salva, lixeira': ('actions: link copied, cover saved, trash', '操作: リンクコピー・カバー保存・ゴミ箱'),
    'buscas: o que o rokuon está procurando': ('searches: what rokuon is looking up', '検索: ROKUON が調べていること'),
    'rádio: mensagens do chat': ('radio: chat messages', 'ラジオ: チャットのメッセージ'),
    'avisos: o que não pôde ser feito': ('warnings: what could not be done', '警告: できなかったこと'),
    'da paleta': ('from the palette', 'パレットの色'),
    'quais avisos aparecem. os erros aparecem sempre.': ('which notices appear. errors always appear.', '表示する通知を選びます。エラーは常に表示されます。'),
    'mostrar': ('show', '表示'),
    'só os marcados': ('only the checked', '選択したものだけ'),
    'nenhum': ('none', 'なし'),
    'aparecem em': ('shown as', '表示方法'),
    'caixa': ('box', 'ボックス'),
    'barra no alto': ('bar at the top', '上部のバー'),
    'cor': ('color', '色'),
    'testar': ('test', 'テスト'),
    'assim aparece um aviso.': ('this is how a notice looks.', '通知はこのように表示されます。'),
    # busca pelo nome
    "digitado": ("typed", "入力"),
    "buscando…": ("searching…", "検索中…"),
    "buscar por nome ou foto": ("search by name or photo", "名前か写真で検索"),
    "buscar o CD": ("search for the CD", "CD を検索"),
    "buscar o vinil": ("search for the record", "レコードを検索"),
    "buscar {x}": ("search for {x}", "{x} を検索"),
    "digite o álbum, o artista ou o código.": ("type the album, the artist or the code.", "アルバム、アーティスト、またはコードを入力してください。"),
    "procurando no MusicBrainz e na Wikipédia…": ("searching MusicBrainz and Wikipedia…", "MusicBrainz と Wikipedia を検索中…"),
    "procurando no MusicBrainz, no Discogs e na Wikipédia…": ("searching MusicBrainz, Discogs and Wikipedia…",
                                                              "MusicBrainz・Discogs・Wikipedia を検索中…"),
    "pelo nome, como está na capa. o código de barras ou o nº de catálogo acha a edição exata, quando o MusicBrainz tem.":
        ("by name, as on the cover. the barcode or catalog number finds the exact edition, when MusicBrainz has it.",
         "ジャケットに書かれている名前で。バーコードかカタログ番号があれば、MusicBrainz に登録されている場合、正確な版が見つかります。"),
    "ou pela foto: aponte a câmera do celular para o código, as fotos chegam aqui.":
        ("or by photo: point your phone's camera at the code, and the photos arrive here.",
         "または写真で: スマートフォンのカメラをコードに向けると、写真がここに届きます。"),
    "o MusicBrainz e a Wikipédia não acharam este disco: a ficha ficou com o que você digitou. tente outro nome, só o álbum ou a foto.":
        ("MusicBrainz and Wikipedia didn't find this disc: the record has what you typed. try another name, just the album, or the photo.",
         "MusicBrainz と Wikipedia でこのディスクは見つかりませんでした。入力した内容で登録しました。別の名前、アルバム名だけ、または写真で試してください。"),
    "nenhuma edição achada: a ficha ficou com o que você digitou.": ("no edition found: the record has what you typed.",
                                                                     "版が見つかりませんでした。入力した内容で登録しました。"),
    "artista (opcional)": ("artist (optional)", "アーティスト(任意)"),
    "código de barras ou nº de catálogo (opcional)": ("barcode or catalog number (optional)", "バーコードまたはカタログ番号(任意)"),
    "buscar pelo nome": ("search by name", "名前で検索"),
    "✓ buscar pelas fotos": ("✓ search by photos", "✓ 写真で検索"),
    # MakeMKV e Discogs (só no repo principal)
    "Discogs": ("Discogs", "Discogs"),
    "lendo a foto e procurando no MusicBrainz, no Discogs e na Wikipédia…":
        ("reading the photo and searching MusicBrainz, Discogs and Wikipedia…",
         "写真を読み取り、MusicBrainz・Discogs・Wikipedia を検索中…"),
    "sem MKV sem perda": ("no lossless MKV", "ロスレス MKV は使えません"),
    "sem MKV menor": ("no smaller MKV", "小さい MKV は使えません"),
    "escolha pelo menos um título.": ("choose at least one title.", "タイトルを1つ以上選んでください。"),
    "escolha a origem e leia os títulos.": ("choose the source and read the titles.", "ソースを選び、タイトルを読み込んでください。"),
    "sem perda (MakeMKV)": ("lossless (MakeMKV)", "ロスレス (MakeMKV)"),
    "menor, H.265 (HandBrake)": ("smaller, H.265 (HandBrake)", "小さく、H.265 (HandBrake)"),
    "ler títulos": ("read titles", "タイトルを読む"),
    "converte só o título mais longo, com todos os áudios e legendas.":
        ("converts only the longest title, with all audio tracks and subtitles.",
         "最も長いタイトルのみを変換します。音声と字幕はすべて含まれます。"),
    "aperte ler títulos para ver o que há no disco.": ("press read titles to see what is on the disc.",
                                                      "「タイトルを読む」を押すと、ディスクの内容が表示されます。"),
    "lendo os títulos... uma ISO leva segundos; o disco, até um minuto.":
        ("reading the titles... an ISO takes seconds; the disc, up to a minute.",
         "タイトルを読み込み中... ISO なら数秒、ディスクなら最大1分かかります。"),
    "nenhuma": ("none", "なし"),
    "filme": ("movie", "本編"),
    "áudio: {x}": ("audio: {x}", "音声: {x}"),
    "legendas: {x}": ("subtitles: {x}", "字幕: {x}"),
    "{n} título com 10 minutos ou mais. Já vem marcado.": ("{n} title of 10 minutes or more. It is already selected.",
                                                          "10分以上のタイトルが{n}本あります。選択済みです。"),
    "{n} títulos com 10 minutos ou mais. O mais longo já vem marcado.":
        ("{n} titles of 10 minutes or more. The longest is already selected.",
         "10分以上のタイトルが{n}本あります。最も長いものは選択済みです。"),
    # menu
    "reproduzir": ("play", "再生"),
    "disco no drive": ("disc in drive", "ドライブのディスク"),
    "catálogo": ("catalog", "カタログ"),
    "álbuns": ("albums", "アルバム"),
    "videoteca": ("video library", "ビデオライブラリ"),
    "ferramentas": ("tools", "ツール"),
    "CD → FLAC": ("CD → FLAC", "CD → FLAC"),
    "vinil → FLAC": ("vinyl → FLAC", "レコード → FLAC"),
    "disco → ISO": ("disc → ISO", "ディスク → ISO"),
    "DVD → MKV": ("DVD → MKV", "DVD → MKV"),
    "programas": ("programs", "プログラム"),
    "configurações": ("settings", "設定"),
    "cores": ("colors", "色"),
    "fonte": ("font", "フォント"),
    "idioma": ("language", "言語"),
    "ajuda": ("help", "ヘルプ"),
    "tocando agora": ("now playing", "再生中"),
    "importar": ("import", "インポート"),
    "playlists": ("playlists", "プレイリスト"),
    "criar": ("create", "作成"),
    # visualização do player
    "barras do áudio": ("audio bars", "オーディオバー"),
    "disco girando": ("spinning disc", "回転ディスク"),
    "nenhuma": ("none", "なし"),
    # teclas
    "anterior": ("previous", "前へ"),
    "próxima": ("next", "次へ"),
    "volta 10 s": ("back 10 s", "10秒戻る"),
    "avança 10 s": ("forward 10 s", "10秒進む"),
    "parar": ("stop", "停止"),
    "aleatório": ("shuffle", "シャッフル"),
    "reler": ("reload", "再読込"),
    "ejetar": ("eject", "取り出し"),
    "cancelar tarefa": ("cancel task", "タスク中止"),
    "menu": ("menu", "メニュー"),
    "tocando": ("playing", "再生中"),
    "menu lateral": ("side menu", "サイドメニュー"),
    "lista de álbuns": ("album list", "アルバム一覧"),
    "capa": ("cover", "ジャケット"),
    "sair": ("quit", "終了"),
    "abrir": ("open", "開く"),
    "remover": ("remove", "削除"),
    "tocar daqui": ("play from here", "ここから再生"),
    "só esta": ("only this", "この曲のみ"),
    "playlist": ("playlist", "プレイリスト"),
    "trocar capa": ("change cover", "ジャケット変更"),
    "voltar": ("back", "戻る"),
    "subir": ("move up", "上へ"),
    "descer": ("move down", "下へ"),
    "visualização": ("visualization", "ビジュアル"),
    "fechar": ("close", "閉じる"),
    "mini player": ("mini player", "ミニプレーヤー"),
    "[ mini ]": ("[ mini ]", "[ ミニ ]"),
    "coloque um CD de áudio para usar esta ferramenta.": ("insert an audio CD to use this tool.", "このツールを使うには音楽CDを入れてください。"),
    "coloque um DVD ou disco de dados para usar esta ferramenta.": ("insert a DVD or data disc to use this tool.", "このツールを使うには DVD またはデータディスクを入れてください。"),
    "playlist vazia: use o + nas faixas de um álbum para adicionar.": ("empty playlist: use the + on an album's tracks to add music.", "空のプレイリストです。アルバムのトラックの + で追加できます。"),
    "buscar": ("search", "検索"),
    "ordenar": ("sort", "並べ替え"),
    "buscar: álbum, artista, faixa": ("search: album, artist, track", "検索: アルバム、アーティスト、曲"),
    "buscar: título, ano": ("search: title, year", "検索: タイトル、年"),
    "{a} de {b}": ("{a} of {b}", "{a} / {b}"),
    "nada encontrado": ("nothing found", "見つかりません"),
    "ordem: {x}": ("order: {x}", "並び順: {x}"),
    "título": ("title", "タイトル"),
    "volume": ("volume", "音量"),
    "volume: {n}%": ("volume: {n}%", "音量: {n}%"),
    "vol {n}": ("vol {n}", "音量 {n}"),
    "a seguir: {x}": ("next: {x}", "次: {x}"),
    "cascata": ("waterfall", "ウォーターフォール"),
    "créditos": ("credits", "クレジット"),
    "medidores VU": ("VU meters", "VUメーター"),
    "fita": ("tape reels", "テープリール"),
    "sem créditos para este disco.": ("no credits for this disc.", "このディスクのクレジットはありません。"),
    "filtrar": ("filter", "絞り込み"),
    "todos": ("all", "すべて"),
    "vinil": ("vinyl", "レコード"),
    "sem capa": ("no cover", "ジャケットなし"),
    "sem pôster": ("no poster", "ポスターなし"),
    "sem dados": ("no data", "データなし"),
    "ex.: ano:197 selo:nome tipo:vinil -palavra": ("e.g. year:197 label:name type:vinyl -word", "例: 年:197 レーベル:名前 形式:レコード -語"),
    "ex.: ano:199 tipo:iso tam:>1gb -palavra": ("e.g. year:199 type:iso size:>1gb -word", "例: 年:199 形式:iso サイズ:>1gb -語"),
    "nada tocando.": ("nothing is playing.", "再生中の曲はありません。"),
    # capa e painéis
    "[dim]↑ inserir capa[/]": ("[dim]↑ add cover[/]", "[dim]↑ ジャケットを追加[/]"),
    "tocar": ("play", "再生"),
    "ficha técnica": ("credits", "クレジット"),
    "+ playlist": ("+ playlist", "+ プレイリスト"),
    "buscar por foto": ("search by photo", "写真で検索"),
    "dados à mão": ("enter by hand", "手動で入力"),
    "↗ MusicBrainz": ("↗ MusicBrainz", "↗ MusicBrainz"),
    "cortar silêncio": ("trim silence", "無音をカット"),
    "▶ assistir": ("▶ watch", "▶ 視聴"),
    "versão {v}": ("version {v}", "バージョン {v}"),
    # EditaFicha
    "disco inteiro": ("whole disc", "ディスク全体"),
    "ficha de {x}": ("credits for {x}", "{x} のクレジット"),
    "o que você escrever aparece na ficha e no player, na frente do MusicBrainz.":
        ("what you write appears in the credits and the player, ahead of MusicBrainz.",
         "入力した内容は MusicBrainz より優先して、クレジットとプレーヤーに表示されます。"),
    "papel (composição, piano, produção...)": ("role (composition, piano, production...)", "役割(作曲、ピアノ、プロデュース…)"),
    "nomes": ("names", "名前"),
    "adicionar": ("add", "追加"),
    "disco": ("disc", "ディスク"),
    "faixa {n}": ("track {n}", "トラック {n}"),
    "escreva o papel e os nomes.": ("enter the role and the names.", "役割と名前を入力してください。"),
    # DadosDaFoto
    "MusicBrainz": ("MusicBrainz", "MusicBrainz"),
    "Wikipédia": ("Wikipedia", "Wikipedia"),
    "lido da foto": ("read from photo", "写真から読取"),
    "à mão": ("by hand", "手動"),
    "dados para {x}": ("data for {x}", "{x} のデータ"),
    "as tags e os nomes dos arquivos mudam; o áudio fica igual. a pasta passa a ser artista/álbum (ano).":
        ("tags and file names change; the audio stays the same. the folder becomes artist/album (year).",
         "タグとファイル名は変わりますが、音声はそのままです。フォルダは アーティスト/アルバム (年) になります。"),
    "artista": ("artist", "アーティスト"),
    "álbum": ("album", "アルバム"),
    "ano": ("year", "年"),
    "Faixa {k}": ("Track {k}", "トラック {k}"),
    "compositores": ("composers", "作曲者"),
    "aplicar": ("apply", "適用"),
    "durações a ±{d} s": ("durations within ±{d} s", "長さの差 ±{d} 秒"),
    "a ficha técnica vem do MusicBrainz": ("the credits come from MusicBrainz", "クレジットは MusicBrainz から取得"),
    "título vazio fica \"Faixa N\"; artista vazio, o do álbum":
        ("an empty title stays \"Faixa N\" in the tags; an empty artist uses the album's",
         "空のタイトルはタグでは \"Faixa N\" になり、空のアーティストはアルバムのものになります"),
    "escreva o artista e o álbum.": ("enter the artist and the album.", "アーティストとアルバムを入力してください。"),
    "o ano tem 4 dígitos.": ("the year has 4 digits.", "年は4桁で入力してください。"),
    # FotoCelular
    "aponte a câmera do celular para o código: as fotos chegam aqui.":
        ("point your phone's camera at the code: the photos arrive here.",
         "スマートフォンのカメラでコードを読み取ると、写真がここに届きます。"),
    "abrindo…": ("opening…", "開いています…"),
    "aguardando fotos…": ("waiting for photos…", "写真を待っています…"),
    "▦ ou escolha arquivos do computador": ("▦ or choose files from the computer", "▦ またはパソコンのファイルを選択"),
    "[dim]instale o qrencode para ver o código (sudo apt install qrencode)[/]":
        ("[dim]install qrencode to see the code (sudo apt install qrencode)[/]",
         "[dim]コードを表示するには qrencode をインストールしてください (sudo apt install qrencode)[/]"),
    "ou abra {x}": ("or open {x}", "または {x} を開く"),
    "não abriu? libere no firewall: sudo ufw allow {p}/tcp":
        ("didn't open? allow it in the firewall: sudo ufw allow {p}/tcp",
         "開かない場合はファイアウォールで許可してください: sudo ufw allow {p}/tcp"),
    "1 foto chegou": ("1 photo arrived", "写真が1枚届きました"),
    "{n} fotos chegaram": ("{n} photos arrived", "写真が{n}枚届きました"),
    "[b]{x}[/b]. tire mais ou toque em buscar.": ("[b]{x}[/b]. take more or tap search.", "[b]{x}[/b]。さらに撮影するか、検索を押してください。"),
    "[dim]erro: {x}[/]": ("[dim]error: {x}[/]", "[dim]エラー: {x}[/]"),
    # diálogos
    "ok": ("ok", "OK"),
    "nome da nova playlist": ("new playlist name", "新しいプレイリスト名"),
    "{g}você gravou este disco: complete a ficha com o que souber.":
        ("{g}you recorded this disc: fill in the credits with what you know.",
         "{g}このディスクはあなたが録音しました。わかる範囲でクレジットを入力してください。"),
    "editar ficha": ("edit credits", "クレジットを編集"),
    "[dim]fontes: você, MusicBrainz e as tags dos arquivos   esc fecha[/]":
        ("[dim]sources: you, MusicBrainz and the file tags   esc closes[/]",
         "[dim]情報源: あなた、MusicBrainz、ファイルのタグ   esc で閉じる[/]"),
    "[b]em todas as faixas[/b]": ("[b]on all tracks[/b]", "[b]全トラック共通[/b]"),
    "[b]faixa a faixa[/b]": ("[b]track by track[/b]", "[b]トラック別[/b]"),
    "[b]ficha técnica[/b]": ("[b]credits[/b]", "[b]クレジット[/b]"),
    # página do disco
    "drive": ("drive", "ドライブ"),
    "↓ gravar": ("↓ rip", "↓ 取り込み"),
    "ISO + MKV": ("ISO + MKV", "ISO + MKV"),
    "videoteca vazia": ("video library is empty", "ビデオライブラリは空です"),
    "insira um disco para gravar ↓": ("insert a disc to rip ↓", "取り込むディスクを入れてください ↓"),
    "↑ importar": ("↑ import", "↑ インポート"),
    "catálogo vazio": ("catalog is empty", "カタログは空です"),
    "+ criar": ("+ create", "+ 作成"),
    "random": ("shuffle", "シャッフル"),
    "renomear": ("rename", "名前変更"),
    # CD → FLAC
    "edição": ("edition", "エディション"),
    "coloque um CD de áudio": ("insert an audio CD", "音楽CDを入れてください"),
    "ejetar no fim": ("eject when done", "完了後に取り出す"),
    "todas / nenhuma": ("all / none", "すべて / なし"),
    # vinil
    "entrada": ("input", "入力"),
    "nenhuma entrada de áudio": ("no audio input", "音声入力がありません"),
    "qualidade": ("quality", "音質"),
    "filtro subsônico": ("subsonic filter", "サブソニックフィルター"),
    "corta o ronco abaixo de 20 Hz (empeno do disco, motor)":
        ("cuts rumble below 20 Hz (warped disc, motor)", "20 Hz 以下のランブルをカット(盤の反り、モーター)"),
    "↺ testar o nível de novo": ("↺ test the level again", "↺ レベルを再テスト"),
    "lados": ("sides", "面数"),
    "gravar": ("record", "録音"),
    "{n}  (1 disco)": ("{n}  (1 disc)", "{n}  (1枚)"),
    "{n}  ({d} discos)": ("{n}  ({d} discs)", "{n}  ({d}枚)"),
    "● gravar": ("● record", "● 録音"),
    "■ parar": ("■ stop", "■ 停止"),
    "✓ concluir": ("✓ finish", "✓ 完了"),
    "descartar tudo": ("discard all", "すべて破棄"),
    "24 bits · 96 kHz": ("24 bits · 96 kHz", "24ビット · 96 kHz"),
    "24 bits · 48 kHz": ("24 bits · 48 kHz", "24ビット · 48 kHz"),
    "16 bits · 44,1 kHz (como o CD)": ("16 bits · 44.1 kHz (like a CD)", "16ビット · 44.1 kHz (CD相当)"),
    "Interface USB de teste (mock)": ("USB test interface (mock)", "USBテストインターフェース (mock)"),
    "Placa interna (mock)": ("Internal card (mock)", "内蔵カード (mock)"),
    # ISO e MKV
    "ignorar falhas": ("ignore errors", "エラーを無視"),
    "pula os trechos riscados, volta neles no fim e retoma se parar; mais lento":
        ("skips scratched areas, returns to them at the end and resumes if stopped; slower",
         "傷のある部分を飛ばし、最後に再試行します。中断しても再開できますが、低速です"),
    "origem": ("source", "入力元"),
    "nenhum DVD ou ISO": ("no DVD or ISO", "DVD も ISO もありません"),
    "converter": ("convert", "変換"),
    "converte só o título mais longo, em H.265 (HandBrake), com todos os áudios e legendas.":
        ("converts only the longest title, to H.265 (HandBrake), with all audio tracks and subtitles.",
         "最も長いタイトルのみを H.265 に変換します (HandBrake)。音声と字幕はすべて含まれます。"),
    "verificar de novo": ("check again", "再確認"),
    # cores
    "temas": ("themes", "テーマ"),
    "bordas": ("borders", "枠線"),
    "fundo": ("background", "背景"),
    "texto": ("text", "文字"),
    "tela de tubo": ("CRT screen", "ブラウン管"),
    "desligada": ("off", "オフ"),
    "suave": ("soft", "弱"),
    "média": ("medium", "中"),
    "forte": ("strong", "強"),
    "tamanho": ("size", "サイズ"),
    "[b]+[/b] salvar tema atual": ("[b]+[/b] save current theme", "[b]+[/b] 現在のテーマを保存"),
    "tema {x} salvo.": ("theme {x} saved.", "テーマ {x} を保存しました。"),
    "nome:": ("name:", "名前:"),
    "remover tema {x}?": ("remove theme {x}?", "テーマ {x} を削除しますか?"),
    "fundo borda texto destaque:": ("background border text highlight:", "背景 枠線 文字 強調:"),
    "erro: cor inválida ({x}); use #rrggbb.": ("error: invalid color ({x}); use #rrggbb.", "エラー: 無効な色です ({x})。#rrggbb で入力してください。"),
    "erro: um tema tem quatro cores (fundo, borda, texto, destaque).":
        ("error: a theme has four colors (background, border, text, highlight).", "エラー: テーマには4色(背景、枠線、文字、強調)が必要です。"),
    "erro: uma cor só, como #e0a526.": ("error: just one color, like #e0a526.", "エラー: #e0a526 のように1色だけ入力してください。"),
    "erro: {x}": ("error: {x}", "エラー: {x}"),
    "borda:": ("border:", "枠線:"),
    "fundo:": ("background:", "背景:"),
    "texto:": ("text:", "文字:"),
    # fonte e idioma
    "{nome}  [dim](não instalada: {como})[/]": ("{nome}  [dim](not installed: {como})[/]", "{nome}  [dim](未インストール: {como})[/]"),
    "rodando no terminal, vale a fonte do terminal: esta escolha muda a janela do ROKUON (atalho ROKUON ou comando rokuon).":
        ("running in the terminal, the terminal's font applies: this choice changes the ROKUON window (ROKUON shortcut or rokuon command).",
         "ターミナルではターミナルのフォントが使われます。この設定は ROKUON のウィンドウ(ROKUON ショートカットまたは rokuon コマンド)に適用されます。"),
    "enter troca o idioma. a interface reinicia e abre de novo aqui.":
        ("enter changes the language. the interface restarts and reopens here.",
         "Enter で言語を変更します。インターフェースが再起動し、この画面に戻ります。"),
    "pare a gravação antes de trocar o idioma.": ("stop recording before changing the language.", "言語を変更する前に録音を停止してください。"),
    # drive
    "♪ CD de áudio, {n} faixas. Identificando no MusicBrainz...":
        ("♪ audio CD, {n} tracks. identifying on MusicBrainz...", "♪ 音楽CD、{n}トラック。MusicBrainz で確認中..."),
    "disco: {x}": ("disc: {x}", "ディスク: {x}"),
    "bandeja aberta.": ("tray open.", "トレイが開いています。"),
    "lendo": ("reading", "読取中"),
    "drive não detectado.": ("drive not detected.", "ドライブが検出されません。"),
    "drive vazio. coloque um CD ou DVD para tocar.": ("drive empty. insert a CD or DVD to play.", "ドライブは空です。再生する CD または DVD を入れてください。"),
    "sem rótulo": ("no label", "ラベルなし"),
    "o CD saiu do drive.": ("the CD left the drive.", "CD がドライブから取り出されました。"),
    "precisa de {a}, há {b} livres": ("needs {a}, {b} free", "必要: {a}、空き: {b}"),
    "CD de áudio": ("audio CD", "音楽CD"),
    "DVD no drive: {x}": ("DVD in drive: {x}", "ドライブの DVD: {x}"),
    "no drive": ("in drive", "ドライブ内"),
    # fotos
    "lendo a foto…": ("reading the photo…", "写真を読取中…"),
    "fotos de {x}": ("photos of {x}", "{x} の写真"),
    "capa, contracapa, encarte ou o disco": ("cover, back cover, booklet or the disc", "表紙、裏表紙、ブックレットまたはディスク"),
    "fotos do CD": ("CD photos", "CD の写真"),
    "fotos do vinil": ("vinyl photos", "レコードの写真"),
    "capa, contracapa ou o selo do disco": ("cover, back cover or the disc label", "表紙、裏表紙またはレーベル"),
    "solte fotos em JPEG, PNG ou WebP.": ("drop JPEG, PNG or WebP photos.", "JPEG、PNG、WebP の写真をドロップしてください。"),
    "coloque o CD no drive para buscar pela foto.": ("put the CD in the drive to search by photo.", "写真で検索するには CD をドライブに入れてください。"),
    "a busca por foto precisa do Ollama rodando, com o modelo {m}.":
        ("photo search needs Ollama running, with the {m} model.", "写真検索には、モデル {m} で動作中の Ollama が必要です。"),
    "no máximo {n} fotos: ficaram as primeiras.": ("{n} photos at most: the first ones were kept.", "写真は最大{n}枚です。最初の写真を使用します。"),
    "lendo a foto e procurando no MusicBrainz…": ("reading the photo and searching MusicBrainz…", "写真を読み取り、MusicBrainz を検索中…"),
    "lendo a foto e procurando no MusicBrainz e na Wikipédia…":
        ("reading the photo and searching MusicBrainz and Wikipedia…", "写真を読み取り、MusicBrainz と Wikipedia を検索中…"),
    "1 edição do MusicBrainz confere com o disco.": ("1 MusicBrainz edition matches the disc.", "MusicBrainz の1エディションがディスクと一致しました。"),
    "{n} edições do MusicBrainz conferem com o disco: escolha em CD → FLAC, na edição.":
        ("{n} MusicBrainz editions match the disc: choose one in CD → FLAC, under edition.",
         "MusicBrainz の{n}エディションがディスクと一致しました。CD → FLAC のエディションで選択してください。"),
    "o MusicBrainz não tem este disco, mas a Wikipédia tem: escolha em CD → FLAC, na edição.":
        ("MusicBrainz doesn't have this disc, but Wikipedia does: choose it in CD → FLAC, under edition.",
         "MusicBrainz にはありませんが、Wikipedia にあります。CD → FLAC のエディションで選択してください。"),
    "o MusicBrainz e a Wikipédia não têm este disco: a ficha ficou com o que a foto mostra.":
        ("neither MusicBrainz nor Wikipedia has this disc: the record uses what the photo shows.",
         "MusicBrainz にも Wikipedia にもありません。写真から読み取った内容を使用します。"),
    " a foto mostra {a} faixas e o CD tem {b}: os títulos ficaram de fora.":
        (" the photo shows {a} tracks and the CD has {b}: the titles were left out.", " 写真は{a}トラック、CD は{b}トラックのため、タイトルは使用していません。"),
    "a foto mostra {a} faixas e o CD tem {b}: os títulos lidos ficaram de fora.":
        ("the photo shows {a} tracks and the CD has {b}: the titles read were left out.", "写真は{a}トラック、CD は{b}トラックのため、読み取ったタイトルは使用していません。"),
    "dados de {x}": ("data for {x}", "{x} のデータ"),
    "no site, procure {a} - {b} e escolha esta edição: da próxima vez o CD é reconhecido sozinho.":
        ("on the site, search for {a} - {b} and choose this edition: next time the CD is recognized automatically.",
         "サイトで {a} - {b} を検索し、このエディションを選択してください。次回から CD が自動で認識されます。"),
    # biblioteca
    "1 faixa": ("1 track", "1曲"),
    "{n} faixas": ("{n} tracks", "{n}曲"),
    "1 lado": ("1 side", "1面"),
    "{n} lados": ("{n} sides", "{n}面"),
    "calculando": ("calculating", "計算中"),
    "importar de onde?": ("import from where?", "どこからインポートしますか?"),
    "pasta": ("folder", "フォルダ"),
    "importar álbum": ("import album", "アルバムをインポート"),
    "essa pasta já está no catálogo.": ("that folder is already in the catalog.", "そのフォルダはすでにカタログにあります。"),
    "nenhum FLAC em {x}.": ("no FLAC in {x}.", "{x} に FLAC がありません。"),
    "importando 1 faixa...": ("importing 1 track...", "1曲をインポート中..."),
    "importando {n} faixas...": ("importing {n} tracks...", "{n}曲をインポート中..."),
    "1 faixa no catálogo.": ("1 track in the catalog.", "1曲をカタログに追加しました。"),
    "{n} faixas no catálogo.": ("{n} tracks in the catalog.", "{n}曲をカタログに追加しました。"),
    "nenhum álbum ainda": ("no albums yet", "アルバムはまだありません"),
    "os FLACs de {x} aparecem aqui. Extraia um CD em Ferramentas → CD → FLAC.":
        ("the FLACs in {x} appear here. rip a CD in Tools → CD → FLAC.",
         "{x} の FLAC がここに表示されます。ツール → CD → FLAC で CD を取り込めます。"),
    "arquivo não encontrado": ("file not found", "ファイルが見つかりません"),
    # escolher arquivo e capa
    "caminho da pasta": ("folder path", "フォルダのパス"),
    "caminho do arquivo ({x})": ("file path ({x})", "ファイルのパス ({x})"),
    "caminho da imagem (JPEG ou PNG)": ("image path (JPEG or PNG)", "画像のパス (JPEG または PNG)"),
    "Imagens": ("Images", "画像"),
    "use uma imagem JPEG ou PNG.": ("use a JPEG or PNG image.", "JPEG または PNG の画像を使用してください。"),
    "capa salva em {x}": ("cover saved to {x}", "ジャケットを {x} に保存しました"),
    "capa de {x}": ("cover of {x}", "{x} のジャケット"),
    # tocador
    "erro: tocador sem resposta.": ("error: player not responding.", "エラー: プレーヤーが応答しません。"),
    "erro: tocador parou; confira o GStreamer.": ("error: player stopped; check GStreamer.", "エラー: プレーヤーが停止しました。GStreamer を確認してください。"),
    "erro: {x} ({y})": ("error: {x} ({y})", "エラー: {x} ({y})"),
    "drive em utilização; espere concluir a {x} para reproduzir.":
        ("drive in use; wait for the {x} to finish before playing.", "ドライブは使用中です。{x}が終わるまでお待ちください。"),
    "lado {x}": ("side {x}", "{x}面"),
    "o disco virou.  [b]▶[/b] toca o lado {x}": ("the disc flipped.  [b]▶[/b] plays side {x}", "盤を裏返しました。 [b]▶[/b] で{x}面を再生"),
    "random 入": ("shuffle 入", "シャッフル 入"),
    "random 切": ("shuffle 切", "シャッフル 切"),
    "random 入 ON": ("shuffle 入 ON", "シャッフル 入 ON"),
    "random 切 OFF": ("shuffle 切 OFF", "シャッフル 切 OFF"),
    "lado {x} · ▶ para tocar": ("side {x} · ▶ to play", "{x}面 · ▶ で再生"),
    "o arquivo desta faixa não existe mais.": ("this track's file no longer exists.", "このトラックのファイルはもうありません。"),
    # playlists
    "nenhuma playlist": ("no playlists", "プレイリストはありません"),
    "1 faixa sem arquivo": ("1 track without a file", "ファイルのない曲: 1"),
    "{n} faixas sem arquivo": ("{n} tracks without a file", "ファイルのない曲: {n}"),
    "já existe a playlist {x}.": ("playlist {x} already exists.", "プレイリスト {x} はすでにあります。"),
    "{x} foi para a lixeira.": ("{x} went to the trash.", "{x} をゴミ箱に移動しました。"),
    "remover playlist {x}? (não deleta os arquivos fonte)": ("remove playlist {x}? (source files are not deleted)", "プレイリスト {x} を削除しますか? (元のファイルは削除されません)"),
    "o álbum {x}": ("the album {x}", "アルバム {x}"),
    "faixas do CD entram em playlists depois de extraídas.": ("CD tracks can join playlists after they're ripped.", "CD のトラックは取り込み後にプレイリストへ追加できます。"),
    "adicionar {x} a:": ("add {x} to:", "{x} の追加先:"),
    "[b]+[/b] nova playlist": ("[b]+[/b] new playlist", "[b]+[/b] 新しいプレイリスト"),
    "já estava em {x}.": ("already in {x}.", "すでに {x} にあります。"),
    "{n} faixas em {x}.": ("{n} tracks in {x}.", "{n}曲を {x} に追加しました。"),
    "Adicionada a {x}.": ("added to {x}.", "{x} に追加しました。"),
    # tarefas e confirmações
    "você escolheu cancelar; arquivo incompleto fica guardado para retomar, confirma?":
        ("you chose to cancel; the incomplete file is kept so you can resume. confirm?", "中止します。未完成のファイルは再開用に保存されます。よろしいですか?"),
    "você escolheu cancelar; arquivo incompleto será apagado, confirma?":
        ("you chose to cancel; the incomplete file will be deleted. confirm?", "中止します。未完成のファイルは削除されます。よろしいですか?"),
    "continuar": ("continue", "続ける"),
    "gravando o lado {x}. o que já foi gravado fica salvo.": ("recording side {x}. what's been recorded stays saved.", "{x}面を録音中です。録音済みの部分は保存されます。"),
    "parar e sair": ("stop and quit", "停止して終了"),
    "tarefa em andamento; todo progresso será perdido.": ("task in progress; all progress will be lost.", "タスクを実行中です。進行状況はすべて失われます。"),
    "conversão": ("conversion", "変換"),
    "importação": ("import", "インポート"),
    "montagem do vinil": ("vinyl assembly", "レコードの作成"),
    "corte do silêncio": ("silence trim", "無音カット"),
    "gravação": ("recording", "録音"),
    "espere a tarefa terminar ou cancele com F9.": ("wait for the task to finish or cancel with F9.", "タスクの完了を待つか、F9 で中止してください。"),
    "importando {x}": ("importing {x}", "{x} をインポート中"),
    "importar ISO ou MKV": ("import ISO or MKV", "ISO または MKV をインポート"),
    "importar ISO de música": ("import music ISO", "音楽 ISO をインポート"),
    "cortando o silêncio de {x}": ("trimming the silence of {x}", "{x} の無音をカット中"),
    "cada lado é medido, e sai o silêncio antes de a agulha arranhar o disco e depois da última música. as marcas das músicas acompanham. os arquivos antigos vão para a lixeira.":
        ("each side is measured, and the silence before the needle drops and after the last song is removed. the song markers follow. the old files go to the trash.",
         "各面を測定し、針を落とす前と最後の曲の後の無音を削除します。曲の位置も合わせて調整され、古いファイルはゴミ箱に移動します。"),
    "cortar": ("trim", "カット"),
    "remover {x}? os arquivos vão para a lixeira.": ("remove {x}? the files go to the trash.", "{x} を削除しますか? ファイルはゴミ箱に移動します。"),
    "remover {x}? o arquivo vai para a lixeira.": ("remove {x}? the file goes to the trash.", "{x} を削除しますか? ファイルはゴミ箱に移動します。"),
    "VLC não abriu.": ("VLC didn't open.", "VLC を開けませんでした。"),
    "abrindo no VLC...": ("opening in VLC...", "VLC で開いています..."),
    "escolha pelo menos uma faixa.": ("choose at least one track.", "少なくとも1トラックを選択してください。"),
    "gravando 1 faixa": ("ripping 1 track", "1曲を取り込み中"),
    "gravando {n} faixas": ("ripping {n} tracks", "{n}曲を取り込み中"),
    "gravando {x}.iso": ("ripping {x}.iso", "{x}.iso を作成中"),
    "drive vazio": ("drive empty", "ドライブは空です"),
    "escolha uma origem.": ("choose a source.", "入力元を選択してください。"),
    "convertendo para MKV": ("converting to MKV", "MKV に変換中"),
    "CD parado para liberar o drive.": ("CD stopped to free the drive.", "ドライブを空けるため CD を停止しました。"),
    "começando": ("starting", "開始中"),
    "a tarefa parou de repente": ("the task stopped suddenly", "タスクが突然停止しました"),
    "tarefa cancelada.": ("task canceled.", "タスクを中止しました。"),
    "total": ("total", "全体"),
    "etapa": ("step", "段階"),
    "完了 concluído": ("完了 done", "完了"),
    "中止 cancelado": ("中止 canceled", "中止"),
    "エラー erro": ("エラー error", "エラー"),
    # vinil: gravação
    "a entrada escolhida não está ligada: usando {x}.": ("the chosen input isn't connected: using {x}.", "選択した入力は接続されていません。{x} を使用します。"),
    "lado {x} gravado: {y}.": ("side {x} recorded: {y}.", "{x}面を録音しました: {y}。"),
    " parou sozinho, no tempo máximo de um lado.": (" it stopped by itself, at the maximum time for a side.", " 片面の最大時間に達したため自動停止しました。"),
    " clipou em 1 momento: baixe o ganho e grave de novo.": (" clipped once: lower the gain and record again.", " 1回クリップしました。ゲインを下げて録音し直してください。"),
    " clipou em {n} momentos: baixe o ganho e grave de novo.": (" clipped {n} times: lower the gain and record again.", " {n}回クリップしました。ゲインを下げて録音し直してください。"),
    "a gravação do lado {x} parou.": ("the recording of side {x} stopped.", "{x}面の録音が停止しました。"),
    "[dim]medidor desligado[/]": ("[dim]meter off[/]", "[dim]メーターはオフです[/]"),
    "▲ clipe": ("▲ clip", "▲ クリップ"),
    "gravando lado {x}[/b]  {y}": ("recording side {x}[/b]  {y}", "{x}面を録音中[/b]  {y}"),
    "lado {x}: esperando a agulha[/b]": ("side {x}: waiting for the needle[/b]", "{x}面: 針を待っています[/b]"),
    "[b]● {x}   pico máximo {y} dB": ("[b]● {x}   max peak {y} dB", "[b]● {x}   最大ピーク {y} dB"),
    "▲ clipou 1 vez: baixe o ganho e grave o lado de novo": ("▲ clipped once: lower the gain and record the side again", "▲ 1回クリップ: ゲインを下げてこの面を録音し直してください"),
    "▲ clipou {n} vezes: baixe o ganho e grave o lado de novo": ("▲ clipped {n} times: lower the gain and record the side again", "▲ {n}回クリップ: ゲインを下げてこの面を録音し直してください"),
    " · sem clipe": (" · no clipping", " · クリップなし"),
    "[dim]antes de gravar, toque a parte mais forte do disco e acerte o ganho na interface[/]":
        ("[dim]before recording, play the loudest part of the disc and set the gain on the interface[/]",
         "[dim]録音の前に、盤の最も音の大きい部分を再生してインターフェースのゲインを調整してください[/]"),
    "▲ alto demais: baixe o ganho e toque de novo": ("▲ too loud: lower the gain and play again", "▲ 大きすぎます: ゲインを下げて再生し直してください"),
    "no limite: baixe um pouco o ganho": ("at the limit: lower the gain a little", "限界です: ゲインを少し下げてください"),
    "[b]bom[/b]: pode gravar": ("[b]good[/b]: ready to record", "[b]良好[/b]: 録音できます"),
    "baixo: pode subir o ganho": ("low: you can raise the gain", "低め: ゲインを上げられます"),
    "[dim]teste sem gravar[/]  pico máximo {x} dB · {y}": ("[dim]test without recording[/]  max peak {x} dB · {y}", "[dim]録音なしのテスト[/]  最大ピーク {x} dB · {y}"),
    "lados:  {x}": ("sides:  {x}", "面:  {x}"),
    "● gravar lado {x}": ("● record side {x}", "● {x}面を録音"),
    "● gravar lado {x} de novo": ("● record side {x} again", "● {x}面を再録音"),
    "erro: {x}. nada foi apagado.": ("error: {x}. nothing was deleted.", "エラー: {x}。何も削除されていません。"),
    "a gravação foi para a lixeira.": ("the recording went to the trash.", "録音をゴミ箱に移動しました。"),
    "jogar fora a gravação inteira (o lado {x})? vai para a lixeira. para gravar só um lado de novo, escolha o lado e toque em gravar.":
        ("throw away the whole recording (side {x})? it goes to the trash. to re-record just one side, choose the side and press record.",
         "録音全体({x}面)を破棄しますか? ゴミ箱に移動します。片面だけ録音し直すには、面を選んで録音を押してください。"),
    "jogar fora a gravação inteira (os lados {x})? vai para a lixeira. para gravar só um lado de novo, escolha o lado e toque em gravar.":
        ("throw away the whole recording (sides {x})? it goes to the trash. to re-record just one side, choose the side and press record.",
         "録音全体({x}面)を破棄しますか? ゴミ箱に移動します。片面だけ録音し直すには、面を選んで録音を押してください。"),
    " e ": (" and ", "・"),
    "{n} no {x}": ("{n} on {x}", "{x}: {n}"),
    "{n} na Wikipédia": ("{n} on Wikipedia", "Wikipedia: {n}"),
    "1 edição em vinil: {x}.": ("1 vinyl edition: {x}.", "レコードのエディション 1件: {x}。"),
    "{n} edições em vinil: {x}.": ("{n} vinyl editions: {x}.", "レコードのエディション {n}件: {x}。"),
    "nenhuma edição achada: a ficha ficou com o que a foto mostra.": ("no edition found: the record uses what the photo shows.", "エディションが見つかりません。写真から読み取った内容を使用します。"),
    "[b]lado {x}[/b]  {y}": ("[b]side {x}[/b]  {y}", "[b]{x}面[/b]  {y}"),
    "montando {x}": ("assembling {x}", "{x} を作成中"),
    "falta o lado {x}. concluir assim mesmo?": ("side {x} is missing. finish anyway?", "{x}面がありません。このまま完了しますか?"),
    "faltam os lados {x}. concluir assim mesmo?": ("sides {x} are missing. finish anyway?", "{x}面がありません。このまま完了しますか?"),
    "concluir": ("finish", "完了"),
    # programas
    "DVDs não abrem": ("DVDs won't open", "DVD を開けません"),
    "sem DVD → MKV": ("no DVD → MKV", "DVD → MKV は使えません"),
    "sem “Ignorar falhas” na ISO": ("no “ignore errors” for ISOs", "ISO の「エラーを無視」は使えません"),
    "não instalado: {x}": ("not installed: {x}", "未インストール: {x}"),
    "tocar CDs e DVDs": ("play CDs and DVDs", "CD と DVD の再生"),
    "ISO de disco riscado": ("ISO of scratched discs", "傷のあるディスクの ISO"),
    "sem resposta": ("no response", "応答なし"),
    # janela (janela.py)
    "Escolher": ("Choose", "選択"),
    "Cancelar": ("Cancel", "キャンセル"),
    "Escolher imagem": ("Choose image", "画像を選択"),
    "Imagens (JPEG, PNG, WebP)": ("Images (JPEG, PNG, WebP)", "画像 (JPEG, PNG, WebP)"),
    "Imagens (JPEG, PNG)": ("Images (JPEG, PNG)", "画像 (JPEG, PNG)"),
    "{a} ou {b}": ("{a} or {b}", "{a} または {b}"),
    # nomes dos temas e das cores
    "mainframe": ("mainframe", "メインフレーム"), "padrão": ("default", "標準"), "grafite": ("graphite", "グラファイト"),
    "âmbar": ("amber", "琥珀"), "VT220 âmbar": ("VT220 amber", "VT220 琥珀"), "fósforo": ("phosphor", "蛍光"),
    "fósforo P1": ("P1 phosphor", "P1 蛍光"), "ciano CRT": ("CRT cyan", "CRT シアン"), "ártico": ("arctic", "北極"),
    "terra": ("earth", "大地"), "petróleo": ("petrol", "ペトロール"), "noturno": ("nocturne", "夜想"),
    "vinho": ("wine", "ワイン"), "oceano": ("ocean", "海"), "ameixa": ("plum", "梅"), "café": ("coffee", "コーヒー"),
    "preto e branco": ("black and white", "白黒"), "papel": ("paper", "紙"), "neve": ("snow", "雪"), "creme": ("cream", "クリーム"),
    "azul": ("blue", "青"), "azul-claro": ("light blue", "水色"), "anil": ("indigo", "藍"), "ciano": ("cyan", "シアン"),
    "turquesa": ("turquoise", "ターコイズ"), "verde-água": ("aquamarine", "アクアマリン"), "verde": ("green", "緑"),
    "fósforo verde": ("green phosphor", "緑の蛍光"), "limão": ("lime", "ライム"), "oliva": ("olive", "オリーブ"),
    "fósforo âmbar": ("amber phosphor", "琥珀の蛍光"), "ouro": ("gold", "金"), "laranja": ("orange", "橙"),
    "coral": ("coral", "珊瑚"), "vermelho": ("red", "赤"), "carmim": ("crimson", "深紅"), "rosa": ("pink", "桃"),
    "magenta": ("magenta", "マゼンタ"), "lilás": ("lilac", "藤"), "violeta": ("violet", "紫"), "gelo": ("ice", "氷"),
    "branco": ("white", "白"), "prata": ("silver", "銀"), "cinza": ("gray", "灰"), "chumbo": ("lead", "鉛"),
    "areia": ("sand", "砂"), "bronze": ("bronze", "銅"), "ferrugem": ("rust", "錆"), "fumaça": ("smoke", "煙"),
    "quase preto": ("near black", "ほぼ黒"), "preto": ("black", "黒"), "carvão": ("charcoal", "炭"), "ardósia": ("slate", "スレート"),
    "azul-noite": ("midnight blue", "ミッドナイトブルー"), "marinho": ("navy", "紺"), "ciano escuro": ("dark cyan", "濃いシアン"),
    "musgo": ("moss", "苔"), "floresta": ("forest", "森"), "oliva escuro": ("dark olive", "濃いオリーブ"),
    "âmbar escuro": ("dark amber", "濃い琥珀"), "sépia": ("sepia", "セピア"), "ferrugem escura": ("dark rust", "濃い錆"),
    "berinjela": ("eggplant", "茄子"), "cinza claro": ("light gray", "薄い灰"), "claro": ("light", "明るい"), "salmão": ("salmon", "サーモン"),
    "escuro": ("dark", "濃い"),
    # rádio para os amigos
    "rádio": ("radio", "ラジオ"),
    "no ar": ("on air", "放送中"),
    "fora do ar": ("off air", "停止中"),
    "■ sair do ar": ("■ go off air", "■ 放送を止める"),
    "● entrar no ar": ("● go on air", "● 放送を始める"),
    "[b]rádio para os amigos[/b]": ("[b]radio for friends[/b]", "[b]友だち向けラジオ[/b]"),
    "cada amigo tem o próprio link; só quem tem um link ouve. o link vale até você tirar o amigo.": (
        "each friend has their own link; only people with a link can listen. a link works until you remove the friend.",
        "友だちごとに専用のリンクがあり、リンクを持つ人だけが聴けます。友だちを外すまで有効です。"),
    "o que toca aqui (CD, catálogo)": ("what plays here (CD, catalog)", "ここで再生中の音 (CD・カタログ)"),
    "vinil ({x})": ("vinyl ({x})", "レコード ({x})"),
    "[b]amigos[/b]": ("[b]friends[/b]", "[b]友だち[/b]"),
    "nome do amigo": ("friend's name", "友だちの名前"),
    "tirar": ("remove", "外す"),
    "+ link novo": ("+ new link", "+ 新しいリンク"),
    "só o ROKUON": ("ROKUON only", "ROKUONのみ"),
    "ROKUON baixo + microfone": ("ROKUON low + microphone", "ROKUON小 + マイク"),
    "só o microfone": ("microphone only", "マイクのみ"),
    "microfone": ("microphone", "マイク"),
    "som: {x}  (m)": ("sound: {x}  (m)", "音: {x}  (m)"),
    "[dim]microfone desligado[/]": ("[dim]microphone off[/]", "[dim]マイクはオフ[/]"),
    "som": ("sound", "音"),
    "amigos": ("friends", "友だち"),
    "modo do som": ("sound mode", "音のモード"),
    "links e QR": ("links and QR", "リンクとQR"),
    "na coleção": ("in the collection", "コレクションから"),
    "[b]este álbum está na sua coleção?[/b]": ("[b]is this album in your collection?[/b]", "[b]このアルバムはコレクションにありますか?[/b]"),
    "sim, escolher": ("yes, pick it", "はい、選ぶ"),
    "não, buscar": ("no, search", "いいえ、検索"),
    "buscar: álbum, artista": ("search: album, artist", "検索: アルバム、アーティスト"),
    "[b]chat[/b]": ("[b]chat[/b]", "[b]チャット[/b]"),
    "saia do ar para trocar o som.": ("go off air to change the sound.", "音を変えるには放送を止めてください。"),
    "entre no ar para usar o microfone.": ("go on air to use the microphone.", "マイクを使うには放送を始めてください。"),
    "1 ouvindo": ("1 listening", "1人が聴取中"),
    "{n} ouvindo": ("{n} listening", "{n}人が聴取中"),
    "[dim]nada tocando ainda[/]": ("[dim]nothing playing yet[/]", "[dim]まだ何も再生していません[/]"),
    "o que toca aqui": ("what plays here", "ここで再生中の音"),
    "CD": ("CD", "CD"),
    "o que toca no ROKUON": ("what ROKUON plays", "ROKUONで再生中の音"),
    "[b]o que vai tocar na rádio?[/b]": ("[b]what will play on the radio?[/b]", "[b]ラジオで何を流しますか?[/b]"),
    "sem drive.": ("no drive.", "ドライブがありません。"),
    "padrão do sistema": ("system default", "システムの既定"),
    "copiar link": ("copy link", "リンクをコピー"),
    "link copiado.": ("link copied.", "リンクをコピーしました。"),
    "[b]no ar[/b] · ouvindo: {x}": ("[b]on air[/b] · listening: {x}", "[b]放送中[/b] · 聴いている人: {x}"),
    "[b]no ar[/b] · ninguém ouvindo ainda": ("[b]on air[/b] · nobody listening yet", "[b]放送中[/b] · まだ誰も聴いていません"),
    "[dim]ninguém ainda: escreva um nome e gere o link.[/]": ("[dim]nobody yet: type a name and make the link.[/]",
                                                              "[dim]まだいません。名前を入れてリンクを作ってください。[/]"),
    "link de {n} (só aparece agora; mande só para essa pessoa):\n{u}": (
        "{n}'s link (shown only now; send it only to them):\n{u}", "{n} のリンク (表示は今回だけ。本人だけに送ってください):\n{u}"),
    "o link de {n} não funciona mais.": ("{n}'s link no longer works.", "{n} のリンクは無効になりました。"),
    "nenhuma entrada de áudio encontrada.": ("no audio input found.", "オーディオ入力が見つかりません。"),
    "rádio: {x}": ("radio: {x}", "ラジオ: {x}"),
    "responder no chat…": ("reply in the chat…", "チャットで返信…"),
    "[dim]chat: as mensagens dos amigos aparecem aqui.[/]": ("[dim]chat: your friends' messages show up here.[/]",
                                                             "[dim]チャット: 友だちのメッセージはここに表示されます。[/]"),
    # os selos do vinil
    "selos de {x}": ("labels of {x}", "{x} のレーベル"),
    "o rótulo do centro, um lado por foto": ("the center label, one side per photo", "中央のレーベル、片面ずつ 1 枚"),
    "primeiro os selos (o rótulo do centro), um lado por foto": ("first the labels (the center sticker), one side per photo",
                                                                  "まずレーベル (中央のラベル) を片面ずつ 1 枚"),
    "selos prontos: {x}": ("labels ready: {x}", "レーベル完了: {x}"),
    "não deu para achar o selo em todas as fotos: tire de mais perto, com o selo inteiro.": (
        "couldn't find the label in every photo: shoot closer, with the whole label in frame.",
        "すべての写真でレーベルが見つかりませんでした。レーベル全体が入るように近くで撮ってください。"),
    "selo do lado {x}": ("side {x} label", "{x} 面のレーベル"),
    "fotos dos selos": ("label photos", "レーベルの写真"),
    "o celular pede, nesta ordem: {x}; depois, se quiser, a capa.": (
        "the phone asks, in this order: {x}; then, if you like, the cover.", "スマホが次の順に求めます: {x}。その後、必要ならジャケット。"),
    # busca por foto: o modelo
    "busca por foto": ("photo search", "写真で検索"),
    "o modelo do Ollama que lê as fotos de capas e selos. os maiores leem melhor, mas demoram mais e ocupam mais memória. enter escolhe.": (
        "the Ollama model that reads photos of covers and labels. bigger ones read better, but take longer and use more memory. enter picks.",
        "ジャケットやレーベルの写真を読む Ollama のモデル。大きいほど正確ですが、時間とメモリを多く使います。Enter で選択。"),
    "rápido (4B, cabe na placa de vídeo)": ("fast (4B, fits on the graphics card)", "速い (4B、GPU に収まる)"),
    "melhor (8B)": ("better (8B)", "より正確 (8B)"),
    "o mais forte (30B, na memória RAM; leva minutos)": ("strongest (30B, in RAM; takes minutes)", "最も正確 (30B、RAM 上で数分かかる)"),
    "o escolhido não está instalado (ollama pull {m}); por enquanto a busca usa o {u}.": (
        "the chosen one isn't installed (ollama pull {m}); for now the search uses {u}.",
        "選んだモデルが未インストールです (ollama pull {m})。今は {u} を使います。"),
}


# ---------- as frases do backend (disco): {nome} é um dado no meio da frase ----------

MENSAGENS = {
    "baixando a capa": ("downloading the cover", "ジャケットをダウンロード中"),
    "buscando a ficha técnica": ("fetching the credits", "クレジットを取得中"),
    "dê as fotos ou o nome do disco (--album, --artista ou --codigo).": ("give the photos or the disc's name (--album, --artista or --codigo).",
                                                                         "写真かディスクの名前を指定してください (--album、--artista、--codigo)。"),
    # MakeMKV e Discogs (só no repo principal)
    "Lendo os títulos...": ("reading the titles...", "タイトルを読み込み中..."),
    "{a} título(s) convertido(s).": ("{a} title(s) converted.", "{a}本のタイトルを変換しました。"),
    "procurando no Discogs...": ("searching Discogs...", "Discogs を検索中..."),
    "o MakeMKV não achou títulos. {a}": ("MakeMKV found no titles. {a}", "MakeMKV がタイトルを見つけられませんでした。{a}"),
    "falta o MakeMKV: {a}": ("MakeMKV is missing: {a}", "MakeMKV がありません: {a}"),
    "  {a}: ok, {b} GB": ("  {a}: ok, {b} GB", "  {a}: OK、{b} GB"),
    "  {a}: já existe, pulado": ("  {a}: already exists, skipped", "  {a}: 既にあるのでスキップ"),
    "o título {a} não saiu inteiro. {b}": ("title {a} did not come out whole. {b}", "タイトル {a} が完全に出力されませんでした。{b}"),
    "Sem acesso ao MusicBrainz ({a}); sigo sem os dados.": ("no access to MusicBrainz ({a}); continuing without the data.", "MusicBrainz にアクセスできません ({a})。データなしで続行します。"),
    "Disco não encontrado no MusicBrainz.": ("disc not found on MusicBrainz.", "MusicBrainz でディスクが見つかりません。"),
    "{a} - {b}: {c} faixas, {d}": ("{a} - {b}: {c} tracks, {d}", "{a} - {b}: {c}曲、{d}"),
    "{a} faixas extraídas e conferidas.": ("{a} tracks ripped and verified.", "{a}曲を取り込み、確認しました。"),
    "lado {a}: medindo": ("side {a}: measuring", "{a}面: 測定中"),
    "lado {a}: cortando": ("side {a}: trimming", "{a}面: カット中"),
    "{a} lado{b} cortado{c}.": ("{a} side{b} trimmed.", "{a}面をカットしました。"),
    "lado {a}": ("side {a}", "{a}面"),
    "{a} lado{b} no catálogo.": ("{a} side{b} in the catalog.", "{a}面をカタログに追加しました。"),
    "lendo a foto...": ("reading the photo...", "写真を読取中..."),
    "procurando no MusicBrainz...": ("searching MusicBrainz...", "MusicBrainz を検索中..."),
    "{a} - {b}: {c} faixas com os dados novos.": ("{a} - {b}: {c} tracks with the new data.", "{a} - {b}: {c}曲に新しいデータを適用しました。"),
    "ISO criada, tamanho conferido.": ("ISO created, size verified.", "ISO を作成し、サイズを確認しました。"),
    "{a} importado, tamanho conferido.": ("{a} imported, size verified.", "{a} をインポートし、サイズを確認しました。"),
    "{a} faixa{b} no catálogo.": ("{a} track{b} in the catalog.", "{a}曲をカタログに追加しました。"),
    "filme convertido em H.265.": ("movie converted to H.265.", "映画を H.265 に変換しました。"),
    "drive não detectado ({a}).": ("drive not detected ({a}).", "ドライブが検出されません ({a})。"),
    "a bandeja está aberta.": ("the tray is open.", "トレイが開いています。"),
    "não há disco no drive (ou ele ainda não foi reconhecido).": ("no disc in the drive (or it hasn't been recognized yet).", "ドライブにディスクがありません(または未認識です)。"),
    "o disco no drive não tem faixas de áudio.": ("the disc in the drive has no audio tracks.", "ドライブのディスクには音声トラックがありません。"),
    "o disco no drive não é um DVD.": ("the disc in the drive is not a DVD.", "ドライブのディスクは DVD ではありません。"),
    "falta espaço: precisa de {a} GB, há {b} GB livres.": ("not enough space: needs {a} GB, {b} GB free.", "空き容量が足りません: 必要 {a} GB、空き {b} GB。"),
    "falta o VLC: {a}": ("VLC is missing: {a}", "VLC がありません: {a}"),
    "índice do CD ilegível.": ("CD table of contents is unreadable.", "CD の目次を読み取れません。"),
    "(sem capa disponível)": ("(no cover available)", "(ジャケットなし)"),
    "duração {a}s, esperado {b}s": ("duration {a}s, expected {b}s", "長さ {a} 秒、想定 {b} 秒"),
    "{a} inexistente: {b}": ("{a} doesn't exist: {b}", "{a} は存在しません: {b}"),
    "faixas com problema: {a}. Rode de novo: ele só refaz as que faltam.": ("tracks with problems: {a}. run it again: only the missing ones are redone.", "問題のあるトラック: {a}。もう一度実行すると、足りない分だけ処理します。"),
    "nenhum lado de vinil (Lado X.flac) aí.": ("no vinyl side (Lado X.flac) there.", "レコードの面 (Lado X.flac) がありません。"),
    "lado {a}: {b} a menos no começo e {c} no fim; agora {d}. o antigo está na lixeira.": ("side {a}: {b} less at the start and {c} at the end; now {d}. the old one is in the trash.", "{a}面: 冒頭を {b}、末尾を {c} カットし、現在 {d} です。古いファイルはゴミ箱にあります。"),
    "lado {a}: {b}, {c} músicas": ("side {a}: {b}, {c} songs", "{a}面: {b}、{c}曲"),
    "lado {a}: {b}": ("side {a}: {b}", "{a}面: {b}"),
    "informe --mbid, --discid ou --artista e --album.": ("provide --mbid, --discid or --artista and --album.", "--mbid、--discid、または --artista と --album を指定してください。"),
    "o MusicBrainz não tem ficha técnica para este disco.": ("MusicBrainz has no credits for this disc.", "MusicBrainz にこのディスクのクレジットはありません。"),
    "a busca por foto precisa do Ollama rodando, com o modelo {a} (ollama pull {b}).": ("photo search needs Ollama running, with the {a} model (ollama pull {b}).", "写真検索には、モデル {a} で動作中の Ollama が必要です (ollama pull {b})。"),
    "a leitura da foto veio ilegível. Tente de novo, ou com outra foto.": ("the photo reading came back unreadable. try again, or with another photo.", "写真を読み取れませんでした。もう一度、または別の写真でお試しください。"),
    "não deu para ler nada na foto. Tente uma foto mais nítida da capa ou da contracapa.": ("nothing could be read in the photo. try a sharper photo of the cover or back cover.", "写真から何も読み取れませんでした。表紙か裏表紙の、より鮮明な写真でお試しください。"),
    "procurando na Wikipédia...": ("searching Wikipedia...", "Wikipedia を検索中..."),
    "não deu para ler nada na foto. Tente uma foto mais nítida da capa ou do selo.": ("nothing could be read in the photo. try a sharper photo of the cover or label.", "写真から何も読み取れませんでした。表紙かレーベルの、より鮮明な写真でお試しください。"),
    "o computador não está numa rede: conecte o Wi-Fi ou o cabo.": ("the computer isn't on a network: connect Wi-Fi or a cable.", "パソコンがネットワークに接続されていません。Wi-Fi またはケーブルを接続してください。"),
    "nenhuma porta livre entre {a} e {b}.": ("no free port between {a} and {b}.", "{a} から {b} の間に空きポートがありません。"),
    "no máximo {a} fotos.": ("{a} photos at most.", "写真は最大{a}枚です。"),
    "nenhum FLAC em {a}.": ("no FLAC in {a}.", "{a} に FLAC がありません。"),
    "a edição tem {a} faixas e a pasta, {b}.": ("the edition has {a} tracks and the folder, {b}.", "エディションは{a}トラック、フォルダは{b}トラックです。"),
    "já existe {a}; nada mudou.": ("{a} already exists; nothing changed.", "{a} はすでにあります。何も変更していません。"),
    "o GStreamer não tem o playbin (gstreamer1.0-plugins-base).": ("GStreamer doesn't have playbin (gstreamer1.0-plugins-base).", "GStreamer に playbin がありません (gstreamer1.0-plugins-base)。"),
    "a cópia tem {a} bytes, esperava {b}.": ("the copy has {a} bytes, expected {b}.", "コピーは {a} バイトです(想定 {b})。"),
    "falta o ddrescue: {a}": ("ddrescue is missing: {a}", "ddrescue がありません: {a}"),
    "o ddrescue parou. Rode de novo no modo de resgate para retomar.": ("ddrescue stopped. run it again in rescue mode to resume.", "ddrescue が停止しました。レスキューモードで再実行すると再開できます。"),
    "Atenção: restaram {a} trechos ilegíveis (veja {b}).": ("warning: {a} unreadable areas remain (see {b}).", "注意: 読み取れない部分が{a}か所残っています ({b} を参照)。"),
    "o disco não tem sistema de arquivos UDF/ISO. Para CD de áudio use cdrip.": ("the disc has no UDF/ISO file system. for audio CDs use cdrip.", "ディスクに UDF/ISO ファイルシステムがありません。音楽CDには cdrip を使用してください。"),
    "{a} já existe. Escolha outro nome.": ("{a} already exists. choose another name.", "{a} はすでにあります。別の名前を選んでください。"),
    "{a} não existe.": ("{a} doesn't exist.", "{a} は存在しません。"),
    "{a} não é ISO nem MKV.": ("{a} is neither ISO nor MKV.", "{a} は ISO でも MKV でもありません。"),
    "{a} já está na videoteca.": ("{a} is already in the video library.", "{a} はすでにビデオライブラリにあります。"),
    "falta o osirrox: {a}": ("osirrox is missing: {a}", "osirrox がありません: {a}"),
    "falta o HandBrake: {a}": ("HandBrake is missing: {a}", "HandBrake がありません: {a}"),
    "{a} já existe.": ("{a} already exists.", "{a} はすでにあります。"),
    "o CD tem faixas de 1 a {a}.": ("the CD has tracks 1 to {a}.", "CD のトラックは 1 から {a} です。"),
    "não entendi '{a}'. Exemplo: 1,3,5-7": ("didn't understand '{a}'. example: 1,3,5-7", "'{a}' を理解できませんでした。例: 1,3,5-7"),
    "  {a} {b}: já existe, pulada": ("  {a} {b}: already exists, skipped", "  {a} {b}: すでにあるためスキップ"),
    "{a}: não é um lado de vinil gravado pelo ROKUON.": ("{a}: not a vinyl side recorded by ROKUON.", "{a}: ROKUON で録音したレコードの面ではありません。"),
    "lado {a}: já está sem silêncio nas pontas.": ("side {a}: already has no silence at the ends.", "{a}面: 両端の無音はすでにありません。"),
    "{a} não foi para a lixeira ({b}); nada mudou.": ("{a} didn't go to the trash ({b}); nothing changed.", "{a} をゴミ箱に移動できませんでした ({b})。何も変更していません。"),
    "ficha do vinil ilegível.": ("vinyl record data is unreadable.", "レコードのデータを読み取れません。"),
    "{a} não é uma imagem que dê para abrir.": ("{a} is not an image that can be opened.", "{a} は開ける画像ではありません。"),
    "o Ollama respondeu com erro {a}.": ("Ollama replied with error {a}.", "Ollama がエラーを返しました: {a}。"),
    "o Ollama não respondeu.": ("Ollama didn't respond.", "Ollama が応答しませんでした。"),
    "arquivo não encontrado: {a}": ("file not found: {a}", "ファイルが見つかりません: {a}"),
    "{a} não é FLAC.": ("{a} is not FLAC.", "{a} は FLAC ではありません。"),
    "{a}: a cópia com as tags novas não saiu igual; nada mudou.": ("{a}: the copy with the new tags didn't match; nothing changed.", "{a}: 新しいタグのコピーが一致しませんでした。何も変更していません。"),
    "edição inválida.": ("invalid edition.", "無効なエディションです。"),
    "o HandBrake falhou.": ("HandBrake failed.", "HandBrake が失敗しました。"),
    "edição inválida: há {a}.": ("invalid edition: there are {a}.", "無効なエディションです: {a}件あります。"),
    "  {a} {b}: FALHOU ({c})": ("  {a} {b}: FAILED ({c})", "  {a} {b}: 失敗 ({c})"),
    "{a} não é um FLAC que dê para abrir.": ("{a} is not a FLAC that can be opened.", "{a} は開ける FLAC ではありません。"),
    "não deu para medir o {a}.": ("couldn't measure {a}.", "{a} を測定できませんでした。"),
    "o corte do lado {a} não saiu certo; o arquivo ficou como estava.": ("the trim of side {a} didn't come out right; the file was left as it was.", "{a}面のカットが正しくできませんでした。ファイルは元のままです。"),
    "o lado {a} não foi gravado direito ({b}).": ("side {a} wasn't recorded properly ({b}).", "{a}面が正しく録音されていません ({b})。"),
    "--duracoes: números separados por vírgula.": ("--duracoes: numbers separated by commas.", "--duracoes: カンマ区切りの数値を指定してください。"),
    "{a} está cortado.": ("{a} is truncated.", "{a} は途中で切れています。"),
    "a leitura falhou em {a} GB ({b}). Se o disco estiver riscado, use o modo de resgate (dvdiso -r).": ("reading failed at {a} GB ({b}). if the disc is scratched, use rescue mode (dvdiso -r).", "{a} GB で読み取りに失敗しました ({b})。ディスクに傷がある場合はレスキューモード (dvdiso -r) を使用してください。"),
    "não foi possível ler {a} na ISO.": ("couldn't read {a} from the ISO.", "ISO から {a} を読み取れませんでした。"),
    "o corte do lado {a} falhou.": ("the trim of side {a} failed.", "{a}面のカットに失敗しました。"),
    "comando inválido: {a}": ("invalid command: {a}", "無効なコマンド: {a}"),
    # só na caixa de areia (mock/backend.py)
    "não há CD no drive falso (mock/drive cd ...).": ("no CD in the fake drive (mock/drive cd ...).", "テスト用ドライブに CD がありません (mock/drive cd ...)。"),
    "título {a} de {b}: análise": ("title {a} of {b}: analysis", "タイトル {a}/{b}: 解析"),
    "título {a} de {b}: codificação": ("title {a} of {b}: encoding", "タイトル {a}/{b}: エンコード"),
    # rádio
    "ninguém pode ouvir ainda: cadastre um amigo com  disco radio-amigos --novo NOME": (
        "nobody can listen yet: add a friend with  disco radio-amigos --novo NAME",
        "まだ誰も聴けません。disco radio-amigos --novo 名前 で友だちを追加してください"),
    "{a} não está na lista.": ("{a} is not on the list.", "{a} はリストにいません。"),
    "a entrada parou: {a}": ("the input stopped: {a}", "入力が止まりました: {a}"),
    "a Tailscale não respondeu: ela está ligada?": ("Tailscale didn't answer: is it running?", "Tailscale が応答しません。起動していますか?"),
    "a Funnel da Tailscale não abriu: {a}\n(talvez falte: sudo tailscale set --operator=$USER)": (
        "the Tailscale Funnel didn't open: {a}\n(maybe missing: sudo tailscale set --operator=$USER)",
        "Tailscale Funnel を開けませんでした: {a}\n(sudo tailscale set --operator=$USER が必要かもしれません)"),
}


def _molde(chave):
    partes = re.split(r"\{(\w+)\}", chave)
    rx = "".join(re.escape(p) if k % 2 == 0 else f"(?P<{p}>.*?)" for k, p in enumerate(partes))
    return re.compile(rx, re.S)


# as frases com mais texto fixo primeiro: "lado A: 3:12, 4 músicas" antes de "lado A: 3:12"
_MOLDES = sorted(((_molde(c), v) for c, v in MENSAGENS.items()),
                 key=lambda x: -len(re.sub(r"\(\?P<\w+>\.\*\?\)", "", x[0].pattern)))


def msg(texto):
    """Uma frase pronta do backend no idioma da interface. Sem molde, fica como veio."""
    if _atual == "pt" or not texto:
        return texto
    for rx, par in _MOLDES:
        m = rx.fullmatch(texto)
        if m:
            return _preenche(par[_POS[_atual]], m.groupdict())
    return texto


# ---------- o que vem gravado nos discos: só muda na tela ----------

_DADOS = {
    "artista desconhecido": ("Unknown artist", "不明なアーティスト"),
    "disco sem nome": ("Untitled disc", "無題のディスク"),
    "vários": ("Various artists", "オムニバス"),
    # dados da ficha
    "gravadora": ("Label", "レーベル"), "lançamento": ("Release", "発売"), "formato": ("Format", "形式"),
    # papéis (PAPEIS, ORDEM e FIM do disco)
    "composição": ("Composition", "作曲"), "letra": ("Lyrics", "作詞"), "autoria": ("Writing", "著作"),
    "letra e música": ("Words and music", "作詞・作曲"), "libreto": ("Libretto", "台本"), "tradução": ("Translation", "翻訳"),
    "arranjo": ("Arrangement", "編曲"), "arranjo vocal": ("Vocal arrangement", "ボーカル編曲"),
    "orquestração": ("Orchestration", "管弦楽編曲"), "regência": ("Conductor", "指揮"), "regência do coro": ("Chorus master", "合唱指揮"),
    "spalla": ("Concertmaster", "コンサートマスター"), "orquestra": ("Orchestra", "管弦楽団"), "voz": ("Vocals", "ボーカル"),
    "instrumentos": ("Instruments", "楽器"), "intérprete": ("Performer", "演奏者"), "produção": ("Production", "プロデュース"),
    "produção executiva": ("Executive production", "エグゼクティブ・プロデュース"), "gravação": ("Recording", "録音"),
    "engenharia de som": ("Sound engineering", "サウンドエンジニア"), "técnico de som": ("Sound technician", "音響技術"),
    "áudio": ("Audio", "オーディオ"), "mixagem": ("Mixing", "ミキシング"), "masterização": ("Mastering", "マスタリング"),
    "edição": ("Editing", "編集"), "programação": ("Programming", "プログラミング"), "remix": ("Remix", "リミックス"),
    "direção de arte": ("Art direction", "アートディレクション"), "projeto gráfico": ("Graphic design", "グラフィックデザイン"),
    "ilustração": ("Illustration", "イラスト"), "fotografia": ("Photography", "写真"), "texto do encarte": ("Liner notes", "ライナーノーツ"),
    "outros": ("Other", "その他"), "capa": ("Cover", "ジャケット"),
    # instrumentos (INSTRUMENTOS do disco)
    "vocais de apoio": ("Backing vocals", "バックボーカル"), "coro": ("Choir", "合唱"), "violão": ("Guitar", "ギター"),
    "guitarra": ("Electric guitar", "エレキギター"), "violão de 7 cordas": ("Seven-string guitar", "7弦ギター"), "baixo": ("Bass", "ベース"),
    "baixo elétrico": ("Electric bass", "エレキベース"), "contrabaixo": ("Double bass", "コントラバス"), "bateria": ("Drums", "ドラム"),
    "percussão": ("Percussion", "パーカッション"), "piano": ("Piano", "ピアノ"), "teclado": ("Keyboard", "キーボード"), "órgão": ("Organ", "オルガン"),
    "sanfona": ("Accordion", "アコーディオン"), "flauta": ("Flute", "フルート"), "saxofone": ("Saxophone", "サックス"), "sax alto": ("Alto sax", "アルトサックス"),
    "sax tenor": ("Tenor sax", "テナーサックス"), "sax soprano": ("Soprano sax", "ソプラノサックス"), "trompete": ("Trumpet", "トランペット"),
    "trombone": ("Trombone", "トロンボーン"), "clarinete": ("Clarinet", "クラリネット"), "violino": ("Violin", "バイオリン"), "viola": ("Viola", "ビオラ"),
    "violoncelo": ("Cello", "チェロ"), "gaita": ("Harmonica", "ハーモニカ"), "bandolim": ("Mandolin", "マンドリン"), "cavaquinho": ("Cavaquinho", "カヴァキーニョ"),
    "pandeiro": ("Pandeiro", "パンデイロ"), "sintetizador": ("Synthesizer", "シンセサイザー"), "cordas": ("Strings", "弦楽"), "harpa": ("Harp", "ハープ"),
    "oboé": ("Oboe", "オーボエ"), "fagote": ("Bassoon", "ファゴット"), "trompa": ("Horn", "ホルン"), "tuba": ("Tuba", "チューバ"),
    "vibrafone": ("Vibraphone", "ビブラフォン"), "triângulo": ("Triangle", "トライアングル"), "zabumba": ("Zabumba", "ザブンバ"),
}


def dado(texto):
    """Mostra na língua da interface o que está gravado em português: papéis ("A2 Composição",
    "arranjo (metais)"), "Faixa 3", "Lado A". Títulos e nomes de verdade não mudam."""
    if _atual == "pt" or not texto:
        return texto
    k = _POS[_atual]
    m = re.fullmatch(r"Faixa (\d+)", texto)
    if m:
        return (f"Track {m[1]}", f"トラック {m[1]}")[k]
    m = re.fullmatch(r"Lado (\w)", texto)
    if m:
        return (f"Side {m[1]}", f"{m[1]}面")[k]
    par = _DADOS.get(texto.casefold())
    if par:
        return par[k]
    m = re.fullmatch(r"([A-Z]\d+ )(.+)", texto)  # a posição no vinil, na frente do papel
    if m and m[2].casefold() in _DADOS:
        return m[1] + _DADOS[m[2].casefold()][k]
    m = re.fullmatch(r"(.+?)( \(.+\))", texto)  # o detalhe entre parênteses fica como foi escrito
    if m and m[1].casefold() in _DADOS:
        return _DADOS[m[1].casefold()][k] + m[2]
    return texto


# ---------- a página do celular (PAGINA_FOTOS, no disco) ----------

_PAGINA = [
    ('<html lang="pt-br">', '<html lang="en">', '<html lang="ja">'),
    ("<title>rokuon · fotos</title>", "<title>rokuon · photos</title>", "<title>rokuon · 写真</title>"),
    ("<h1>fotos do disco</h1>", "<h1>disc photos</h1>", "<h1>ディスクの写真</h1>"),
    ("· até @MAX@ fotos", "· up to @MAX@ photos", "· 最大 @MAX@ 枚"),
    ("◉ tirar foto", "◉ take a photo", "◉ 写真を撮る"),
    ("▦ escolher da galeria", "▦ choose from gallery", "▦ ギャラリーから選ぶ"),
    (">✓ buscar<", ">✓ search<", ">✓ 検索<"),
    ('"enviando…"', '"sending…"', '"送信中…"'),
    ('" de "+MAX+" fotos no computador"', '" of "+MAX+" photos on the computer"', '"/"+MAX+" 枚をパソコンに送信済み"'),
    ('"no máximo "+MAX+" fotos"', '"at most "+MAX+" photos"', '"最大 "+MAX+" 枚です"'),
    ('alert("erro: "+(e.message||"a foto não chegou"))', 'alert("error: "+(e.message||"the photo did not arrive"))',
     'alert("エラー: "+(e.message||"写真が届きませんでした"))'),
    ("<h1>pronto.</h1>", "<h1>done.</h1>", "<h1>完了。</h1>"),
    ("a busca continua no computador.", "the search continues on the computer.", "検索はパソコンで続行します。"),
    ("agora: <b>", "now: <b>", "次は: <b>"),
    ("mais fotos? a capa ou a contracapa ajudam (opcional)", "more photos? the front or back cover help (optional)",
     "写真を追加しますか? ジャケットの表や裏があると助かります (任意)"),
]


def pagina_fotos(html):
    if _atual == "pt":
        return html
    for pt, en, ja in _PAGINA:
        html = html.replace(pt, en if _atual == "en" else ja)
    return html


# ---------- o manual ----------

_ARTE = r"""
==============================================================================
     .-''''''-.
   .'  .----.  '.       ____    ___   _  __ _   _   ___   _   _
  /   /  ()  \   \     |  _ \  / _ \ | |/ /| | | | / _ \ | \ | |
 |   |  録音  |   |    | |_) || | | || ' / | | | || | | ||  \| |
  \   \      /   /     |  _ < | |_| || . \ | |_| || |_| || |\  |
   '.  '----'  .'      |_| \_\ \___/ |_|\_\ \___/  \___/ |_| \_|
     '-......-'
"""

MANUAL = {"en": _ARTE + r"""                                 plays · records · catalogs CDs and DVDs
==============================================================================
  USER MANUAL                                                version {VERSAO}
  録音 (rokuon) = recording
==============================================================================

  CONTENTS
  --------
  [01] INTRODUCTION
  [02] THE SCREEN
  [03] CATALOG
  [04] PLAYER
  [05] PLAY
  [06] RIP, CONVERT AND STREAM
  [07] SETTINGS
  [08] KEYS
  [09] EXTERNAL PROGRAMS
  [10] WHICH FORMAT TO CHOOSE?
  [11] MORE INFORMATION

==============================================================================
  [01] INTRODUCTION
==============================================================================

  ROKUON reads, rips and catalogs CDs, vinyl and DVDs. It plays CDs and the
  albums you've already ripped, rips CDs and vinyl to FLAC, copies discs to
  ISO, converts DVDs to MKV and streams what's playing to your friends. The
  collection lives in your music folder; the ISOs, in your videos folder.

  Two ways to open it:
    rokuon   its own window, with covers as images and the CRT screen
    disco    the same interface right in the terminal, covers in blocks

==============================================================================
  [02] THE SCREEN
==============================================================================

  LEFT       the menu, in groups: Play, Catalog, Tools, Settings and Help.
             Enter opens one group and closes the other.
  CORNER     the drive box (the dot turns red with no drive):
               drive 入 ON     drive on, no disc
               drive 切 OFF    drive not detected
               drive │ title   with a disc (the title scrolls if too long)
             below it, the radio box: ((·)) radio OFF, or on air with
             who's listening. A click opens the radio.
  CENTER     the page chosen in the menu.
  BOTTOM     the track playing and, during a task, the progress.
  FOOTER     the keys that work where the cursor is.

  Arranging the screen: drag the dividers between the menu, the album list
  and the cover. Dragging all the way (or double-clicking the divider)
  collapses the panel. F2, F3 and F4 do the same from the keyboard. It's
  saved.

  With a CD or DVD in the drive, ROKUON opens in Play; with no disc, it opens
  in Catalog. Items that need a disc are dimmed in the menu.

==============================================================================
  [03] CATALOG
==============================================================================

  --- Albums ---
  Each disc in the music folder appears on a card: title, artist and
  year · tracks · duration. 主 (owner) marks what you ripped with ROKUON.
  When you enter an album, the list collapses to make room; Esc brings it
  back.

  In the album: Play, Credits, + Playlist and Remove (Del on the card), which
  sends the album folder to the trash. The credits combine MusicBrainz (found
  by the id stored in the FLAC or, for an imported album, by name), other
  editions of the same disc and the file tags (COMPOSER...).

  --- Credits for your discs ---
  On discs you ripped (主), the credits have "edit credits": choose the whole
  disc or a track, write the role (composition, piano...) and the names. It
  takes priority over MusicBrainz and is stored, one file per disc, in
  ~/.local/share/rokuon/fichas/ - the start of your own database.
  Ripped it and ended up with no data ("Unknown artist")? "search by photo"
  appears in the album: choose the edition found, correct artist, album,
  year, titles, artists and track composers, and apply. Compilation: the
  album artist is "Vários" and each track gets its own. "enter by hand" opens
  the same screen to write everything (or complete it later: it stays on
  every disc of yours that didn't come from MusicBrainz). The tags, track
  names and folder change; the audio doesn't.
  Enter on a track plays from there; s plays only that one; + adds it to a
  playlist. The track playing sits in a rectangle with an old-TV scan.

  --- Covers ---
  Click the cover (or c) to see the whole image. With no cover, the box shows
  "↑ add cover": click and choose a JPEG or PNG. C changes it. The cover goes
  to the album folder.

  --- Import ---
  "↑ Import album", in the Catalog group of the menu (or "↑ import", with an
  empty catalog), copies a FLAC album folder to the music folder. The names
  come from the tags, when they exist:
      Music/<artist>/<album> (<year>)/07 - <title>.flac
  With no cover in the folder, it uses the one embedded in the FLACs. What
  already exists is skipped. FLAC only, for now. "↑ Import ISO", under
  Albums, does the same with the FLACs inside an ISO (data disc).

  --- Video library ---
  The ISOs and MKVs in the videos folder, on cards like the albums: title and
  year taken from the file name, type and size, and the cover: the poster
  comes from Wikipedia by title and year (with no year, only if there's no
  doubt); you can click it to choose, and an image named after the video also
  works. Enter (or [ ▶ watch ]) watches; "↑ import" copies one from elsewhere;
  remove (or Del) sends it to the trash. 主 on ISOs ripped here.

  --- Playlists ---
  Plain .m3u8 files, readable by any player. "+ New playlist" in the menu
  creates one; the + next to each track adds it. In the playlist: Play,
  shuffle, Rename and Remove (or Del on it in the menu), which sends the
  playlist to the trash; the music stays. Del on a track takes it off the
  playlist; Alt+↑↓ changes the order.

==============================================================================
  [04] PLAYER
==============================================================================

  When something plays, the menu collapses and the player fills the screen.
  Esc goes back; t (or "Now playing" in the menu, or clicking the track at
  the bottom) opens it again.

  m (or [ mini ]) keeps just the essentials in a small window; m, Esc or
  [ ▣ ] goes back. Drag it to move the window; right-click opens the window
  menu. With the window minimized, the system media controls (in GNOME, in the
  notification area) show the track and the buttons.

  The VCR display:
      ╔══════════════════════════════════╗
      ║ ▶ 再生        07   01:07 / 04:05 ║      ▶ 再生     playing
      ╚══════════════════════════════════╝      ▮▮ 一時停止 paused
      [ ◀◀ ]  [ ▶ ]  [ ▮▮ ]  [ ■ ]  [ ▶▶ ]

  The bar under the display is clickable: it jumps to that point.
  Track credits come from MusicBrainz. v changes the visualization: audio
  bars, the spinning ROKUON disc or none.

  The queue (もうすぐ, "coming up") shows what's next and how much is left.
  再生中 marks the track playing; Enter on another jumps to it.
  Albums play in order; shuffle exists only in playlists (key a).

==============================================================================
  [05] PLAY
==============================================================================

  With a CD or DVD in the drive, Play shows the disc; while something plays,
  "Now playing" opens the player.

  --- Disc in drive ---
  CD: becomes an album like those in the catalog, played right from the disc.
      Not on MusicBrainz? "search by photo": choose (or drag to the window)
      up to 3 photos of the cover, back cover, booklet or disc. A local model
      (Ollama) reads the text; MusicBrainz editions with the same durations
      come first, then Wikipedia albums with the track list. With none, the
      record keeps what the photo shows.
      "↗ MusicBrainz" links the disc to the edition on the site: next time
      it's recognized automatically.
  DVD: [ ▶ ] watches; [ ↓ rip ] offers ISO, MKV or ISO + MKV.
       Click the cover (or Enter on it) to choose an image.
  Data disc (⊟): [ ↓ rip ] makes the ISO, which goes to the Video library.

==============================================================================
  [06] RIP, CONVERT AND STREAM
==============================================================================

  --- CD → FLAC ---
  Choose the edition (MusicBrainz may have several), check artist and album,
  select the tracks and ↓ rip. Each track is checked against the CD's table
  of contents. If it stops midway, run it again: what exists is skipped.

  --- Search by name or photo ---
  At the top of CD → FLAC and Vinyl → FLAC, before ripping. Type the album
  (and, if you like, the artist and the barcode or catalog number), or send
  photos: from the phone (point the camera at the QR) or from the computer
  (pick them or drag them onto the window). From a photo, a local vision
  model (Ollama) reads the text; MusicBrainz, Discogs and Wikipedia bring the
  edition, the cover and the credits.

  --- Vinyl → FLAC ---
  With a USB audio interface connected to the turntable.
  1. Say how many sides (2 on an LP, 4 on a double album) and search for
     the record. The phone asks for each side's label, in order (A, B,
     C...), then the cover if you like. Each side's label spins in the
     player.
  2. Set the gain with the meter: the yellow zone sits near 0 dB, and
     "test the level" tells you whether it clipped.
  3. ● record side X. The time counts from when the needle touches the
     record; the gaps between songs don't stop anything: ■ stop, or on its
     own at an LP's maximum length (30 min).
  4. ✓ finish builds Lado A.flac, Lado B.flac... without the silence at the
     ends, with the songs as markers inside each side.
  In the catalog, on a vinyl: "trim silence" redoes the cut, and "label
  photos" adds the labels to a record you've already ripped.

  --- Disc → ISO ---
  Exact copy of the disc, with menus and extras. "Ignore errors" skips
  scratched areas, returns to them at the end and resumes if stopped (slower).

  --- DVD → MKV ---
  Lossless (MakeMKV): keeps video, audio tracks, subtitles and chapters of
  the selected titles; read the titles first. Smaller (HandBrake): recompresses
  only the main movie to H.265.

  --- Radio ---
  The ((·)) radio box opens the radio. Source: the vinyl (you can record
  with the radio on air, and go on air in the middle of a side) or what
  plays on the computer (CD, catalog). Each friend has their own link: type
  the name and "+ new link" shows the link and the QR, only this once;
  "remove" cuts the friend off right away. The link opens from anywhere,
  through Tailscale Funnel. The page shows the cover, what's playing and a
  chat: messages arrive here as notices, and you reply in the radio window.

  --- The task panel ---
      Ripping 11 tracks  03 Tiruliruli                              3/11
      Total  ━━━━━━━━━━━━━━━━━━──────────────────────  42%  5:30
      Step   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━──────  78%  0:40
  One task at a time; you can browse while it runs. F9 cancels.

==============================================================================
  [07] SETTINGS
==============================================================================

  --- Colors ---
  Ready-made themes (VT220 amber, P1 phosphor, CRT cyan...) or each part
  adjusted: borders, background and text. "# hex" accepts any color; for the
  theme, all four at once: background border text highlight. "+ save current
  theme" stores the combination; Del removes a saved theme.

  --- Font ---
  Glass TTY VT220 or IBM 3270 (both included); Spleen, GNU Unifont, OCR-A and
  IBM Plex Mono, if installed (the package recommends them). It applies to
  the ROKUON window; in the terminal, the terminal's font applies.
  "size" makes the letters bigger or smaller in the window, from 80% to 200%;
  same with ctrl+= and ctrl+- (ctrl+0 returns to 100%).

==============================================================================
  [08] KEYS
==============================================================================

  PLAYER                           TRACK LISTS
  p        ▶ / ▮▮                  enter    play from here
  [  ]     previous/next track     s        only this track
  shift ←→ back/forward 10 s       +        add to a playlist
  x        stop                    c  C     open/change the cover
  a        shuffle (playlist)      del      remove from the playlist
  t        open the player         alt+↑↓   change the order
  v        visualization (player)
  m        mini player

  SCREEN                           GENERAL
  esc      menu / back             f5       reload disc and folders
  f2       side menu               f8       eject
  f3       album list              f9       cancel the task
  f4       cover
  ← → ↑ ↓  move around the screen (panels, buttons, lists); clicking works too
  tab      next field              ctrl+q   quit
  ctrl+= ctrl+-  bigger/smaller letters (in the window; ctrl+0 resets)

==============================================================================
  [09] EXTERNAL PROGRAMS
==============================================================================

  Tools → Programs shows what's missing (⚠). To install:

    VLC         sudo apt install vlc
    MakeMKV     flatpak install --user flathub com.makemkv.MakeMKV
    HandBrake   sudo apt install handbrake-cli
    ddrescue    sudo apt install gddrescue

  Commercial DVDs are usually encrypted (CSS). To play them:
    sudo apt install libdvd-pkg

==============================================================================
  [10] WHICH FORMAT TO CHOOSE?
==============================================================================

  FLAC           lossless CD audio. About 250 to 350 MB per disc.
  ISO            exact copy of the disc, with menus and extras. 4 to 8 GB.
  lossless MKV   only the chosen titles, not recompressed. Fast.
  smaller MKV    recompressed to H.265. Takes longer, loses a little.

  TIP: for a DVD, make the ISO first and convert from it (or use
  "↓ rip → ISO + MKV"): the drive reads the disc only once.

==============================================================================
  [11] MORE INFORMATION
==============================================================================

  Code, installation and news: {README}
  GPL-3.0 or later license. Disc data and credits: MusicBrainz.
  Covers: Cover Art Archive. Icon kanji: Noto Sans CJK JP (OFL).

==============================================================================
                                                          録音 ROKUON  EOF
==============================================================================
""", "ja": _ARTE + r"""                           CD と DVD の再生・取り込み・カタログ化
==============================================================================
  取扱説明書                                            バージョン {VERSAO}
  録音 (rokuon)
==============================================================================

  目次
  ----
  [01] はじめに
  [02] 画面
  [03] カタログ
  [04] プレーヤー
  [05] 再生
  [06] 取り込み・変換・配信
  [07] 設定
  [08] キー操作
  [09] 外部プログラム
  [10] どの形式を選ぶか
  [11] その他の情報

==============================================================================
  [01] はじめに
==============================================================================

  ROKUON は CD・レコード・DVD の読み取り、取り込み、カタログ化を行います。
  CD と取り込み済みのアルバムを再生し、CD とレコードを FLAC に取り込み、ディ
  スクを ISO にコピーし、DVD を MKV に変換し、再生中の音を友だちに配信しま
  す。コレクションは音楽フォルダに、ISO はビデオフォルダに保存されます。

  起動方法は2つあります:
    rokuon   専用ウィンドウ。ジャケットは画像で、CRT 画面付き
    disco    同じ画面をターミナルで直接表示。ジャケットはブロック文字

==============================================================================
  [02] 画面
==============================================================================

  左         グループ別のメニュー: 再生、カタログ、ツール、設定、ヘルプ。
             Enter でグループを開き、他のグループを閉じます。
  隅         ドライブ欄(ドライブがないと丸印が赤くなります):
               ドライブ 入 ON     ドライブあり、ディスクなし
               ドライブ 切 OFF    ドライブが検出されません
               ドライブ │ 題名   ディスクあり(長い題名は流れます)
             その下はラジオ: ((·)) ラジオ OFF、または放送中で聴いている
             人。クリックでラジオを開きます。
  中央       メニューで選んだページ。
  下         再生中のトラックと、タスク実行中の進行状況。
  最下段     カーソルの位置で使えるキー。

  画面の調整: メニュー、アルバム一覧、ジャケットの間の仕切りをドラッグします。
  端までドラッグする(または仕切りをダブルクリックする)とパネルが畳まれます。
  F2、F3、F4 でも同じ操作ができます。設定は保存されます。

  ドライブに CD か DVD があれば「再生」で、なければ「カタログ」で開きます。
  ディスクが必要な項目はメニューで暗く表示されます。

==============================================================================
  [03] カタログ
==============================================================================

  --- アルバム ---
  音楽フォルダの各ディスクがカードで表示されます: 題名、アーティスト、年 ·
  トラック数 · 長さ。主 は ROKUON で取り込んだものを示します。アルバムに入ると
  一覧が畳まれて広くなり、Esc で元に戻ります。

  アルバムの操作: 再生、クレジット、+ プレイリスト、削除(カード上で Del)。
  削除するとアルバムのフォルダはゴミ箱に移動します。クレジットは MusicBrainz
  (FLAC に記録された ID、インポートしたアルバムは名前で検索)、同じディスクの
  他のエディション、ファイルのタグ(COMPOSER など)をまとめたものです。

  --- 自分のディスクのクレジット ---
  自分で取り込んだディスク(主)には「クレジットを編集」があります。ディスク
  全体かトラックを選び、役割(作曲、ピアノなど)と名前を入力します。MusicBrainz
  より優先され、ディスクごとに1ファイルとして
  ~/.local/share/rokuon/fichas/ に保存されます。自分だけのデータベースの第一歩
  です。
  取り込んだもののデータがない(「不明なアーティスト」)場合は、アルバムに
  「写真で検索」が表示されます。見つかったエディションを選び、アーティスト、
  アルバム、年、題名、各トラックのアーティストと作曲者を修正して適用します。
  オムニバスの場合、アルバムのアーティストは "Vários" で、各トラックに個別の
  アーティストが入ります。「手動で入力」は同じ画面ですべてを入力できます(後から
  の補完も可能で、MusicBrainz 以外から来た自分のディスクすべてで使えます)。
  タグ、トラック名、フォルダは変わりますが、音声は変わりません。
  トラック上で Enter を押すとそこから再生、s はその曲のみ再生、+ はプレイリスト
  に追加します。再生中のトラックは古いテレビの走査線のような枠で示されます。

  --- ジャケット ---
  ジャケットをクリック(または c)すると画像全体を表示します。ジャケットがない
  場合は「↑ ジャケットを追加」と表示されるので、クリックして JPEG か PNG を選び
  ます。C で変更できます。ジャケットはアルバムのフォルダに保存されます。

  --- インポート ---
  メニューのカタログ内の「↑ インポート」は、FLAC アルバムのフォルダを音楽
  フォルダにコピーします。名前はタグがあればタグから付けられます:
      音楽/<アーティスト>/<アルバム> (<年>)/07 - <題名>.flac
  フォルダにジャケットがなければ、FLAC に埋め込まれたものを使います。既存の
  ものはスキップされます。今のところ FLAC のみです。アルバムの下の「↑ インポー
  ト」では ISO(データディスク)内の FLAC も同様に取り込めます。

  --- ビデオライブラリ ---
  ビデオフォルダの ISO と MKV を、アルバムと同じくカードで表示します。題名と年
  はファイル名から取得し、種類とサイズ、ジャケットを表示します。ポスターは題名
  と年で Wikipedia から取得します(年がない場合は確実なときのみ)。クリックして
  選ぶこともでき、動画と同じ名前の画像も使えます。Enter(または [ ▶ 視聴 ])で
  視聴、「↑ インポート」で他の場所からコピー、削除(または Del)でゴミ箱に移動
  します。ここで取り込んだ ISO には 主 が付きます。

  --- プレイリスト ---
  どのプレーヤーでも読める普通の .m3u8 ファイルです。メニューの「+ 作成」で作成
  し、各トラックの横の + で追加します。プレイリストの操作: 再生、シャッフル、
  名前変更、削除(またはメニュー上で Del)。削除してもゴミ箱に移動するのはプレイ
  リストだけで、音楽は残ります。トラック上の Del でプレイリストから外し、
  Alt+↑↓ で順番を変更します。

==============================================================================
  [04] プレーヤー
==============================================================================

  再生を始めるとメニューが畳まれ、プレーヤーが画面全体に表示されます。Esc で
  戻り、t(またはメニューの「再生中」、下のトラックをクリック)で再び開きます。

  m(または [ ミニ ])で必要な部分だけの小さなウィンドウになり、m、Esc、[ ▣ ]
  で戻ります。ドラッグでウィンドウを移動でき、右クリックでウィンドウメニューを
  開きます。ウィンドウを最小化しているときは、システムのメディア操作(GNOME
  では通知エリア)にトラックとボタンが表示されます。

  ビデオデッキ風の表示:
      ╔══════════════════════════════════╗
      ║ ▶ 再生        07   01:07 / 04:05 ║      ▶ 再生     再生中
      ╚══════════════════════════════════╝      ▮▮ 一時停止 一時停止中
      [ ◀◀ ]  [ ▶ ]  [ ▮▮ ]  [ ■ ]  [ ▶▶ ]

  表示の下のバーをクリックすると、その位置に移動します。
  トラックのクレジットは MusicBrainz から取得します。v でビジュアルを切り替え
  ます: オーディオバー、回転する ROKUON ディスク、なし。

  キュー(もうすぐ)は次の曲と残り時間を示します。
  再生中 は再生中のトラックを示し、他のトラックで Enter を押すと移動します。
  アルバムは順番どおりに再生します。シャッフルはプレイリストのみです(a キー)。

==============================================================================
  [05] 再生
==============================================================================

  ドライブに CD か DVD があれば「再生」にディスクが表示されます。再生中は
  「再生中」でプレーヤーが開きます。

  --- ドライブのディスク ---
  CD: カタログと同じアルバムとして表示され、ディスクから直接再生します。
      MusicBrainz にない場合は「写真で検索」: 表紙、裏表紙、ブックレット、
      ディスクの写真を3枚まで選びます(ウィンドウにドラッグも可)。ローカルの
      モデル(Ollama)が文字を読み取り、長さが同じ MusicBrainz のエディション、
      次にトラック一覧のある Wikipedia のアルバムの順に表示します。どちらもなけ
      れば、写真から読み取った内容を使います。
      「↗ MusicBrainz」はサイト上でディスクをエディションに関連付けます。次回
      から自動で認識されます。
  DVD: [ ▶ ] で視聴、[ ↓ 取り込み ] で ISO、MKV、ISO + MKV を選べます。
       ジャケットをクリック(または Enter)すると画像を選べます。
  データディスク(⊟): [ ↓ 取り込み ] で ISO を作成し、ビデオライブラリに追加
  します。

==============================================================================
  [06] 取り込み・変換・配信
==============================================================================

  --- CD → FLAC ---
  エディションを選び(MusicBrainz に複数ある場合があります)、アーティストと
  アルバムを確認し、トラックを選んで ↓ 取り込み を押します。各トラックは CD の
  目次と照合されます。途中で止まった場合はもう一度実行すると、既存のものはスキッ
  プされます。

  --- 名前・写真で検索 ---
  CD → FLAC とレコード → FLAC の一番上、取り込みの前に。アルバム名(必要ならア
  ーティストとバーコードかカタログ番号)を入力するか、写真を送ります: スマホか
  ら(QR にカメラを向ける)、またはパソコンから(選ぶかウィンドウにドラッグ)。
  写真はローカルの画像モデル(Ollama)が読み、MusicBrainz・Discogs・Wikipedia
  がエディション、ジャケット、クレジットを探します。

  --- レコード → FLAC ---
  ターンテーブルにつないだ USB オーディオインターフェースで。
  1. 面の数(LP は 2、2枚組は 4)を選んで検索します。スマホが各面のレーベ
     ルを順に(A、B、C...)求め、その後、必要ならジャケット。各面のレーベル
     がプレーヤーで回ります。
  2. メーターでゲインを合わせます: 黄色の帯は 0 dB 付近、
     「レベルを再テスト」でクリップしたか分かります。
  3. ● X 面を録音。針が盤に触れた時から時間を数え、曲間の無音では止まりませ
     ん: ■ 停止、または LP の最大時間(30 分)で自動停止。
  4. ✓ 完了 で Lado A.flac、Lado B.flac... を作ります。両端の無音を
     除き、曲は各面の中のマーカーになります。
  カタログのレコードでは「無音をカット」で切り直し、「レーベルの写真」で取り込
  み済みの盤にレーベルを付けられます。

  --- ディスク → ISO ---
  メニューや特典を含むディスクの完全なコピーです。「エラーを無視」は傷のある部分
  を飛ばし、最後に再試行し、中断しても再開できます(低速)。

  --- DVD → MKV ---
  ロスレス(MakeMKV): 選んだタイトルの映像・音声・字幕・チャプターをそのまま
  残します。先にタイトルを読み込んでください。小さく(HandBrake): 本編だけを
  H.265 に再圧縮します。

  --- ラジオ ---
  ((·)) ラジオ の箱でラジオを開きます。音源: レコード(放送しながら録音でき、
  面の途中からでも放送できます)またはパソコンで再生中の音(CD、カタログ)。
  友だちごとに専用のリンク: 名前を入れて「+ 新しいリンク」でリンクと QR を
  一度だけ表示、「外す」ですぐに切れます。リンクは Tailscale Funnel でどこか
  らでも開けます。ページにはジャケット、再生中の曲、チャットがあり、メッセージ
  はここに通知され、ラジオの画面で返信できます。

  --- タスクパネル ---
      11曲を取り込み中  03 Tiruliruli                              3/11
      全体   ━━━━━━━━━━━━━━━━━━──────────────────────  42%  5:30
      段階   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━──────  78%  0:40
  タスクは一度に1つです。実行中も画面を移動できます。F9 で中止します。

==============================================================================
  [07] 設定
==============================================================================

  --- 色 ---
  既製のテーマ(VT220 琥珀、P1 蛍光、CRT シアンなど)を選ぶか、枠線、背景、文字
  を個別に調整します。「# hex」は任意の色を受け付けます。テーマでは4色を一度に
  入力します: 背景 枠線 文字 強調。「+ 現在のテーマを保存」で組み合わせを保存
  し、Del で保存したテーマを削除します。

  --- フォント ---
  Glass TTY VT220 と IBM 3270(どちらも同梱)、インストールされていれば Spleen、
  GNU Unifont、OCR-A、IBM Plex Mono(パッケージの推奨)。ROKUON のウィンドウに
  適用され、ターミナルではターミナルのフォントが使われます。
  「サイズ」はウィンドウの文字を 80% から 200% まで変更します。ctrl+= と ctrl+-
  でも同じです(ctrl+0 で 100% に戻ります)。

  --- 言語 ---
  português、English、日本語。Enter で変更すると、インターフェースが再起動します。

  --- 写真で検索 ---
  写真を読む Ollama のモデル: 速い(4B)、より正確(8B、標準)、最も正確(30B、
  RAM 上で動き数分かかる)。

==============================================================================
  [08] キー操作
==============================================================================

  プレーヤー                       トラック一覧
  p        ▶ / ▮▮                  enter    ここから再生
  [  ]     前/次のトラック         s        この曲のみ
  shift ←→ 10秒戻る/進む           +        プレイリストに追加
  x        停止                    c  C     ジャケットを開く/変更
  a        シャッフル              del      プレイリストから外す
  t        プレーヤーを開く        alt+↑↓   順番を変更
  v        ビジュアル切替
  m        ミニプレーヤー

  画面                             全般
  esc      メニュー / 戻る         f5       ディスクとフォルダを再読込
  f2       サイドメニュー          f8       取り出し
  f3       アルバム一覧            f9       タスクを中止
  f4       ジャケット
  ← → ↑ ↓  画面内を移動(パネル、ボタン、一覧)。クリックも可
  tab      次の項目                ctrl+q   終了
  ctrl+= ctrl+-  文字の拡大/縮小(ウィンドウのみ。ctrl+0 で元に戻す)

==============================================================================
  [09] 外部プログラム
==============================================================================

  ツール → プログラム に足りないものが表示されます(⚠)。インストール方法:

    VLC         sudo apt install vlc
    MakeMKV     flatpak install --user flathub com.makemkv.MakeMKV
    HandBrake   sudo apt install handbrake-cli
    ddrescue    sudo apt install gddrescue

  市販の DVD はたいてい暗号化(CSS)されています。再生するには:
    sudo apt install libdvd-pkg

==============================================================================
  [10] どの形式を選ぶか
==============================================================================

  FLAC           CD の音声を無劣化で保存。1枚あたり約 250〜350 MB。
  ISO            メニューや特典を含むディスクの完全なコピー。4〜8 GB。
  ロスレス MKV   選んだタイトルだけを再圧縮せずに保存。速い。
  小さい MKV     H.265 に再圧縮。時間がかかり、画質は少し落ちます。

  ヒント: DVD はまず ISO を作成し、そこから変換してください(または
  「↓ 取り込み → ISO + MKV」)。ドライブがディスクを読むのは1回で済みます。

==============================================================================
  [11] その他の情報
==============================================================================

  コード、インストール、最新情報: {README}
  ライセンス: GPL-3.0 以降。ディスクのデータとクレジット: MusicBrainz。
  ジャケット: Cover Art Archive。アイコンの漢字: Noto Sans CJK JP (OFL)。

==============================================================================
                                                          録音 ROKUON  EOF
==============================================================================
"""}
# o inglês também explica o idioma (o manual em português está no tui.py)
MANUAL["en"] = MANUAL["en"].replace("""  same with ctrl+= and ctrl+- (ctrl+0 returns to 100%).
""", """  same with ctrl+= and ctrl+- (ctrl+0 returns to 100%).

  --- Language ---
  português, English, 日本語. Enter changes it, and the interface restarts.

  --- Photo search ---
  The Ollama model that reads the photos: fast (4B), better (8B, the
  default) or strongest (30B, runs in RAM and takes minutes).
""")

define()
