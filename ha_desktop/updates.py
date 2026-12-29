"""Kijkt één keer per dag op GitHub of er een nieuwere versie is.

Windows (via de installer geïnstalleerd): haalt de nieuwe installer alvast op en controleert de
SHA-256 van GitHub; installeren gebeurt pas na een klik. Elders alleen een link naar de download.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ha_desktop import __version__
from ha_desktop.config import cache_dir

log = logging.getLogger(__name__)

LATEST_URL = "https://api.github.com/repos/Svenvdp21/ha-desktop/releases/latest"
RELEASES_URL = "https://github.com/Svenvdp21/ha-desktop/releases/"
# Klikdoel van de melding als de update al klaarstaat.
INSTALL_TARGET = "ha-desktop:install-update"
INSTALLER = "HomeAssistantDesktop-{version}-windows-x64-setup.exe"
INSTALLER_RE = re.compile(r"HomeAssistantDesktop-[\d.]+-windows-x64-setup\.exe(\.part)?", re.ASCII)
MAX_SIZE = 600 * 1024 * 1024
SOFTWARE_FLAG = "--disable-gpu-compositing"
FIRST_CHECK_MS = 30_000
# Elk uur kijken of er een dag voorbij is: een lange timer staat stil tijdens de slaapstand.
TICK_MS = 60 * 60_000
INTERVAL_S = 24 * 60 * 60


def self_updating() -> bool:
    """Zelf gedownloade build? Bij een rpm regelt dnf de updates, bij de broncode git."""
    return bool(getattr(sys, "frozen", False))


def parse_version(text) -> tuple[int, ...] | None:
    """"v0.5.10" -> (0, 5, 10); alles wat geen gewone versie is geeft None."""
    match = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", text, re.ASCII) if isinstance(text, str) else None
    return tuple(map(int, match.groups())) if match else None


def is_newer(version, current: str = __version__) -> bool:
    new, old = parse_version(version), parse_version(current)
    return bool(new and old and new > old)


def release_url(version: str) -> str:
    return f"{RELEASES_URL}tag/v{version}"


def can_install() -> bool:
    """Alleen als onze eigen Windows-installer deze app heeft neergezet."""
    return (sys.platform == "win32" and self_updating()
            and (Path(sys.executable).parent / "unins000.exe").is_file())


def file_hash(path: Path) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return ""


def installer_digest(release: dict, name: str) -> str:
    """SHA-256 die GitHub voor dit bestand opgeeft, of "" (dan niet zelf installeren)."""
    assets = release.get("assets")
    for asset in assets if isinstance(assets, list) else []:
        if isinstance(asset, dict) and asset.get("name") == name:
            match = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest")))
            return match.group(1) if match else ""
    return ""


def clean_downloads(folder: Path, keep: str = "") -> None:
    """Ruim eerder opgehaalde installers op; andere bestanden blijven staan."""
    try:
        for path in folder.iterdir():
            if path.name != keep and INSTALLER_RE.fullmatch(path.name) and path.is_file():
                try:
                    path.unlink()
                except OSError as exc:  # bijv. een installer die nog draait
                    log.info("Kan %s nog niet opruimen: %s", path, exc)
    except OSError:
        pass  # map bestaat nog niet


class UpdateChecker(QObject):
    # Versienummer zonder "v".
    available = Signal(str)

    def __init__(self, enabled, parent: QObject | None = None) -> None:
        """enabled() wordt bij elke controle gevraagd, zodat het vinkje meteen werkt."""
        super().__init__(parent)
        self._enabled = enabled
        self._last = 0.0
        self._nam: QNetworkAccessManager | None = None
        # Gecontroleerde installer die klaarstaat, met zijn SHA-256.
        self.ready: Path | None = None
        self._digest = ""
        self._timer = QTimer(self, interval=TICK_MS)
        self._timer.timeout.connect(self.check)

    def start(self) -> None:
        self._timer.start()
        QTimer.singleShot(FIRST_CHECK_MS, self, self.check)

    def check(self) -> None:
        # abs: ook na het terugzetten van de klok blijft het bij hooguit een dag wachten.
        if not self._enabled() or abs(time.time() - self._last) < INTERVAL_S:
            return
        self._nam = self._nam or QNetworkAccessManager(self)
        reply = self._get(LATEST_URL)
        reply.finished.connect(lambda: self._done(reply))

    def _get(self, url: str) -> QNetworkReply:
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(30_000)  # zo lang geen enkele byte: afbreken
        # GitHub eist een User-Agent; bewust zonder versie, systeem of andere gegevens.
        request.setRawHeader(b"User-Agent", b"ha-desktop")
        return self._nam.get(request)

    def _done(self, reply: QNetworkReply) -> None:
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            log.info("Updatecontrole mislukt: %s", reply.errorString())  # over een uur opnieuw
            return
        self._last = time.time()
        try:
            release = json.loads(bytes(reply.readAll().data()))
            tag = release.get("tag_name")
        except (ValueError, AttributeError):
            return
        if not self._enabled() or not is_newer(tag):
            return
        version = tag.removeprefix("v")
        name = INSTALLER.format(version=version)
        digest = installer_digest(release, name) if can_install() else ""
        if digest:
            self._fetch(version, name, digest)
        else:
            self.available.emit(version)

    def _fetch(self, version: str, name: str, digest: str) -> None:
        folder = cache_dir() / "updates"
        path, part = folder / name, folder / f"{name}.part"
        self.ready = None
        clean_downloads(folder, keep=name)

        def finish(ok: bool) -> None:
            self.ready, self._digest = (path, digest) if ok else (None, "")
            if self._enabled():
                self.available.emit(version)

        if file_hash(path) == digest:
            finish(True)  # eerder al opgehaald
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
            out = open(part, "wb")
        except OSError as exc:
            log.warning("Kan de update niet bewaren: %s", exc)
            finish(False)
            return
        reply = self._get(f"{RELEASES_URL}download/v{version}/{name}")
        failed: list[object] = []

        def read() -> None:
            try:
                if not failed:
                    out.write(bytes(reply.readAll().data()))
                    if out.tell() > MAX_SIZE:
                        raise OSError("bestand te groot")
            except OSError as exc:
                failed.append(exc)
                reply.abort()

        def done() -> None:
            read()
            reply.deleteLater()
            try:
                out.close()
                if reply.error() != QNetworkReply.NetworkError.NoError:
                    failed.append(reply.errorString())
                if not failed and file_hash(part) != digest:
                    failed.append("SHA-256 klopt niet")
                if failed:
                    part.unlink(missing_ok=True)
                else:
                    os.replace(part, path)
            except OSError as exc:
                failed.append(exc)
            if failed:
                log.warning("Update ophalen mislukt: %s", failed[0])
            finish(not failed)

        reply.readyRead.connect(read)
        reply.finished.connect(done)

    def launch_installer(self) -> bool:
        """Start de klaarstaande installer; daarna moet de app meteen afsluiten."""
        if self.ready is None or file_hash(self.ready) != self._digest:
            self.ready = None
            return False
        env = QProcessEnvironment.systemEnvironment()
        # De app die de installer straks start, hoort niets van dit proces te erven.
        env.insert("PYINSTALLER_RESET_ENVIRONMENT", "1")
        flags = env.value("QTWEBENGINE_CHROMIUM_FLAGS", "").replace(SOFTWARE_FLAG, "").strip()
        env.insert("QTWEBENGINE_CHROMIUM_FLAGS", flags) if flags else env.remove("QTWEBENGINE_CHROMIUM_FLAGS")
        proc = QProcess()
        proc.setProgram(str(self.ready))
        proc.setArguments(["/SILENT", "/NORESTART", "/FORCECLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS",
                           "/RELAUNCH=1"])
        proc.setProcessEnvironment(env)
        started = proc.startDetached()
        return bool(started[0] if isinstance(started, tuple) else started)
