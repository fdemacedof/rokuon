# 録音 ROKUON

[Português](README.md) · **English**

A minimalist, retro-looking application to **play, rip and catalog CDs, vinyl records and DVDs**
on Linux. *Rokuon* (録音) means "recording". The interface is in Portuguese.

![ROKUON's opening screen](docs/abertura.png)

Put the disc in the drive, or the needle on the record, and ROKUON plays it, rips it to
files and organizes your collection, with the cover, year and credits of each album. The
interface is all text, with the look of an old terminal: a phosphor font (Glass TTY VT220),
CRT scanlines and color themes. It opens in its own window, where covers show up as real
images.

![The catalog: one card per album, with the cover, the details and the tracks](docs/catalogo.png)

## What it does

### Play
- Plays CDs and the albums in your catalog, gapless (GStreamer).
- The player has the tracks and credits on the left, the visual on the right and, below, a
  VCR-style display (`▶ 再生  07  01:07 / 04:05`) with the buttons
  `[ ◀◀ ] [ ▶ ] [ ▮▮ ] [ ■ ] [ ▶▶ ]`. `v` changes the visual: cover, spinning record, bars,
  waterfall, credits, VU needles, tape reels or none (one for CDs, another for vinyl).
- `-` and `=` change the volume. The queue and position are saved and come back, paused,
  the next time (except CDs, which may not be in the drive).
- **Mini player**: `m` shrinks the window to just the player, with the next track and any
  running task. What's playing shows in the system media controls (in GNOME, in the
  notifications).
- **Vinyl** plays like vinyl: one file per side, with the side's songs in a list on the
  left (the current one marked by time; they are informational, you can't jump to one: on vinyl you pick the side) and a large record
  spinning with the photo of that side's label (or the cover, if there's no photo). At the end of a side, the record flips over and
  waits for you to press play, as on a turntable.
- DVDs, ISOs and MKVs open in VLC.

| ![The CD player](docs/player.png) | ![The vinyl spinning, with the side's songs](docs/vinil.png) |
|---|---|

### Rip
- **CD → FLAC**: lossless audio, with tags and cover from MusicBrainz.
- **Search by name or photo**, at the top of CD → FLAC and Vinyl → FLAC, before ripping:
  type the album (and, if you like, the artist and the barcode or catalog number), or send
  photos of the front cover, back cover, booklet or the disc itself, from the phone (QR
  code) or from the computer (pick them or drag them onto the window). By name, the
  answer comes in seconds; by photo, a local vision model (Ollama) reads the text and the
  songwriters. MusicBrainz releases whose track
  lengths match the CD come first, then Wikipedia albums (Portuguese and English) with a
  track listing; if there are none, the data is what the photo shows. `↗ MusicBrainz`
  opens the site to attach the disc to the release, so next time it is recognized on its
  own. A CD you already ripped that ended up without data ("Artista desconhecido") gets
  the button too: pick the release, fix what you need (artist, album, year and, for each
  track, title, artist and songwriters; on a compilation the album artist is "Vários"),
  and the tags, file names and folder change, without touching the audio. With no usable
  photo, `dados à mão` (manual data) opens the same screen blank.
- **Vinyl → FLAC**: with a USB audio interface connected to the turntable (under tools).
  - **Before recording**, the level meter shows each channel live, with a yellow zone
    near 0 dB and a clipping warning, and a level test that records nothing helps you set
    the gain.
  - **Recording** starts when the needle touches the record. The gaps between songs
    don't stop anything: it stops when you press stop, or by itself 5 s after the longest
    an LP side can be (30 min).
  - **First of all**, say how many sides (2 on an LP, 4 on a double album) and search for
    the record: the phone asks for a photo of each side's label, in order (A, B, C…), then
    the cover if you like. Each label is cropped from its photo and spins in the player, on
    its own side. For a record already in the catalog, `label photos` does the same.
  - **The data** comes from a search by name or by the photos of the labels and the cover,
    on MusicBrainz, Discogs and Wikipedia. Each one fills in what the others lack: the year,
    the songs on each side, the cover and the credits (for the whole record, for each
    side and for each song).
  - **When you finish**, the sides become `Lado A.flac`, `Lado B.flac`… (C, D… on a
    double album), at 24 bits up to 192 kHz. The silence before the needle drop and the
    run-out groove are trimmed.
  - **The songs** aren't split into files, so the side isn't broken up: they go in as
    time marks (a CUESHEET embedded in the FLAC, which other players read too). The marks
    come from the track lengths in the data, from the gaps between songs or from drops in
    volume.
  - **Afterwards**, "cortar silêncio" (trim silence) redoes the trim on a side already
    recorded, and re-recording a side only replaces the previous take at the end (the old
    one goes to the trash).
- **Disc → ISO**: an exact copy of a DVD or data disc; "ignorar falhas" (ignore errors)
  reads scratched discs with ddrescue.
- **DVD → MKV**: lossless (MakeMKV) or re-encoded to H.265 (HandBrake). For a DVD,
  `↓ gravar` offers ISO, MKV or both.
- Whatever you ripped with ROKUON gets the blue `主` (owner) badge in the catalog.

| ![Search before ripping: by name or by photos of the labels](docs/busca.png) | ![Recording side A, with the data from Discogs](docs/gravar-vinil.png) |
|---|---|

### Catalog
- **Albums**: your music folder, one card per album. The credits combine MusicBrainz
  (found by id or by name), other releases of the same album and the files' tags.
- **Credits for your own discs**: on the albums you ripped (`主`), you can add credits for
  the whole album or for each track. They're kept in one JSON per album in
  `~/.local/share/rokuon/fichas/` and take priority over MusicBrainz.
- **Import**: a folder with a FLAC album, or the FLACs inside an ISO, named from the tags
  (`Music/<artist>/<album> (<year>)/07 - <title>.flac`), with the embedded cover when the
  folder has none.
- **Video library**: the ISOs and MKVs in your videos folder, as cards with title, year
  and the film's poster, fetched from Wikipedia; imports from elsewhere.
- **Playlists** in plain `.m3u8`, which any player reads; shuffle only in playlists.
- **Search**: `/` looks through album, artist, year, tracks, label, catalog number and
  credits, ignoring accents. It takes terms such as `year:1970-1979`, `label:`, `comp:`,
  `type:vinyl`, `no:cover`, `size:>1gb` and `-word`. `f` changes the quick filter and `o`
  the order (artist, title, newest).
- Removing sends to the trash.

![The video library: one card per video, with its cover](docs/videoteca.png)

| Credits | Playlists |
|---|---|
| ![Credits](docs/ficha.png) | ![The + on each track opens the playlists](docs/playlist.png) |

### Stream
- **Radio for your friends**: the `((·)) radio` box, under the drive box, puts the vinyl or
  whatever plays on the computer (CD, catalog) on air, as 192 kbps MP3, through
  [Tailscale Funnel](https://tailscale.com/kb/1223/funnel): the link opens from anywhere,
  and your friends don't install anything.
- **Record on air**: with the vinyl radio on, you can record the sides as usual (and go on
  air in the middle of one); the radio gets a copy of the sound that never holds up the
  recording.
- **One link per friend**: type the name, and the link and QR code show up only this once
  (only the hash is kept, in `~/.config/rokuon/radio-amigos.json`). Removing a friend cuts
  off the sound and the chat right away.
- **The page** shows the cover (or the label of the side being recorded), what's playing,
  who's listening and a **chat**: each message carries the name of the sender's link;
  messages reach ROKUON as notices, and you reply in the radio window.

| ![The radio on air, recording the vinyl, with the chat](docs/radio.png) | <img src="docs/radio-amigo.png" alt="The page a friend opens on their phone" width="260"> |
|---|---|

## Your way

- **Language**: Português, English or 日本語 (in Settings). What's written into the files
  stays in Portuguese.
- **Themes**: 20 built in (mainframe, amber VT220, P1 phosphor, CRT cyan…), dozens of
  colors for borders, background and text, any color as `# hex`, and "salvar tema atual"
  (save current theme).
- **Font**: Glass TTY VT220, IBM 3270, Spleen, GNU Unifont, OCR-A or IBM Plex Mono, at
  the size you choose (80% to 200%; in the window, also with Ctrl+= and Ctrl+-).
- **Layout**: the dividers (and the menu's edge) can be dragged; F2, F3 and F4 collapse
  the menu, list and cover; everything grows with the window.
- **Photo search**: the model that reads the photos (fast 4B, better 8B, the default, or
  the strongest, 30B, which runs in RAM and takes minutes).
- **Notifications**: under Settings → avisos (notices), pick all, none or only the checked
  ones (player, actions, searches, radio chat, warnings), shown as a box or a bar at the
  top, in the palette color or in red, amber, green or blue. Errors always show.
- **Keyboard or mouse**: the arrow keys move across the whole screen and everything is
  clickable.
- **Manual** in the style of old video game walkthroughs, under Ajuda (help).

![Themes and colors](docs/cores.png)

### Also in the terminal

`disco` opens the same interface right in the terminal, with the cover drawn in blocks.

![The interface in the terminal](docs/terminal.png)

## In development

These work, but are new or still being tested:

- **Vinyl** (recording and playback): tested with only a few records and a single audio
  interface.
- **Search by photo**: the local vision model sometimes misreads (a title without the
  part in the logo, names from the back cover taken as tracks). Check the data before you
  finish. Label cropping can't find black labels (the player then uses the cover).
- **Discogs and Wikipedia for vinyl**: on a record that is also on MusicBrainz, the
  credits screen shows each side's credits together with the first track's.
- **Radio**: the public link has only been tested from inside the tailnet, and recording on
  air only with files standing in for the audio interface.
- **Manual** (help): doesn't cover volume or the new visuals yet.
- **Visuals, volume and mini player**: tested with test tones, little with real music yet.
  The Japanese translation needs review.
- **macOS**: beta (see below).

## Install

Download the `.deb` from the [latest release](https://github.com/fdemacedof/rokuon/releases/latest) and:

```sh
sudo apt install ./rokuon_1.3_all.deb
```

Or build it from source:

```sh
dpkg-buildpackage -b -us -uc     # builds ../rokuon_<version>_all.deb
sudo apt install ../rokuon_*_all.deb
```

The dependencies are in `debian/control` (Textual, GStreamer, GTK 3 and VTE, PIL, the
Glass TTY and IBM 3270 fonts, xorriso). Optional: VLC (watching), HandBrake (smaller MKV),
ddrescue (ignore errors), MakeMKV from Flatpak (lossless MKV):

```sh
flatpak install --user flathub com.makemkv.MakeMKV
```

Commercial DVDs are usually encrypted (CSS): to play them, also install `libdvd-pkg`.

Search by photo needs [Ollama](https://ollama.com) running on the computer, with a vision
model (without it, you can still search by name):

```sh
ollama pull qwen3-vl:8b-instruct     # the default; 4b-instruct is lighter, 30b-a3b-instruct reads better
```

Switch models in Settings → photo search. For another address: the `ROKUON_OLLAMA` variable
(default `http://127.0.0.1:11434`); `ROKUON_MODELO` overrides the choice.

The radio needs [Tailscale](https://tailscale.com) with Funnel enabled on your tailnet (the
first time, `sudo tailscale set --operator=$USER`). It uses Funnel's port 10000.

The Discogs search needs an API key ([discogs.com/settings/developers](https://www.discogs.com/settings/developers)):
an app's key and secret, or a personal token, in `~/.config/rokuon/.env`:

```sh
DISCOGS_KEY=...
DISCOGS_SECRET=...
# or, instead of both, a personal token: DISCOGS_TOKEN=...
```

Without the key, vinyl records are looked up on MusicBrainz and Wikipedia only.

### macOS (beta)

Still being tested: written on Linux. On a first test on a Mac the window opened, but
sound and MKVs didn't play; the fix is in this version and hasn't been checked on a Mac
yet. It needs [Homebrew](https://brew.sh); on Apple silicon Macs (macOS 15 or newer) the
dependencies come prebuilt, on Intel Macs GTK and VTE are compiled during install (slow).

```sh
git clone https://github.com/fdemacedof/rokuon.git
cd rokuon
sh mac/instalar.sh     # GTK, VTE, GStreamer, libdiscid, fonts and the rokuon and disco commands
rokuon
```

On a Mac, audio CDs are read through the AIFF files the system shows in Finder (without
cdparanoia's error correction) and the disc id comes from libdiscid. If something fails,
the window logs the error to `~/.cache/rokuon/janela.log`.

## Connecting the turntable

Turntable → phono preamp → USB audio interface → computer.

- **Cables:** the **white** RCA is the left channel (L, input 1) and the **red** one is the
  right (R, input 2). Swapped, the stereo sides come out reversed.
- **Phono preamp:** required (built into the turntable, the amplifier, or separate). Without
  it the sound is weak, bassless and harsh in the treble.
- **Turntable ground wire** connected to the preamp or amplifier, or you get a hum.
- **Interface input on `line`.** Don't use **Hi-Z** (`inst`), which is for guitar and bass:
  the signal clips. Keep **48 V** (phantom power) **off**: it is only for condenser
  microphones and can pop or damage the gear.
- **Gain:** set it watching the ROKUON meter, with the needle on the loudest part of the
  record, without reaching red.
- **Mono records:** the recording is always stereo; on a mono record both channels come out
  nearly identical. If your interface has a **mono** switch that sums the channels at the
  input, turn it on only for mono records (ROKUON shows whether both needles move together)
  and off for stereo ones. When in doubt, look for the mono edition of the record on
  MusicBrainz or Discogs: its track lengths differ from the stereo one.

## Usage

```sh
rokuon            # its own window, with covers as images
disco             # the same interface in the terminal
disco --help      # command line: info, rip-cd, ficha, foto, iso, mkv, importa-iso...
./rodar.sh        # from the source: the interface with fake data, no drive and none of your files
```

`rodar.sh` uses the `.sandbox` folder, generated by `mock/gera.py`, with made-up albums,
vinyl and videos, and a fake drive you switch with `mock/drive` (`mock/drive cd novo`,
`mock/drive dvd`...).

## Files

| File        | What it is |
|-------------|------------|
| `disco`     | command line and engine: drive, ripping, MusicBrainz, player, import |
| `tui.py`    | interface (Textual) |
| `janela.py` | GTK window with an embedded VTE terminal: covers, spinning record and CRT screen |
| `plataforma.py` | what differs between Linux and macOS: drive, trash, notifications, external programs |
| `idiomas.py` | English and Japanese: the translations and the manual |
| `mpris.py`  | the system media controls (MPRIS) |
| `mock/`, `rodar.sh` | interface tests without hardware: fake data, drive and backend; `mock/confere_idiomas.py` checks the translations |
| `mac/`      | macOS install (beta) |
| `debian/`   | packaging, icon, launcher and man page |

## License

GPL-3.0 or later; see [LICENSE](LICENSE). The kanji in the icon are outlines from the
Noto Sans CJK JP font (SIL Open Font License 1.1).

by フェリペ・フェレイラ
