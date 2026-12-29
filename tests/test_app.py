"""Draai met: QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QEventLoop, QPoint, QRect, QSize, QTimer, Qt  # noqa: E402
from PySide6.QtGui import QColor, QContextMenuEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QToolButton  # noqa: E402

from fake_ha import REGISTRY, STATES, TOKEN, WEBHOOK, FakeHA  # noqa: E402
import ast  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from unittest import mock  # noqa: E402

from PySide6.QtNetwork import QHostAddress, QTcpServer  # noqa: E402

from ha_desktop import __version__, repo, updates  # noqa: E402
from ha_desktop import designer as designer_module, i18n, icons, kwin, panel as panel_module  # noqa: E402
from ha_desktop import settings as settings_module  # noqa: E402
from ha_desktop.config import Config, normalize_url  # noqa: E402
from ha_desktop.haapi import HaApi, Result  # noqa: E402
from ha_desktop.hasocket import websocket_url  # noqa: E402
from ha_desktop.notifier import notification_target  # noqa: E402
from ha_desktop.designer import ENTITY, LayoutEditor  # noqa: E402
from ha_desktop.onboarding import Onboarding  # noqa: E402
from ha_desktop.panel import GAP, QuickPanel, context_panel, panel_position  # noqa: E402
from ha_desktop.push import PushClient  # noqa: E402
from ha_desktop.settings import SettingsDialog  # noqa: E402
from ha_desktop.quick import (  # noqa: E402
    AMBER, BLUE, CYAN, DEFAULT_ICONS, QuickClient, apply_event, brightness_pct, clean_layout,
    clean_columns, clean_size, click_service, entity_icon, is_on, layout_by_area, layout_entity_ids, number_text,
    rename_tile, short_text, slider, state_text, tile_color,
)

app = QApplication.instance() or QApplication([])
# Qt-objecten niet midden in de event-loop laten opruimen door Python's GC.
_keep = []


def wait_for(signal_or_check, timeout=5000):
    """Wacht op een signaal en geef de argumenten terug."""
    loop = QEventLoop()
    got = []

    def hit(*args):
        got.append(args)
        loop.quit()

    signal_or_check.connect(hit)
    QTimer.singleShot(timeout, loop.quit)
    loop.exec()
    signal_or_check.disconnect(hit)
    if not got:
        raise AssertionError("time-out")
    return got[0]


def wait_until(check, timeout=5000):
    """Laat de event-loop draaien tot check() waar is."""
    loop = QEventLoop()
    timer = QTimer(interval=10)
    timer.timeout.connect(lambda: check() and loop.quit())
    QTimer.singleShot(timeout, loop.quit)
    timer.start()
    loop.exec()
    timer.stop()
    if not check():
        raise AssertionError("time-out")


def call(fn, *args, timeout=5000):
    loop = QEventLoop()
    box = []
    fn(*args, lambda r: (box.append(r), loop.quit()))
    QTimer.singleShot(timeout, loop.quit)
    loop.exec()
    if not box:
        raise AssertionError("time-out")
    return box[0]


i18n.set_language("en")
PACKAGE = Path(__file__).resolve().parent.parent / "ha_desktop"


class TranslationTests(unittest.TestCase):
    def _strings(self):
        """Alle letterlijke teksten in _("...") en N_("...") in de broncode."""
        found = {}
        for path in PACKAGE.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id in ("_", "N_") and node.args
                        and isinstance(node.args[0], ast.Constant)):
                    found[node.args[0].value] = path.name
        return found

    def test_every_string_has_dutch(self):
        from ha_desktop.translations import NL
        missing = {t: f for t, f in self._strings().items() if t not in NL}
        self.assertEqual(missing, {}, "Ontbrekende Nederlandse vertalingen")

    def test_placeholders_match(self):
        from string import Formatter
        from ha_desktop.translations import NL
        names = lambda t: {f for _, f, _, _ in Formatter().parse(t) if f}
        for en, nl in NL.items():
            self.assertEqual(names(en), names(nl), en)

    def test_no_unused_translations(self):
        from ha_desktop.translations import NL
        unused = set(NL) - set(self._strings())
        self.assertEqual(unused, set())

    def test_switch_language(self):
        try:
            i18n.set_language("nl")
            self.assertEqual(i18n._("Connect"), "Verbinden")
            with self.assertRaisesRegex(ValueError, "geldig adres"):
                normalize_url("http://")
        finally:
            i18n.set_language("en")
        self.assertEqual(i18n._("Connect"), "Connect")


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["HA_DESKTOP_CONFIG_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    # Letterlijk zoals 0.5.1 en 0.5.2 hem schrijven.
    OLD = """{"server_url": "http://ha.example:8123", "notifications": true, "webhook_id": "w1",
        "registered_for": "http://ha.example:8123", "device_id": "d1", "device_name": "pc", "close_to_tray": false,
        "notif_prompt_dismissed": true, "trusted_hosts": ["ha.example"], "zoom": 1.25, "quick_layout": [
        {"name": "Woonkamer", "icon": "mdi:sofa", "entities": [
          {"entity_id": "light.a", "name": "Lamp", "icon": "mdi:lamp"}, {"entity_id": "switch.b"}]},
        {"name": "", "icon": "", "entities": [{"entity_id": "scene.c"}]}]}"""

    def test_upgrade_from_054_adds_hardware_acceleration(self):
        old = {**json.loads(self.OLD), "quick_columns": 4, "quick_size": "compact"}  # alle velden van 0.5.4
        path = Path(self.tmp.name) / "config.json"
        path.write_text(json.dumps(old))
        config = Config.load()
        self.assertEqual({k: getattr(config, k) for k in old}, old)
        self.assertIs(config.hardware_acceleration, True)
        config.hardware_acceleration = False
        config.save()
        self.assertEqual(json.loads(path.read_text()), {**old, "hardware_acceleration": False, "check_updates": True, "update_notified": ""})
        self.assertIs(Config.load().hardware_acceleration, False)

    def test_hardware_acceleration_flag(self):
        from ha_desktop.app import _apply_hardware_acceleration

        path, key = Path(self.tmp.name) / "config.json", "QTWEBENGINE_CHROMIUM_FLAGS"
        for text in (None, "{kapot", "[]", "{}", '{"hardware_acceleration": true}'):
            if text is not None:
                path.write_text(text)
            with mock.patch.dict(os.environ, {key: "--foo"}):
                _apply_hardware_acceleration()
                self.assertEqual(os.environ[key], "--foo")
            if text is not None:
                self.assertEqual(path.read_text(), text)  # ook een kapot bestand blijft staan
        path.write_text('{"hardware_acceleration": false}')
        with mock.patch.dict(os.environ, {key: "--foo"}):
            _apply_hardware_acceleration()
            self.assertEqual(os.environ[key], "--foo --disable-gpu-compositing")
            del os.environ[key]
            _apply_hardware_acceleration()
            self.assertEqual(os.environ[key], "--disable-gpu-compositing")

    def test_upgrade_keeps_everything(self):
        old, path = json.loads(self.OLD), Path(self.tmp.name) / "config.json"
        path.write_text(self.OLD)
        config = Config.load()
        for _round in range(2):
            self.assertEqual({k: getattr(config, k) for k in old}, old)
            self.assertEqual((config.quick_columns, config.quick_size), (2, "normal"))
            self.assertEqual(clean_layout(config.quick_layout), old["quick_layout"])
            config.save()
            config = Config.load()
        # Terug naar 0.5.2: die negeert de nieuwe velden, de rest is gelijk.
        config.quick_columns, config.quick_size = 4, "large"
        config.save()
        new = json.loads(path.read_text())
        self.assertEqual({k: v for k, v in new.items() if k in old}, old)
        self.assertEqual(set(new) - set(old), {"quick_columns", "quick_size", "hardware_acceleration",
                                               "check_updates", "update_notified"})

    def test_invalid_appearance(self):
        old = json.loads(self.OLD)
        for bad in (None, "x", [], {}, True, -1, 0, 10**9, 2.5, float("inf"), float("nan")):
            (Path(self.tmp.name) / "config.json").write_text(
                json.dumps({**old, "quick_columns": bad, "quick_size": bad}))
            config = Config.load()
            self.assertEqual((clean_columns(config.quick_columns), clean_size(config.quick_size)), (2, "normal"))
            self.assertEqual({k: getattr(config, k) for k in old}, old)
        self.assertEqual((clean_columns(4), clean_size("compact")), (4, "compact"))

    def test_normalize(self):
        self.assertEqual(normalize_url("homeassistant.local:8123"),
                         ["https://homeassistant.local:8123", "http://homeassistant.local:8123"])
        self.assertEqual(normalize_url(" http://10.0.0.5:8123/lovelace/0 "), ["http://10.0.0.5:8123"])
        self.assertEqual(normalize_url("https://abc.ui.nabu.casa/"), ["https://abc.ui.nabu.casa"])
        for bad in ["", "ftp://x", "http://", "http://host:99999"]:
            with self.assertRaises(ValueError):
                normalize_url(bad)

    def test_roundtrip_and_corrupt(self):
        c = Config(server_url="http://x:8123", notifications=True)
        c.trust_host("x")
        c.save()
        loaded = Config.load()
        self.assertEqual(loaded.server_url, "http://x:8123")
        self.assertTrue(loaded.trusts("x"))
        self.assertEqual(loaded.device_id, c.device_id)
        if sys.platform != "win32":  # daar schermt de profielmap het bestand af
            self.assertEqual(os.stat(Path(self.tmp.name) / "config.json").st_mode & 0o777, 0o600)
        (Path(self.tmp.name) / "config.json").write_text("{kapot")
        self.assertEqual(Config.load().server_url, "")
        self.assertTrue((Path(self.tmp.name) / "config.json.bak").exists())

    def test_linux_paths_unchanged(self):
        """Bestaande Linux-installaties mogen hun instellingen en login nooit kwijtraken."""
        from unittest import mock

        from ha_desktop import config
        home = Path.home()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "HA_DESKTOP_"))}
        with mock.patch.object(config.sys, "platform", "linux"), mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(config.config_dir(), home / ".config/ha-desktop")
            self.assertEqual(config.data_dir(), home / ".local/share/ha-desktop")
            self.assertEqual(config.cache_dir(), home / ".cache/ha-desktop")

    def test_spec_version_matches(self):
        """COPR bouwt uit de spec; die moet dezelfde versie hebben als de app."""
        import re

        from ha_desktop import __version__
        spec = (PACKAGE.parent / "packaging/ha-desktop.spec").read_text()
        self.assertEqual(re.search(r"^Version:\s*(\S+)", spec, re.M).group(1), __version__)
        self.assertIn(f"- {__version__}-1", spec, "changelog-regel voor deze versie ontbreekt")

    def test_ws_url_and_target(self):
        self.assertEqual(websocket_url("https://a.b"), "wss://a.b/api/websocket")
        self.assertEqual(websocket_url("http://a:8123"), "ws://a:8123/api/websocket")
        self.assertEqual(notification_target({"data": {"url": "/lovelace/cams"}}), "/lovelace/cams")
        self.assertEqual(notification_target({"data": {"clickAction": "/x"}}), "/x")
        self.assertEqual(notification_target({"data": None}), "")


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["HA_DESKTOP_CONFIG_DIR"] = self.tmp.name
        self.ha = FakeHA()
        self.config = Config(server_url=self.ha.url)
        self.api = HaApi(self.config)
        _keep.extend([self.ha, self.api])

    def tearDown(self):
        self.tmp.cleanup()

    def test_probe(self):
        self.assertTrue(call(self.api.probe, self.ha.url).ok)
        bad = call(self.api.probe, self.ha.url + "/nope")
        self.assertFalse(bad.ok)
        refused = call(self.api.probe, "http://127.0.0.1:1")
        self.assertIn("refused", refused.error)

    def test_register(self):
        bad = call(self.api.register_device, self.ha.url, "fout")
        self.assertIn("invalid", bad.error)
        good = call(self.api.register_device, self.ha.url, TOKEN)
        self.assertEqual(good.data["webhook_id"], WEBHOOK)
        reg = self.ha.registrations[0]
        self.assertTrue(reg["app_data"]["push_websocket_channel"])
        self.assertEqual(reg["device_id"], self.config.device_id)

    def test_push_flow(self):
        push = PushClient(self.config)
        _keep.append(push)
        received = []
        push.notification.connect(received.append)
        push.start(self.ha.url, TOKEN, WEBHOOK)
        wait_for(self.ha.subscribed)
        if push.state != "connected":
            wait_for(push.status_changed)
        self.assertEqual(push.state, "connected")

        self.ha.push("Deurbel", "Er staat iemand voor de deur", {"url": "/lovelace/cams"}, confirm_id="c1")
        self.assertEqual(wait_for(self.ha.confirmed)[0], "c1")
        app.processEvents()
        self.assertEqual(received[0]["message"], "Er staat iemand voor de deur")

        self.ha.push("", "clear_notification")
        loop = QEventLoop()
        QTimer.singleShot(200, loop.quit)
        loop.exec()

        # Verbinding valt weg -> automatisch opnieuw verbinden.
        self.ha.drop_clients()
        wait_for(self.ha.subscribed, timeout=8000)
        push.stop()
        self.assertEqual(len(received), 1)

    def test_push_retries_while_ha_starts(self):
        # Vlak na een HA-herstart kent HA mobile_app nog niet; de client moet blijven proberen.
        self.ha.mobile_app_loaded = False
        push = PushClient(self.config)
        _keep.append(push)
        states = []
        push.status_changed.connect(lambda state, detail: states.append(state))
        push.start(self.ha.url, TOKEN, WEBHOOK)
        while "disconnected" not in states:
            wait_for(push.status_changed)
        self.ha.mobile_app_loaded = True
        while push.state != "connected":
            wait_for(push.status_changed)
        self.assertNotIn("error", states)
        push.stop()

    def test_push_bad_token_and_webhook(self):
        push = PushClient(self.config)
        _keep.append(push)
        push.start(self.ha.url, "fout", WEBHOOK)
        while push.state != "error":
            wait_for(push.status_changed)
        self.assertIn("token", push.detail)
        push.start(self.ha.url, TOKEN, "verkeerd")
        while push.state != "error":
            wait_for(push.status_changed)
        self.assertIn("Webhook ID not found", push.detail)
        push.stop()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["HA_DESKTOP_CONFIG_DIR"] = self.tmp.name
        self.addCleanup(self.tmp.cleanup)
        self.requests, self.answer = [], (200, {"tag_name": "v99.0.0"})
        self.server = QTcpServer()
        self.server.newConnection.connect(self._accept)
        self.server.listen(QHostAddress.SpecialAddress.LocalHost, 0)
        patcher = mock.patch.object(updates, "LATEST_URL", f"http://127.0.0.1:{self.server.serverPort()}/latest")
        patcher.start()
        self.addCleanup(patcher.stop)
        _keep.append(self.server)

    def _accept(self):
        sock = self.server.nextPendingConnection()

        def read():
            self.requests.append(bytes(sock.readAll().data()).decode())
            status, body = self.answer(self.requests[-1]) if callable(self.answer) else self.answer
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            sock.write(b"HTTP/1.1 %d X\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (status, len(data)) + data)
            sock.disconnectFromHost()

        sock.readyRead.connect(read)

    def test_versions(self):
        self.assertTrue(updates.is_newer("v0.5.10", "0.5.9"))
        for other in ("0.5.9", "v0.5.8", "0.6.0-beta1", "0.6", "", None, 7, "1.0.0/../../x"):
            self.assertFalse(updates.is_newer(other, "0.5.9"), other)

    def test_check(self):
        on, found = [True], []
        checker = updates.UpdateChecker(lambda: on[0])
        _keep.append(checker)
        checker.available.connect(found.append)

        def check(answer):
            self.answer, before = answer, len(self.requests)
            checker.check()
            wait_until(lambda: len(self.requests) > before)
            QTest.qWait(50)

        # Fouten en rare antwoorden: stil blijven. Na een fout mag de volgende poging meteen.
        check((403, {"message": "rate limit"}))
        for body in (b"<html>", [], {}, {"tag_name": None}, {"tag_name": f"v{__version__}"}):
            checker._last = 0
            check((200, body))
        self.assertEqual(found, [])
        checker._last = 0
        check((200, {"tag_name": "v99.0.0"}))
        self.assertEqual(found, ["99.0.0"])
        # Verstuurt geen versie, systeem of adres van Home Assistant.
        self.assertIn("user-agent: ha-desktop\r\n", self.requests[-1].lower())
        # Hooguit één keer per dag, en niet als het vinkje uit staat.
        count = len(self.requests)
        checker.check()
        on[0], checker._last = False, 0
        checker.check()
        QTest.qWait(50)
        self.assertEqual(len(self.requests), count)
        # Automatisch na het starten.
        on[0] = True
        with mock.patch.object(updates, "FIRST_CHECK_MS", 1):
            checker.start()
        wait_until(lambda: len(found) == 2)
        checker._timer.stop()

    def test_one_notification_per_version(self):
        from ha_desktop import app as app_module

        fake = app_module.HaDesktop.__new__(app_module.HaDesktop)
        fake.config, fake.notifier = Config(server_url="http://ha.example"), mock.Mock()
        fake.updates, fake.quitting = mock.Mock(ready=None), False
        fake._dialog = object()  # Instellingen staat open: later opnieuw, nu niets opslaan
        with mock.patch.object(app_module.QTimer, "singleShot") as later:
            fake._update_available("99.0.0")
        fake.notifier.show.assert_not_called()
        self.assertFalse((Path(self.tmp.name) / "config.json").exists())
        fake._dialog = None
        later.call_args.args[1]()
        fake._update_available("99.0.0")
        fake.notifier.show.assert_called_once()
        self.assertEqual(Config.load().update_notified, "99.0.0")
        url = fake.notifier.show.call_args.args[2]
        self.assertEqual(url, "https://github.com/Svenvdp21/ha-desktop/releases/tag/v99.0.0")
        with mock.patch.object(app_module.QDesktopServices, "openUrl") as opened:
            fake.open_target(url)
        self.assertEqual(opened.call_args.args[0].toString(), url)
        fake._update_available("99.0.1")
        self.assertEqual(fake.notifier.show.call_count, 2)

        # Installer staat klaar: klik start hem en sluit de app, tenzij er een venster openstaat.
        fake.updates.ready = Path("setup.exe")
        fake._update_available("99.0.2")
        target = fake.notifier.show.call_args.args[2]
        with mock.patch.object(fake, "quit", create=True) as quit_app, \
                mock.patch.object(app_module.QDesktopServices, "openUrl") as opened:
            fake._dialog = mock.Mock()
            fake.open_target(target)
            fake.updates.launch_installer.assert_not_called()
            fake._dialog = None
            fake.updates.launch_installer.return_value = False
            fake.open_target(target)
            quit_app.assert_not_called()
            opened.assert_called_once()
            fake.updates.launch_installer.return_value = True
            fake.open_target(target)
            quit_app.assert_called_once()

    def test_download_installer(self):
        name = "HomeAssistantDesktop-99.0.0-windows-x64-setup.exe"
        folder, data = Path(self.tmp.name) / "updates", b"installer" * 50_000
        folder.mkdir()
        old = folder / "HomeAssistantDesktop-0.0.1-windows-x64-setup.exe.part"
        other = folder / "van-iemand-anders.exe"
        old.write_bytes(b"x")
        other.write_bytes(b"x")
        digest = hashlib.sha256(data).hexdigest()

        def release(value):
            return {"tag_name": "v99.0.0", "assets": [None, {"name": name, "digest": value}]}

        base = f"http://127.0.0.1:{self.server.serverPort()}/"
        with mock.patch.object(updates, "can_install", return_value=True), \
                mock.patch.object(updates, "cache_dir", return_value=Path(self.tmp.name)), \
                mock.patch.object(updates, "RELEASES_URL", base):
            checker = updates.UpdateChecker(lambda: True)
            _keep.append(checker)
            for value, body, count, ok in (
                    (None, data, 1, False),  # GitHub geeft geen controlegetal: niet zelf installeren
                    ("sha256:" + "0" * 64, data, 2, False),
                    (f"sha256:{digest}", data, 2, True),
                    (f"sha256:{digest}", data, 1, True)):  # staat er al: niet nog eens ophalen
                self.requests.clear()
                self.answer = lambda r, v=value, b=body: (200, b if "/download/" in r else release(v))
                checker._last = 0
                QTimer.singleShot(0, checker.check)
                self.assertEqual(wait_for(checker.available)[0], "99.0.0")
                self.assertEqual((len(self.requests), checker.ready is not None), (count, ok))
                self.assertEqual((folder / name).exists(), ok)
                if count == 2:
                    self.assertIn(f"/download/v99.0.0/{name} ", self.requests[1])
            self.assertEqual({p.name for p in folder.iterdir()}, {name, other.name})
            # Na het ophalen aangepast bestand wordt niet gestart.
            with mock.patch.object(updates, "QProcess") as process:
                start = process.return_value.startDetached
                start.return_value = (True, 1)
                (folder / name).write_bytes(b"anders")
                self.assertFalse(checker.launch_installer())
                start.assert_not_called()
                (folder / name).write_bytes(data)
                checker.ready = folder / name
                self.assertTrue(checker.launch_installer())
                start.assert_called_once()

    def test_settings_show_update(self):
        for frozen, notified in ((True, "99.0.0"), (True, __version__), (False, "99.0.0")):
            config = Config(server_url="http://ha.example", update_notified=notified)
            push = PushClient(config)
            with mock.patch.object(sys, "frozen", frozen, create=True):
                dialog = SettingsDialog(config, HaApi(config), FakeTokens(), push, True)
            _keep.extend([push, dialog])
            self.assertEqual(dialog.check_updates.isHidden(), not frozen)
            self.assertIn(__version__, dialog.version.text())
            self.assertEqual("releases/tag/v99.0.0" in dialog.version.text(), frozen and notified == "99.0.0")
            if frozen and notified == "99.0.0":
                dialog.show()
                dialog.grab().save(os.environ.get("SHOT_DIR", self.tmp.name) + "/settings-update.png")
                with mock.patch.object(sys, "frozen", True, create=True):
                    ready = SettingsDialog(config, HaApi(config), FakeTokens(), push, True, update_ready=True)
                _keep.append(ready)
                clicked = []
                ready.install_update.connect(lambda: clicked.append(True))
                self.assertIn(updates.INSTALL_TARGET, ready.version.text())
                ready.token_form.busy.show()
                ready._version_link(updates.INSTALL_TARGET)
                self.assertEqual(clicked, [])  # bezig met registreren
                ready.token_form.busy.hide()
                ready._version_link(updates.INSTALL_TARGET)
                self.assertEqual(clicked, [True])
            dialog.reject()


@unittest.skipIf(sys.platform == "win32", "alleen Fedora")
class RepoTests(unittest.TestCase):
    # Zoals "dnf copr enable" het bestand schrijft.
    COPR = """[copr:copr.fedorainfracloud.org:svenvdp21:ha-desktop]
name=Copr repo for ha-desktop owned by svenvdp21
baseurl=https://download.copr.fedorainfracloud.org/results/svenvdp21/ha-desktop/fedora-$releasever-$basearch/
enabled=1
"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        os.environ["HA_DESKTOP_CONFIG_DIR"] = self.tmp.name
        for name, value in (("REPO_DIR", self.dir), ("rpm_on_fedora", lambda: True)):
            patcher = mock.patch.object(repo, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_has_repo(self):
        self.assertFalse(repo.has_repo())
        (self.dir / "a.repo").write_text("kapot")
        (self.dir / "b.repo").write_text("[fedora]\nbaseurl=https://example.org/%x\n")
        self.assertFalse(repo.has_repo())
        (self.dir / "c.repo").write_text(self.COPR.replace("enabled=1", "enabled=0"))
        self.assertFalse(repo.has_repo())
        (self.dir / "c.repo").write_text(self.COPR)
        self.assertTrue(repo.has_repo())
        (self.dir / "c.repo").write_text("[ha]\nbaseurl=https://svenvdp21.github.io/ha-desktop/f44\n")
        self.assertTrue(repo.has_repo())

    def _dialog(self):
        config = Config(server_url="http://ha.example")
        push = PushClient(config)
        dialog = SettingsDialog(config, HaApi(config), FakeTokens(), push, True)
        _keep.extend([push, dialog])
        return dialog

    def _pkexec(self, script):
        path = self.dir / "pkexec"
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)
        return mock.patch.multiple(repo, PKEXEC=path, DNF=path)

    def test_add(self):
        with self._pkexec(f"echo \"$@\" > '{self.dir}/args'\ncat > '{self.dir}/c.repo' <<'E'\n{self.COPR}E\n"):
            dialog = self._dialog()
            self.assertFalse(dialog.repo_button.isHidden())
            dialog.show()
            dialog.grab().save(os.environ.get("SHOT_DIR", self.tmp.name) + "/settings-repo.png")
            dialog.repo_button.click()
            self.assertFalse(dialog.repo_button.isEnabled())
            wait_until(dialog.repo_button.isHidden)
        self.assertEqual((self.dir / "args").read_text(), f"{self.dir}/pkexec copr enable -y svenvdp21/ha-desktop\n")
        self.assertIn("Updates arrive", dialog.repo_text.text())
        dialog.reject()

    def test_cancel_and_failure(self):
        for script, expected, absent in (("exit 126", "password", "sudo"),
                                         ("echo 'geen <b>net'; exit 1", "geen &lt;b&gt;net", "password")):
            with self._pkexec(script):
                dialog = self._dialog()
                dialog.repo_button.click()
                wait_until(dialog.repo_button.isEnabled)
                self.assertFalse(dialog.repo_button.isHidden())
                self.assertIn(expected, dialog.repo_text.text())
                self.assertNotIn(absent, dialog.repo_text.text())
        # Venster dicht terwijl het nog loopt: geen crash, dnf mag afmaken.
        with self._pkexec(f"sleep 0.2; touch '{self.dir}/klaar'"):
            dialog = self._dialog()
            dialog.repo_button.click()
            dialog.reject()
            dialog.deleteLater()
            wait_until((self.dir / "klaar").exists)
            QTest.qWait(50)

    def test_hidden_elsewhere(self):
        with mock.patch.object(repo, "rpm_on_fedora", return_value=False):
            dialog = self._dialog()
        self.assertTrue(dialog.repo_button.isHidden() and dialog.repo_text.isHidden())


class QuickHelperTests(unittest.TestCase):
    def test_apply_event(self):
        states = {}
        self.assertTrue(apply_event(states, {"a": {"light.x": {"s": "on", "a": {"brightness": 255}}}}))
        self.assertTrue(apply_event(states, {"c": {"light.x": {"+": {"s": "off", "a": {"friendly_name": "X"}},
                                                               "-": {"a": ["brightness"]}}}}))
        self.assertEqual(states["light.x"]["state"], "off")
        self.assertEqual(states["light.x"]["attributes"], {"friendly_name": "X"})
        self.assertFalse(apply_event(states, {"c": {"light.onbekend": {"+": {"s": "on"}}}}))
        self.assertTrue(apply_event(states, {"r": ["light.x"]}))
        self.assertFalse(apply_event(states, {"r": ["light.x"]}))
        self.assertEqual(states, {})

    def test_brightness(self):
        dim = {"supported_color_modes": ["color_temp", "xy"]}
        self.assertEqual(brightness_pct("light.a", {"state": "on", "attributes": {**dim, "brightness": 128}}), 50)
        self.assertEqual(brightness_pct("light.a", {"state": "on", "attributes": dim}), 100)
        self.assertEqual(brightness_pct("light.a", {"state": "off", "attributes": dim}), 0)
        self.assertIsNone(brightness_pct("light.a", {"state": "on", "attributes": {"supported_color_modes": ["onoff"]}}))
        self.assertIsNone(brightness_pct("light.a", {"state": "unavailable", "attributes": {}}))
        self.assertIsNone(brightness_pct("switch.a", {"state": "on", "attributes": dim}))

    def test_icons_and_colors(self):
        on, off = {"state": "on", "attributes": {}}, {"state": "off", "attributes": {}}
        self.assertEqual(entity_icon("light.a", on), "mdi:lightbulb")
        self.assertEqual(entity_icon("light.a", off), "mdi:lightbulb-off")
        lamp = {"state": "off", "attributes": {"icon": "mdi:floor-lamp"}}
        self.assertEqual(entity_icon("light.a", lamp), "mdi:floor-lamp")
        self.assertEqual(entity_icon("light.a", lamp, "mdi:sofa"), "mdi:sofa")
        self.assertEqual(entity_icon("switch.a", {"state": "off", "attributes": {"device_class": "outlet"}}),
                         "mdi:power-plug-off")
        # Elk standaardicoon moet in het meegeleverde lettertype staan.
        for name in [*(i for pair in DEFAULT_ICONS.values() for i in pair), "mdi:cog", "mdi:close", "mdi:pencil"]:
            self.assertTrue(icons.exists(name), name)
        self.assertFalse(icons.exists("mdi:bestaat-niet"))
        self.assertEqual(icons.normalize(" MDI:Floor-Lamp "), "mdi:floor-lamp")
        self.assertEqual(icons.normalize(""), "")
        self.assertFalse(icons.icon("mdi:sofa", QColor("red")).isNull())

        self.assertEqual(tile_color("light.a", {"state": "on", "attributes": {"rgb_color": [255, 0, 16]}}), "#ff0010")
        self.assertEqual(tile_color("light.a", on), AMBER)
        self.assertEqual(tile_color("light.a", off), "")
        self.assertEqual(tile_color("fan.a", on), CYAN)
        self.assertEqual(tile_color("scene.a", {"state": "unknown"}), BLUE)
        dimmed = {"state": "on", "attributes": {"supported_color_modes": ["brightness"], "brightness": 128}}
        self.assertEqual(state_text("light.a", dimmed), "On · 50%")
        self.assertEqual(state_text("switch.a", off), "Off")
        self.assertEqual(state_text("switch.a", {"state": "unavailable"}), "Unavailable")
        self.assertEqual(state_text("scene.a", {"state": "unknown"}), "Scene")

    def test_more_types(self):
        def st(value, **attrs):
            return {"state": value, "attributes": attrs}

        # Rolluik
        cover = st("open", supported_features=15, current_position=40)
        self.assertEqual((state_text("cover.a", cover), short_text("cover.a", cover)), ("Open · 40%", "40%"))
        self.assertEqual(slider("cover.a", cover).value, 40)
        self.assertIsNone(slider("cover.a", st("open", supported_features=3)))
        self.assertEqual(click_service("cover.a", cover), "close_cover")
        self.assertEqual(click_service("cover.a", st("closed", supported_features=3)), "open_cover")
        self.assertIsNone(click_service("cover.a", st("closed", supported_features=16)))  # alleen kantelen
        self.assertEqual(click_service("cover.a", st("opening", supported_features=15)), "stop_cover")
        self.assertEqual(click_service("cover.a", st("opening", supported_features=3)), "close_cover")
        # Thermostaat
        climate = st("heat", supported_features=385, temperature=20.5, min_temp=7, max_temp=35, target_temp_step=0.5)
        self.assertEqual(state_text("climate.a", climate), "20.5° · Heat")
        self.assertEqual(state_text("climate.a", st("heat_cool", target_temp_low=20, target_temp_high=24,
                                                    current_temperature=21.5)), "20–24° · now 21.5° · Heat/cool")
        self.assertEqual(click_service("climate.a", st("off", hvac_modes=["off", "heat"])), "set_hvac_mode")
        level = slider("climate.a", climate)
        self.assertEqual((level.at(0), level.at(1), level.at(0.5), level.snap(20.7)), (7, 35, 21, 20.5))
        self.assertEqual(click_service("climate.a", climate), "turn_off")
        self.assertIsNone(click_service("climate.a", st("heat", supported_features=1)))
        self.assertIsNone(slider("climate.a", st("heat", supported_features=1, temperature=None)))
        # Mediaspeler
        media = st("playing", supported_features=5, volume_level=0.3, media_title="Liedje")
        self.assertEqual(state_text("media_player.a", media), "Playing · Liedje")
        self.assertEqual((slider("media_player.a", media).value, click_service("media_player.a", media)),
                         (30, "media_pause"))
        self.assertEqual(click_service("media_player.a", st("off", supported_features=128)), "turn_on")
        self.assertIsNone(click_service("media_player.a", st("off", supported_features=0)))
        # Sensoren
        self.assertEqual(state_text("sensor.a", st("21.456", unit_of_measurement="°C")), "21.46 °C")
        self.assertEqual(state_text("sensor.a", st("45", unit_of_measurement="%")), "45%")
        self.assertEqual(state_text("sensor.a", st("unknown")), "Unknown")
        self.assertEqual(state_text("sensor.a", st("1.234")), "1.234")  # versienummer
        self.assertEqual(state_text("binary_sensor.a", st("on", device_class="lock")), "Unlocked")
        self.assertEqual(state_text("binary_sensor.a", st("on", device_class="door")), "Open")
        self.assertEqual(state_text("binary_sensor.a", st("off", device_class="motion")), "Clear")
        self.assertIsNone(click_service("sensor.a", st("on")))
        self.assertEqual(tile_color("sensor.a", st("on")), "")
        self.assertEqual([number_text(v) for v in ("1.10.2", "-3.000", 20.5, "nan")], ["1.10.2", "-3", "20.5", "nan"])
        for entity_id in ("cover.a", "climate.a", "media_player.a", "sensor.a", "binary_sensor.a"):
            for value in ("unavailable", "unknown"):
                self.assertEqual(tile_color(entity_id, st(value)), "")
                state_text(entity_id, st(value))
                short_text(entity_id, st(value))

    def test_layout_helpers(self):
        raw = [{"name": "A", "entities": [{"entity_id": "light.a", "name": ""}, {"entity_id": "camera.x"}, "rommel",
                                          {"entity_id": "light.a"}]}, "rommel"]
        layout = clean_layout(raw)
        self.assertEqual(layout, [{"name": "A", "icon": "", "entities": [{"entity_id": "light.a"}] * 2}])
        self.assertEqual(layout_entity_ids(layout), ["light.a"])
        self.assertEqual(clean_layout(None), [])

    def test_layout_by_area(self):
        states = [{"entity_id": e, **s} for e, s in STATES.items()]
        display = REGISTRY["config/entity_registry/list_for_display"]["entities"]
        layout = layout_by_area(states, REGISTRY["config/area_registry/list"],
                                REGISTRY["config/device_registry/list"], display)
        self.assertEqual(layout, [
            # light.woonkamer via zijn apparaat; switch.led (configuratie) en light.verborgen vallen weg.
            {"name": "Woonkamer", "icon": "mdi:sofa", "entities": [{"entity_id": "light.woonkamer"},
                                                                   {"entity_id": "switch.tv"}]},
            {"name": "Keuken", "icon": "mdi:fridge", "entities": [{"entity_id": "light.gang"}]},
            {"name": "Other", "icon": "", "entities": [{"entity_id": "scene.film"}]},
        ])

    def test_panel_position(self):
        size = QSize(340, 300)
        # Windows: taakbalk onderaan; paneel erboven (tegen de taakbalk), rechts uitgelijnd met het icoon.
        area = QRect(0, 0, 1920, 1040)
        self.assertEqual(panel_position(QRect(1800, 1050, 24, 24), size, area).toTuple(), (1483, 740))
        # Balk bovenaan (macOS, GNOME): eronder.
        area = QRect(0, 32, 1920, 1048)
        self.assertEqual(panel_position(QRect(1700, 4, 24, 24), size, area).toTuple(), (1383, 35))
        # Nooit buiten het scherm.
        pos = panel_position(QRect(10, 1050, 24, 24), size, QRect(0, 0, 1920, 1040))
        self.assertEqual(pos.x(), 0)

    def test_kwin_script_replaced(self):
        """Een ander proces van de app verving het script: opnieuw laden."""
        calls = []

        def call(method, *args):
            calls.append(method)
            return {"isScriptLoaded": [True], "loadScript": [1]}.get(method, [])

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(kwin, "cache_dir", lambda: Path(tmp)), \
                mock.patch.object(kwin, "_call", call), mock.patch.object(kwin, "_loaded", False):
            for replaced, loads in ((False, True), (False, False), (True, True), (False, False)):
                if replaced:
                    (Path(tmp) / "kwin-panel.js").write_text("ander proces", encoding="utf-8")
                calls.clear()
                self.assertTrue(kwin.place("Snel"))
                self.assertEqual("loadScript" in calls, loads)

    def test_kwin_script(self):
        script = kwin.script('Snel — "x"')
        self.assertIn(f'const CAPTION = "Snel \\u2014 \\"x\\"", PID = {os.getpid()}, GAP = 8;', script)
        self.assertNotIn("__", script)

    def test_where_right_click_shows_panel(self):
        cases = [({"XDG_CURRENT_DESKTOP": "GNOME"}, False),
                 ({"XDG_CURRENT_DESKTOP": "KDE", "KDE_SESSION_VERSION": "5", "WAYLAND_DISPLAY": "wayland-0"}, False),
                 ({"XDG_CURRENT_DESKTOP": "KDE", "KDE_SESSION_VERSION": "6", "WAYLAND_DISPLAY": "wayland-0"}, True)]
        for env, expected in cases:
            with mock.patch.dict(os.environ, env), mock.patch.object(sys, "platform", "linux"):
                self.assertEqual(context_panel(), expected, env)
                self.assertFalse(kwin.is_plasma6() and env["KDE_SESSION_VERSION"] == "5")
        with mock.patch.object(sys, "platform", "win32"):
            self.assertTrue(context_panel())



class FakeTokens:
    def __init__(self, token=""):
        self.stored = {"": token} if token else {}

    def get(self, server):
        return self.stored.get(server, self.stored.get("", ""))

    def set(self, server, token):
        self.stored[server] = token


class QuickTests(unittest.TestCase):
    LAYOUT = [
        {"name": "Woonkamer", "icon": "mdi:sofa",
         "entities": [{"entity_id": "light.woonkamer"}, {"entity_id": "switch.tv", "name": "Tv"}]},
        {"name": "", "icon": "", "entities": [{"entity_id": "scene.film"}, {"entity_id": "light.weg"}]},
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["HA_DESKTOP_CONFIG_DIR"] = self.tmp.name
        self.ha = FakeHA()
        self.config = Config(server_url=self.ha.url)
        self.api = HaApi(self.config)
        self.client = QuickClient(self.config)
        self.calls = []
        self.ha.called.connect(self.calls.append)
        _keep.extend([self.ha, self.api, self.client])

    def tearDown(self):
        self.client.stop()
        self.tmp.cleanup()

    def _connect(self):
        self.client.configure(self.ha.url, TOKEN, self.LAYOUT)
        wait_until(lambda: self.client.state == "connected" and "scene.film" in self.client.states)

    def test_get_states(self):
        self.assertIn("invalid", call(self.api.get_states, self.ha.url, "fout").error)
        good = call(self.api.get_states, self.ha.url, TOKEN)
        self.assertIn("light.woonkamer", [s["entity_id"] for s in good.data["states"]])

    def test_ws_request(self):
        requests = [{"type": "config/area_registry/list"}, {"type": "config/device_registry/list"}]
        good = call(self.api.ws_request, self.ha.url, TOKEN, requests)
        self.assertEqual(good.data["results"][1], [{"id": "dev1", "area_id": "woonkamer"}])
        self.assertIn("rejected", call(self.api.ws_request, self.ha.url, "fout", requests).error)
        self.assertIn("Unknown command", call(self.api.ws_request, self.ha.url, TOKEN, [{"type": "x"}]).error)
        self.assertIn("refused", call(self.api.ws_request, "http://127.0.0.1:1", TOKEN, requests).error)

    def test_client_flow(self):
        self._connect()
        states = self.client.states
        self.assertEqual(set(states), {"light.woonkamer", "switch.tv", "scene.film"})
        self.assertEqual([[e["entity_id"] for e in entries] for _s, entries in self.client.sections()],
                         [["light.woonkamer", "switch.tv"], ["scene.film"]])

        self.client.activate("switch.tv")
        wait_until(lambda: is_on(states["switch.tv"]))
        self.assertEqual(self.calls[-1], {"domain": "switch", "service": "turn_on", "entity_id": "switch.tv"})

        # Twee klikken voordat HA de nieuwe status meldt: niet aan en meteen weer uit.
        self.client.activate("switch.tv")
        self.client.activate("switch.tv")
        wait_until(lambda: len(self.calls) == 3 and not is_on(states["switch.tv"]))
        self.assertEqual([c["service"] for c in self.calls[1:]], ["turn_off", "turn_off"])

        self.client.set_brightness("light.woonkamer", 30)
        wait_until(lambda: brightness_pct("light.woonkamer", states["light.woonkamer"]) == 30)
        self.client.set_brightness("light.woonkamer", 0)
        wait_until(lambda: not is_on(states["light.woonkamer"]))
        self.assertNotIn("brightness", states["light.woonkamer"]["attributes"])
        self.assertEqual(self.calls[-1]["service"], "turn_off")

        self.client.activate("scene.film")
        wait_until(lambda: states["scene.film"]["state"] != "unknown")
        self.assertEqual(self.calls[-1]["service"], "turn_on")

        self.client.activate("light.weg")
        self.assertIn("light.weg", wait_for(self.client.call_failed)[0])

        self.ha.remove_entity("switch.tv")
        wait_until(lambda: "switch.tv" not in states)

        # Verbinding valt weg -> opnieuw verbinden en alles opnieuw ophalen.
        self.ha.drop_clients()
        wait_until(lambda: self.client.state != "connected")
        wait_until(lambda: self.client.state == "connected" and "scene.film" in self.client.states, 8000)

        # Alleen namen anders: niet opnieuw verbinden.
        subs = len(self.ha.entity_subs)
        renamed = [{**self.LAYOUT[0], "name": "Huiskamer"}, self.LAYOUT[1]]
        self.client.configure(self.ha.url, TOKEN, renamed)
        self.assertEqual(len(self.ha.entity_subs), subs)
        self.assertEqual(self.client.layout[0]["name"], "Huiskamer")

    def test_client_without_token_or_entities(self):
        self.client.configure(self.ha.url, "", self.LAYOUT)
        self.assertEqual(self.client.state, "error")
        self.assertIn("token", self.client.detail)
        self.client.configure(self.ha.url, "fout", self.LAYOUT)
        wait_until(lambda: self.client.state == "error" and "rejected" in self.client.detail)
        self.client.configure(self.ha.url, TOKEN, [])
        self.assertEqual(self.client.state, "disconnected")
        self.assertEqual(self.client.states, {})

    def test_settings_apply_only_on_save(self):
        config = Config(server_url=self.ha.url, quick_layout=self.LAYOUT)
        push = PushClient(config)
        dialog = SettingsDialog(config, self.api, FakeTokens(), push, True)
        _keep.extend([push, dialog])
        changed = []
        dialog.quick_changed.connect(lambda: changed.append(True))
        dialog._quick = []
        dialog._columns, dialog._size = 3, "compact"
        dialog.close_to_tray.setChecked(False)
        dialog.hardware.setChecked(False)
        dialog.check_updates.setChecked(False)
        dialog.notify_enabled.setChecked(True)
        with mock.patch.object(settings_module, "set_autostart"):
            dialog._save()  # zonder token mislukt dat; annuleren laat alles dan zoals het was
            self.assertEqual((config.quick_layout, config.close_to_tray, changed), (self.LAYOUT, True, []))
            self.assertEqual((config.quick_columns, config.quick_size), (2, "normal"))
            self.assertTrue(config.hardware_acceleration and config.check_updates)
            dialog.notify_enabled.setChecked(False)
            dialog._save()
        self.assertEqual((config.quick_layout, config.close_to_tray, changed), ([], False, [True]))
        self.assertEqual((config.quick_columns, config.quick_size), (3, "compact"))
        self.assertEqual(Config.load().quick_layout, [])
        self.assertFalse(Config.load().hardware_acceleration or Config.load().check_updates)

    def test_new_server_forgets_layout(self):
        config = Config(server_url="http://oud.example", quick_layout=self.LAYOUT)
        onboarding = Onboarding(config, self.api, FakeTokens())
        _keep.append(onboarding)
        onboarding._probed(self.ha.url, Result(True))
        self.assertEqual((config.server_url, config.quick_layout), (self.ha.url, []))

    def test_panel(self):
        panel = QuickPanel(self.client, mode="window")
        _keep.append(panel)
        panel.popup(QRect(10, 10, 1, 1))
        self.assertIn("pencil", panel.message.text())
        self._connect()
        self.assertEqual([t.entity_id for t in panel.tiles], ["light.woonkamer", "switch.tv", "scene.film"])
        self.assertEqual(len(panel._sections), 2)
        self.assertTrue(panel.message.isHidden())
        light, tv, scene = panel.tiles
        self.assertEqual((light.name, tv.name, scene.name), ("Woonkamer", "Tv", "Film kijken"))
        self.assertIsNotNone(light._slider())
        self.assertIsNone(tv._slider())

        # Andere sectienaam: de kop volgt, ook als de tegels dezelfde blijven.
        self.client.configure(self.ha.url, TOKEN, [{**self.LAYOUT[0], "name": "Huiskamer"}, self.LAYOUT[1]])
        self.assertIn("Huiskamer", [label.text() for label in panel.content.findChildren(QLabel)])
        light, tv, scene = panel.tiles

        QTest.mouseClick(tv, Qt.MouseButton.LeftButton)
        wait_until(lambda: is_on(self.client.states["switch.tv"]))

        # Dubbelklik (zoals Qt hem echt aflevert): één keer schakelen.
        calls = len(self.calls)
        QTest.mouseClick(tv, Qt.MouseButton.LeftButton)
        QTest.mouseDClick(tv, Qt.MouseButton.LeftButton)
        QTest.mouseRelease(tv, Qt.MouseButton.LeftButton)
        wait_until(lambda: not is_on(self.client.states["switch.tv"]))
        QTest.qWait(100)
        self.assertEqual(len(self.calls), calls + 1)

        # Slepen dimt in plaats van schakelen.
        x = light.width() * 4 // 5
        QTest.mousePress(light, Qt.MouseButton.LeftButton, pos=QPoint(5, 20))
        QTest.mouseMove(light, QPoint(x, 20))
        QTest.mouseRelease(light, Qt.MouseButton.LeftButton, pos=QPoint(x, 20))
        expected = round(x * 100 / light.width())
        wait_until(lambda: self.calls and self.calls[-1].get("brightness_pct") == expected)
        wait_until(lambda: brightness_pct("light.woonkamer", self.client.states["light.woonkamer"]) == expected)
        self.assertIsNone(light._dim)

        light.setFocus()
        QTest.keyClick(light, Qt.Key.Key_Left)
        wait_until(lambda: self.calls[-1].get("brightness_pct") == expected - 10)
        wait_until(lambda: light._dim is None)

        # De nieuwe helderheid blijft staan tot HA voor déze lamp iets meldt, of tot de wachttijd om is.
        light._preview(55)
        light._dim_sent_at = light._reported()
        self.client.changed.emit()
        self.assertEqual(light._dim, 55)
        self.client.states["light.woonkamer"]["attributes"]["brightness"] = 140
        self.client.changed.emit()
        self.assertIsNone(light._dim)
        light._preview(30)
        light._dim_sent_at = light._reported()
        light._dim_hold.start(10)
        wait_until(lambda: light._dim is None)

        QTest.mouseClick(scene, Qt.MouseButton.LeftButton)
        wait_until(lambda: self.calls[-1]["entity_id"] == "scene.film")

        # Onderin wat anders in het tray-menu staat.
        requested = []
        panel.open_requested.connect(lambda: requested.append("open"))
        panel.quit_requested.connect(lambda: requested.append("quit"))
        buttons = {button.text(): button for button in panel.findChildren(QToolButton)}
        buttons["Open"].click()
        self.assertFalse(panel.isVisible())
        buttons["Quit"].click()
        self.assertEqual(requested, ["open", "quit"])

    def test_panel_popup_size_and_place(self):
        panel = QuickPanel(self.client, mode="popup")
        _keep.append(panel)
        self.assertEqual(panel.width(), panel_module.panel_width(2, "normal") + 2 * panel.frameWidth())
        panel._fit(scrolling=True)
        self.assertGreater(panel.width(), panel_module.panel_width(2, "normal") + 2 * panel.frameWidth())

        # Taakbalk onderaan: het paneel blijft er tegenaan staan als het groeit (tegels geladen).
        area = (panel.screen() or app.primaryScreen()).availableGeometry()
        anchor = QRect(area.right() - 30, area.bottom() - 10, 24, 24)
        panel.popup(anchor)
        small, target = panel.height(), anchor.top() - GAP - 1
        self.assertLessEqual(abs(panel.geometry().bottom() - target), 2)  # offscreen verschuift de eerste keer
        self._connect()
        self.assertGreater(panel.height(), small)
        self.assertEqual(panel.geometry().bottom(), target)
        panel.close()

    def test_panel_toggle(self):
        panel = QuickPanel(self.client, mode="window")
        _keep.append(panel)
        anchor = QRect(10, 10, 1, 1)
        panel.toggle(anchor)
        self.assertTrue(panel.isVisible())
        panel.toggle(anchor)
        self.assertFalse(panel.isVisible())
        # De klik op het icoon die het paneel net liet sluiten (focus kwijt), opent het niet weer.
        panel.show()
        panel.hide()
        panel.toggle(anchor)
        self.assertFalse(panel.isVisible())
        panel._hidden_at -= 1
        panel.toggle(anchor)
        self.assertTrue(panel.isVisible())
        panel.close()

    def test_panel_kwin_mode(self):
        panel = QuickPanel(self.client, mode="kwin")
        _keep.append(panel)
        self.assertTrue(panel.windowFlags() & Qt.WindowType.FramelessWindowHint)
        placed = []
        with mock.patch.object(panel_module.kwin, "place", placed.append):
            panel.popup(QRect())
        self.assertEqual(placed, [panel.windowTitle()])
        panel.close()

    def test_panel_appearance(self):
        self._connect()
        panel = QuickPanel(self.client, mode="window")
        _keep.append(panel)
        panel.popup(QRect(10, 10, 1, 1))
        self.assertEqual(panel.tiles[0].height(), 56)
        QTest.qWait(20)
        self.assertEqual(panel.tiles[2].width(), panel.tiles[0].width())  # losse tegel in de tweede sectie
        self.config.quick_columns, self.config.quick_size = 1, "compact"
        self.client.configure(self.ha.url, TOKEN, self.LAYOUT)
        self.assertEqual(panel.tiles[0].height(), 38)
        self.assertGreater(panel.scroll.height(), 2 * 38)
        self.assertEqual(panel.tiles[0].x(), panel.tiles[1].x())
        self.assertEqual(panel.width(), panel_module.panel_width(1, "compact") + 2 * panel.frameWidth())
        # Meer kolommen dan er op het scherm passen: minder tonen.
        self.config.quick_columns, self.config.quick_size = 4, "large"
        panel.refresh()
        self.assertLessEqual(panel.width(), app.primaryScreen().availableGeometry().width())
        for size in ("compact", "normal", "large"):
            self.config.quick_size = size
            panel.refresh()
            self.assertFalse(panel.grab().isNull())
        requested = []
        panel.design_requested.connect(lambda: requested.append(True))
        panel.design.click()
        self.assertEqual((requested, panel.isVisible()), ([True], False))

    def test_levels(self):
        self.ha.states.update({
            "cover.a": {"state": "open", "attributes": {"supported_features": 15, "current_position": 40}},
            "climate.a": {"state": "heat", "attributes": {"supported_features": 385, "temperature": 20,
                                                          "min_temp": 7, "max_temp": 35}},
            "media_player.a": {"state": "playing", "attributes": {"supported_features": 5, "volume_level": 0.3}}})
        ids = ["cover.a", "climate.a", "media_player.a", "sensor.temperatuur"]
        self.client.configure(self.ha.url, TOKEN, [{"entities": [{"entity_id": e} for e in ids]}])
        wait_until(lambda: len(self.client.states) == 4)
        sent = []
        with mock.patch.object(self.client, "_call", lambda *args: sent.append(args)):
            blind = {"state": "unknown", "attributes": {"supported_features": 3}}
            with mock.patch.dict(self.client.states, {"cover.b": blind}):
                for _click in range(3):
                    self.client.activate("cover.b")
            self.assertEqual([c[1] for c in sent], ["open_cover", "close_cover", "open_cover"])
            sent.clear()
            self.client.set_level("cover.a", 60)
            self.client.set_level("media_player.a", 50)
            panel = QuickPanel(self.client, mode="window")
            _keep.append(panel)
            panel.popup(QRect(10, 10, 1, 1))
            _cover, climate, _media, sensor = panel.tiles
            QTest.keyClick(climate, Qt.Key.Key_Right)
            self.assertEqual(climate._dim, 20.5)
            climate._cancel_drag()
            self.assertIsNone(climate._dim)
            QTest.keyClick(climate, Qt.Key.Key_Right)
            climate._send_dim()
            QTest.mouseClick(sensor, Qt.MouseButton.LeftButton)
            panel.close()
        self.assertEqual(sent, [
            ("cover", "set_cover_position", "cover.a", {"position": 60}),
            ("media_player", "volume_set", "media_player.a", {"volume_level": 0.5}),
            ("climate", "set_temperature", "climate.a", {"temperature": 20.5})])

    def _app(self):
        """App zonder venster of systeemvak, voor de ontwerper via het potlood."""
        from ha_desktop.app import HaDesktop

        fake = HaDesktop.__new__(HaDesktop)
        self.config.quick_layout = [{"name": "Oud", "icon": "", "entities": [{"entity_id": "switch.tv"}]}]
        self.config.save()
        fake.config, fake.api, fake.tokens = self.config, self.api, FakeTokens(TOKEN)
        fake.quick, fake._dialog = self.client, None
        _keep.append(fake)
        return fake

    def test_pencil_saves_only_on_ok(self):
        fake = self._app()
        path = Path(self.tmp.name) / "config.json"
        before = path.read_bytes()
        Button = designer_module.QMessageBox.StandardButton

        def clear(editor):
            with mock.patch.object(designer_module.QMessageBox, "question", return_value=Button.Yes):
                editor._clear()
            editor.columns.setCurrentIndex(2)
            editor.tile_size.setCurrentIndex(0)

        def cancel(editor):
            clear(editor)
            self.assertIs(fake._dialog, editor)
            # Tweede venster: kan niet, ook Instellingen niet.
            with mock.patch("ha_desktop.app.SettingsDialog", side_effect=AssertionError):
                fake.open_settings()
            with mock.patch("ha_desktop.app.LayoutEditor", side_effect=AssertionError):
                fake.design_quick()
            return 0

        with mock.patch.object(LayoutEditor, "exec", cancel):
            fake.design_quick()
        self.assertIsNone(fake._dialog)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.config.quick_layout[0]["name"], "Oud")

        def other_server(editor):
            clear(editor)
            self.config.server_url = "http://nieuw.example"
            return 1

        url = self.config.server_url
        with mock.patch.object(LayoutEditor, "exec", other_server):
            fake.design_quick()
        self.assertEqual(path.read_bytes(), before)
        self.config.server_url = url

        with mock.patch.object(LayoutEditor, "exec", lambda editor: clear(editor) or 1):
            fake.design_quick()
        saved = Config.load()
        self.assertEqual((saved.quick_layout, saved.quick_columns, saved.quick_size), ([], 3, "compact"))

    def test_rename_tile(self):
        fake = self._app()
        tv, lamp = {"entity_id": "switch.tv", "icon": "mdi:television"}, {"entity_id": "light.woonkamer", "name": "Lamp"}
        layout = [{"name": "Oud", "icon": "mdi:sofa", "later": 1, "entities": [
            {**tv, "name": None, "later": [2]}, lamp, "kapot", {"entity_id": "onbekend.x"}]},
            "kapot", {"name": "Leeg"}, {"entities": "kapot"}]
        path = Path(self.tmp.name) / "config.json"
        # Zoals 0.5.3 hem schrijft, met alles anders dan standaard.
        raw = {**json.loads(path.read_text(encoding="utf-8")), "quick_layout": layout, "quick_columns": 3,
               "quick_size": "compact", "zoom": 1.25, "trusted_hosts": ["ha.example"], "webhook_id": "wh"}
        path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        fake.config = Config.load()
        fake.config.save()
        before = path.read_bytes()
        self.assertEqual(json.loads(before), raw)
        self.client.states["switch.tv"] = {"state": "off", "attributes": {"friendly_name": "Stopcontact tv"}}

        def rename(text, ok=1, entry=tv, during=lambda: None):
            def run(dialog):
                self.assertIs(fake._dialog, dialog)
                if text is not None:
                    dialog.setTextValue(text)
                during()
                return ok
            with mock.patch("ha_desktop.app.QInputDialog.exec", run), \
                    mock.patch.object(fake, "restart_quick") as restart:
                fake.rename_quick(entry)
            self.assertIsNone(fake._dialog)
            return restart.called

        # Annuleren, niets wijzigen of de naam uit HA: het bestand blijft gelijk.
        for text, ok in (("Tv", 0), (None, 1), (" ", 1), ("Stopcontact tv", 1)):
            self.assertFalse(rename(text, ok))
            self.assertEqual(path.read_bytes(), before)
        # Verbinding weg terwijl het venster openstaat: de naam uit HA wordt geen eigen naam.
        self.assertFalse(rename(None, during=self.client.states.clear))
        self.assertEqual(path.read_bytes(), before)

        self.assertTrue(rename("  Televisie "))
        raw["quick_layout"][0]["entities"][0]["name"] = "Televisie"
        self.assertEqual(json.loads(path.read_bytes()), raw)
        self.assertTrue(rename("", entry={**tv, "name": "Televisie"}))
        del raw["quick_layout"][0]["entities"][0]["name"]
        self.assertEqual(json.loads(path.read_bytes()), raw)

        before = path.read_bytes()
        self.assertFalse(rename("X", during=lambda: setattr(fake.config, "server_url", "http://nieuw.example")))
        self.assertEqual(path.read_bytes(), before)
        fake._dialog = mock.Mock()
        with mock.patch("ha_desktop.app.QInputDialog", side_effect=AssertionError):
            fake.rename_quick(tv)
        # Twee keer hetzelfde apparaat: alleen tegels met dezelfde naam.
        twice = [{"entities": [dict(lamp), dict(lamp), {"entity_id": "light.woonkamer", "name": "B"}]}]
        self.assertEqual([e["name"] for e in rename_tile(twice, lamp, "A")[0]["entities"]], ["A", "A", "B"])
        self.assertEqual(rename_tile(None, lamp, "A"), None)

    def test_rename_from_panel_and_designer(self):
        self._connect()
        panel = QuickPanel(self.client, mode="window")
        _keep.append(panel)
        asked = []
        panel.rename_requested.connect(asked.append)
        calls = len(self.calls)
        # Ook een tegel die niet beschikbaar is.
        self.client.states["switch.tv"]["state"] = "unavailable"
        for n in (0, 1):
            panel.popup(QRect(10, 10, 1, 1))
            tile = panel.tiles[n]
            self.assertEqual(tile.isEnabled(), n == 0)
            self.assertIn("rename", tile.toolTip())
            target = tile if tile.isEnabled() else tile.parentWidget()
            pos = tile.mapToGlobal(tile.rect().center())
            QApplication.sendEvent(target, QContextMenuEvent(
                QContextMenuEvent.Reason.Mouse, target.mapFromGlobal(pos), pos))
            self.assertFalse(panel.isVisible())
        self.assertEqual([e["entity_id"] for e in asked], ["light.woonkamer", "switch.tv"])
        self.assertEqual(len(self.calls), calls)
        # Weggescrolde tegel onder de knoppen: niet hernoemen.
        panel.popup(QRect(10, 10, 1, 1))
        panel.scroll.setFixedHeight(20)
        QApplication.processEvents()
        tile = panel.tiles[-1]
        pos = tile.mapToGlobal(tile.rect().center())
        QApplication.sendEvent(panel, QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, panel.mapFromGlobal(pos), pos))
        self.assertEqual(len(asked), 2)
        panel.close()

        editor = LayoutEditor(self.config, self.api, FakeTokens(None), self.LAYOUT)
        _keep.append(editor)
        editor.show()
        editor._rename()  # niets gekozen
        self.assertFalse(editor.rename.isEnabled())
        editor.tree.setCurrentItem(editor.tree.topLevelItem(0).child(0))
        editor.rename.click()
        field = editor.tree.findChild(QLineEdit)
        field.setText("Grote lamp")
        QTest.keyClick(field, Qt.Key.Key_Return)
        QApplication.processEvents()
        self.assertEqual(editor.layout()[0]["entities"][0]["name"], "Grote lamp")
        editor.close()

    def test_settings_fit_low_screen(self):
        push = PushClient(self.config)
        for low in (True, False):
            dialog = SettingsDialog(self.config, self.api, FakeTokens(TOKEN), push, True)
            _keep.extend([push, dialog])
            screen = mock.Mock()
            screen.availableGeometry.return_value = QRect(0, 0, 1024, 500 if low else 2000)
            with mock.patch.object(dialog, "screen", return_value=screen):
                dialog.show()
            QTest.qWait(20)
            self.assertLessEqual(dialog.height(), 500 if low else 2000)
            self.assertEqual(dialog._scroll.verticalScrollBar().maximum() > 0, low)
            self.assertLessEqual(dialog._buttons.geometry().bottom(), dialog.height())
            dialog.grab().save(os.environ.get("SHOT_DIR", self.tmp.name) + f"/settings-{low}.png")
            dialog.reject()

    def test_settings_editor_then_cancel(self):
        self._app()
        before = (Path(self.tmp.name) / "config.json").read_bytes()
        push = PushClient(self.config)
        dialog = SettingsDialog(self.config, self.api, FakeTokens(TOKEN), push, True)
        _keep.extend([push, dialog])

        def choose(editor):
            editor.columns.setCurrentIndex(3)
            return 1

        with mock.patch.object(LayoutEditor, "exec", choose):
            dialog._design_quick()
        # Tweede keer openen: begint met de eerder gekozen kolommen.
        with mock.patch.object(LayoutEditor, "exec", lambda e: self.assertEqual(e.columns.currentData(), 4) or 1):
            dialog._design_quick()
        self.assertEqual(dialog._columns, 4)
        dialog.reject()
        self.assertEqual(self.config.quick_columns, 2)
        self.assertEqual((Path(self.tmp.name) / "config.json").read_bytes(), before)

    def test_editor(self):
        tokens = FakeTokens()
        layout = [{"name": "Woonkamer", "icon": "mdi:sofa", "entities": [{"entity_id": "switch.tv"}]}]
        editor = LayoutEditor(self.config, self.api, tokens, layout)
        _keep.append(editor)
        tree = editor.tree
        section = tree.topLevelItem(0)
        self.assertFalse(editor.token_row.isHidden())
        self.assertEqual(section.child(0).text(0), "switch.tv")  # naam pas bekend na laden
        self.assertFalse(editor.by_area.isEnabled())

        editor.token.setText(TOKEN)
        self.assertFalse(editor.token_saved)
        editor.load()
        wait_until(editor.by_area.isEnabled)
        self.assertEqual(tokens.get(self.ha.url), TOKEN)
        self.assertTrue(editor.token_saved)
        self.assertEqual(section.child(0).text(0), "Stopcontact tv")
        items = {editor.list.item(i).data(Qt.ItemDataRole.UserRole): editor.list.item(i)
                 for i in range(editor.list.count())}
        self.assertIn("sensor.temperatuur", items)
        # Filter op soort.
        editor.kind.setCurrentIndex(editor.kind.findData("sensor"))
        self.assertEqual([e for e, item in items.items() if not item.isHidden()], ["sensor.temperatuur"])
        editor.kind.setCurrentIndex(0)
        self.assertFalse(items["switch.tv"].isHidden())
        self.assertEqual(items["switch.tv"].checkState(), Qt.CheckState.Checked)

        # Aanvinken voegt toe aan de gekozen sectie, uitvinken haalt weg.
        tree.setCurrentItem(section)
        items["light.gang"].setCheckState(Qt.CheckState.Checked)
        items["switch.tv"].setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual([section.child(i).data(0, ENTITY) for i in range(section.childCount())], ["light.gang"])

        # Eigen naam en icoon; de naam uit HA terugzetten wist de eigen naam.
        tile = section.child(0)
        tile.setText(0, "Gang!")
        tile.setText(1, " Floor-Lamp ")
        self.assertEqual(editor.layout()[0]["entities"], [{"entity_id": "light.gang", "name": "Gang!",
                                                          "icon": "mdi:floor-lamp"}])
        tile.setText(0, "Gang")
        self.assertNotIn("name", editor.layout()[0]["entities"][0])

        # Nieuwe sectie, omhoog, en een tegel die buiten een sectie belandt.
        editor._add_section()
        tree.setCurrentItem(tree.topLevelItem(1))
        editor._move(-1)
        self.assertEqual([s["name"] for s in editor.layout()], ["New section", "Woonkamer"])
        tree.addTopLevelItem(tree.topLevelItem(1).takeChild(0))
        tree.normalize()
        self.assertEqual([len(s["entities"]) for s in editor.layout()], [0, 1])

        with mock.patch.object(designer_module.QMessageBox, "question",
                               return_value=designer_module.QMessageBox.StandardButton.Yes):
            editor.by_area.click()
        wait_until(lambda: editor.by_area.isEnabled() and tree.topLevelItemCount() == 3)
        self.assertEqual([s["name"] for s in editor.layout()], ["Woonkamer", "Keuken", "Other"])
        self.assertEqual(items["light.gang"].checkState(), Qt.CheckState.Checked)
        self.assertEqual(items["switch.led"].checkState(), Qt.CheckState.Unchecked)

        # Alles uitvinken: eerst alleen de gefilterde soort, dan alles; de secties blijven.
        editor.kind.setCurrentIndex(editor.kind.findData("light"))
        editor.untick.click()
        left = [e["entity_id"] for s in editor.layout() for e in s["entities"]]
        self.assertEqual(left, ["switch.tv", "scene.film"])
        editor.kind.setCurrentIndex(0)
        editor.untick.click()
        self.assertEqual([(s["name"], s["entities"]) for s in editor.layout()],
                         [("Woonkamer", []), ("Keuken", []), ("Other", [])])


class MemoryTests(unittest.TestCase):
    """Verborgen in het systeemvak hoort de app zo weinig mogelijk geheugen te gebruiken."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows: WebEngine houdt bestanden vast
        os.environ["HA_DESKTOP_CONFIG_DIR"] = self.tmp.name
        os.environ["HA_DESKTOP_DATA_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_page_frozen_and_discarded_when_hidden(self):
        from types import SimpleNamespace

        from PySide6.QtWebEngineCore import QWebEnginePage

        from ha_desktop.app import MainWindow
        from ha_desktop.webview import make_profile

        S = QWebEnginePage.LifecycleState
        ha = FakeHA()
        config = Config(server_url=ha.url)
        fake = SimpleNamespace(config=config, api=HaApi(config), tokens=None, profile=make_profile(app),
                               onboarding_finished=lambda: None, open_settings=lambda: None, quit=lambda: None)
        win = MainWindow(fake)
        _keep.extend([ha, fake, win])

        # Verborgen gestart (--hidden): nog niets laden, dus ook geen renderproces.
        win.show_browser()
        self.assertTrue(win.view.url().isEmpty())
        win.show()
        wait_until(lambda: not win.view.url().isEmpty())
        page = win.view.page()
        wait_until(lambda: page.renderProcessPid() > 0)

        win.hide()
        wait_until(lambda: page.lifecycleState() == S.Frozen)
        win._discard_timer.timeout.emit()
        wait_until(lambda: page.lifecycleState() == S.Discarded)
        self.assertEqual(page.renderProcessPid(), 0)

        win.show()
        wait_until(lambda: page.lifecycleState() == S.Active and page.renderProcessPid() > 0)
        self.assertFalse(win._discard_timer.isActive())
        win.hide()
        win.view.setPage(None)

    def test_background_follows_theme(self):
        from ha_desktop.webview import HaView, css_rgb, make_profile

        self.assertEqual(css_rgb("rgb(17, 18, 19)"), QColor(17, 18, 19))
        for other in (None, "", "rgba(0, 0, 0, 0)", "color(srgb 0 0 0)"):
            self.assertIsNone(css_rgb(other))
        view = HaView(Config(server_url="http://ha.example"), make_profile(app))
        _keep.append(view)
        page = view.page()
        self.assertEqual(page.backgroundColor(), view.palette().window().color())
        view.show()
        view.setHtml("<html style='background:#111213'><title>a</title></html>")
        wait_until(lambda: page.backgroundColor() == QColor("#111213"), 15000)
        # Ander thema, zonder te herladen: volgt bij de volgende paginawissel (nieuwe titel).
        page.runJavaScript("document.documentElement.style.background = '#204060'; document.title = 'b'")
        wait_until(lambda: page.backgroundColor() == QColor("#204060"))
        view.hide()
        view.setPage(None)

    def test_waiting_notifications_capped(self):
        from ha_desktop import notifier as notifier_module

        script = Path(self.tmp.name) / "notify-send"
        script.write_text("#!/bin/sh\nexec sleep 30\n")
        script.chmod(0o755)
        n = notifier_module.Notifier()
        n._notify_send = str(script)
        for i in range(notifier_module.MAX_WAITING + 3):
            n.show("t", str(i))
        self.assertEqual(len(n._procs), notifier_module.MAX_WAITING)
        procs = list(n._procs)
        n.close_all()
        self.assertEqual(n._procs, [])
        self.assertTrue(all(p.state() == p.ProcessState.NotRunning for p in procs))


if __name__ == "__main__":
    unittest.main()
