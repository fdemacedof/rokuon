"""Os controles de mídia do sistema (MPRIS): no GNOME, a capa, a faixa e os botões na área de
notificações, também com a janela minimizada. O Wayland não avisa o programa quando a janela é
minimizada, então estes controles ficam sempre disponíveis enquanto algo toca.

Roda numa thread própria (o laço do GLib); tudo que vem do tui.py entra por GLib.idle_add e o que
vem do barramento volta pelas `acoes`. Sem gi ou sem barramento (no Mac, por exemplo), não faz nada.
"""
import threading

try:
    from gi.repository import Gio, GLib
except ImportError:
    Gio = GLib = None

NOME = "org.mpris.MediaPlayer2.rokuon"
CAMINHO = "/org/mpris/MediaPlayer2"
RAIZ, TOCADOR = "org.mpris.MediaPlayer2", "org.mpris.MediaPlayer2.Player"
SEM_FAIXA = "/org/mpris/MediaPlayer2/TrackList/NoTrack"
XML = f"""<node>
  <interface name="{RAIZ}">
    <method name="Raise"/><method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/>
    <property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/>
    <property name="Identity" type="s" access="read"/>
    <property name="DesktopEntry" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/>
    <property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
  <interface name="{TOCADOR}">
    <method name="Next"/><method name="Previous"/><method name="Pause"/><method name="PlayPause"/>
    <method name="Stop"/><method name="Play"/>
    <method name="Seek"><arg direction="in" type="x"/></method>
    <method name="SetPosition"><arg direction="in" type="o"/><arg direction="in" type="x"/></method>
    <method name="OpenUri"><arg direction="in" type="s"/></method>
    <signal name="Seeked"><arg type="x"/></signal>
    <property name="PlaybackStatus" type="s" access="read"/>
    <property name="Rate" type="d" access="read"/>
    <property name="MinimumRate" type="d" access="read"/>
    <property name="MaximumRate" type="d" access="read"/>
    <property name="Volume" type="d" access="readwrite"/>
    <property name="Metadata" type="a{{sv}}" access="read"/>
    <property name="Position" type="x" access="read"/>
    <property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/>
    <property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/>
    <property name="CanSeek" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
</node>"""


class Mpris:
    """`acoes`: anterior, proxima, alterna, toca, pausa, para, busca(seg), volume(0 a 1), traz, sai.
    Elas rodam nesta thread: o tui.py as passa embrulhadas em call_from_thread."""

    def __init__(self, acoes, pode_trazer=False):
        self.acoes, self.pode_trazer = acoes, pode_trazer
        self.con, self.seg = None, 0.0
        self.estado = {"status": "Stopped", "faixa": None, "proxima": False, "volume": 1.0}
        if Gio is not None:
            threading.Thread(target=self._roda, daemon=True).start()

    def _roda(self):
        Gio.bus_own_name(Gio.BusType.SESSION, NOME, Gio.BusNameOwnerFlags.NONE, self._conectou, None, None)
        GLib.MainLoop().run()

    def _conectou(self, con, _nome):
        self.con = con
        no = Gio.DBusNodeInfo.new_for_xml(XML)
        for interface in no.interfaces:
            con.register_object(CAMINHO, interface, self._metodo, self._propriedade, self._muda_propriedade)

    # ---------- o que o tui.py chama ----------

    def atualiza(self, status, faixa, proxima, seg, volume=1.0):
        """`faixa`: {id, titulo, artista, album, capa, dur} ou None. Só avisa quando algo mudou; a
        posição vai junto, sem aviso (quem mostra pergunta), como pede a especificação."""
        novo = {"status": status, "faixa": faixa, "proxima": proxima, "volume": volume}
        self.seg = seg
        if novo != self.estado and Gio is not None:
            GLib.idle_add(self._muda, novo)

    def buscou(self, seg):
        self.seg = seg
        if Gio is not None:
            GLib.idle_add(self._avisa_busca, seg)

    # ---------- o barramento ----------

    def _muda(self, novo):
        self.estado = novo
        if self.con:
            mudou = {k: self._valor(TOCADOR, k) for k in ("PlaybackStatus", "Metadata", "CanGoNext", "CanGoPrevious",
                                                           "CanPlay", "CanPause", "CanSeek", "Volume")}
            self.con.emit_signal(None, CAMINHO, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", (TOCADOR, mudou, [])))
        return False

    def _avisa_busca(self, seg):
        if self.con:
            self.con.emit_signal(None, CAMINHO, TOCADOR, "Seeked", GLib.Variant("(x)", (int(seg * 1e6),)))
        return False

    def _metadados(self):
        f = self.estado["faixa"]
        if not f:
            return {"mpris:trackid": GLib.Variant("o", SEM_FAIXA)}
        d = {"mpris:trackid": GLib.Variant("o", f"/org/rokuon/faixa/{f['id']}"),
             "xesam:title": GLib.Variant("s", f["titulo"]), "xesam:album": GLib.Variant("s", f["album"]),
             "xesam:artist": GLib.Variant("as", [f["artista"]] if f["artista"] else []),
             "mpris:length": GLib.Variant("x", int(f["dur"] * 1e6))}
        if f.get("capa"):
            d["mpris:artUrl"] = GLib.Variant("s", GLib.filename_to_uri(f["capa"], None))
        return d

    def _valor(self, interface, nome):
        tem = bool(self.estado["faixa"])
        if interface == RAIZ:
            return {"CanQuit": GLib.Variant("b", True), "CanRaise": GLib.Variant("b", self.pode_trazer),
                    "HasTrackList": GLib.Variant("b", False), "Identity": GLib.Variant("s", "ROKUON"),
                    "DesktopEntry": GLib.Variant("s", "rokuon"), "SupportedUriSchemes": GLib.Variant("as", []),
                    "SupportedMimeTypes": GLib.Variant("as", [])}.get(nome)
        return {"PlaybackStatus": GLib.Variant("s", self.estado["status"]), "Rate": GLib.Variant("d", 1.0),
                "MinimumRate": GLib.Variant("d", 1.0), "MaximumRate": GLib.Variant("d", 1.0),
                "Volume": GLib.Variant("d", self.estado["volume"]), "Metadata": GLib.Variant("a{sv}", self._metadados()),
                "Position": GLib.Variant("x", int(self.seg * 1e6)), "CanGoNext": GLib.Variant("b", self.estado["proxima"]),
                "CanGoPrevious": GLib.Variant("b", tem), "CanPlay": GLib.Variant("b", tem),
                "CanPause": GLib.Variant("b", tem), "CanSeek": GLib.Variant("b", tem),
                "CanControl": GLib.Variant("b", True)}.get(nome)

    def _propriedade(self, _con, _quem, _caminho, interface, nome):
        return self._valor(interface, nome)

    def _muda_propriedade(self, _con, _quem, _caminho, _interface, nome, valor):
        if nome != "Volume":
            return False
        try:
            self.acoes["volume"](valor.get_double())
        except Exception:
            return False
        return True

    def _metodo(self, _con, _quem, _caminho, _interface, metodo, args, pedido):
        a = self.acoes
        try:
            if metodo == "Seek":
                a["busca"](self.seg + args[0] / 1e6)
            elif metodo == "SetPosition":
                a["busca"](args[1] / 1e6)
            elif metodo != "OpenUri":
                {"Next": a["proxima"], "Previous": a["anterior"], "PlayPause": a["alterna"], "Play": a["toca"],
                 "Pause": a["pausa"], "Stop": a["para"], "Raise": a["traz"], "Quit": a["sai"]}[metodo]()
        except Exception:  # a interface fechou no meio do caminho
            pass
        pedido.return_value(None)
