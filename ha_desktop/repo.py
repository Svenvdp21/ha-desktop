"""Fedora-rpm: de COPR-repo toevoegen, zodat updates via Discover/Software en dnf binnenkomen."""

from __future__ import annotations

import configparser
import logging
import platform
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QProcess

log = logging.getLogger(__name__)

COPR = "svenvdp21/ha-desktop"
# Vaste paden: dit draait als beheerder, dus niet zoeken in het PATH van de gebruiker.
PKEXEC, DNF = Path("/usr/bin/pkexec"), Path("/usr/bin/dnf")
COMMAND = ["dnf", "copr", "enable", "-y", COPR]
REPO_DIR = Path("/etc/yum.repos.d")
# COPR en de eigen repo op GitHub Pages; een van beide is genoeg.
REPO_URLS = (f"/results/{COPR}/", "svenvdp21.github.io/ha-desktop")
# pkexec: wachtwoordvenster weggeklikt.
DISMISSED = 126


def rpm_on_fedora() -> bool:
    """Geïnstalleerd als pakket op een gewone Fedora (niet Silverblue/Kinoite, daar werkt dnf anders)."""
    if not sys.platform.startswith("linux") or getattr(sys, "frozen", False):
        return False
    try:
        distro = platform.freedesktop_os_release().get("ID")
    except OSError:
        return False
    return (distro == "fedora" and Path(__file__).is_relative_to("/usr/lib")
            and not Path("/run/ostree-booted").exists())


def has_repo() -> bool:
    try:
        files = sorted(REPO_DIR.glob("*.repo"))
    except OSError:
        return False
    for path in files:
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, configparser.Error):
            continue
        for section in parser.sections():
            repo = parser[section]
            if (any(url in repo.get("baseurl", "") for url in REPO_URLS)
                    and repo.get("enabled", "1").strip().lower() in ("1", "true", "yes", "on")):
                return True
    return False


def can_add() -> bool:
    return PKEXEC.exists() and DNF.exists()


def add_repo(done) -> None:
    """Vraagt via het systeem om het wachtwoord; done(exitcode, foutmelding) na afloop."""
    # Aan de app gehangen: het instellingenvenster mag intussen dicht zonder dnf af te breken.
    proc = QProcess(QCoreApplication.instance())
    proc.setProgram(str(PKEXEC))
    proc.setArguments([str(DNF), *COMMAND[1:]])
    proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

    def finish(code: int) -> None:
        output = bytes(proc.readAll().data()).decode(errors="replace").strip()
        if code:
            log.warning("Repo toevoegen mislukt (%s): %s", code, output)
        proc.deleteLater()
        done(code, output.splitlines()[-1] if output else "")

    proc.finished.connect(
        lambda code, status: finish(code if status == QProcess.ExitStatus.NormalExit else -1))
    proc.errorOccurred.connect(
        lambda error: finish(-1) if error == QProcess.ProcessError.FailedToStart else None)
    proc.start()
    proc.closeWriteChannel()
