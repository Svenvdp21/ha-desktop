"""Instellingenvenster."""

from __future__ import annotations

import copy
import os
import shutil
import sys
from html import escape
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ha_desktop import APP_ID, APP_NAME, __version__, repo
from ha_desktop.config import Config, _xdg
from ha_desktop.designer import LayoutEditor
from ha_desktop.i18n import N_, _
from ha_desktop.onboarding import DEVICE_HELP, TOKEN_HELP, TokenForm, _wrap
from ha_desktop.quick import clean_layout
from ha_desktop.updates import INSTALL_TARGET, is_newer, release_url, self_updating

STATE_TEXT = {
    "connected": ("#2a2", N_("● Connected — notifications are coming in")),
    "connecting": ("", N_("● Connecting…")),
    "disconnected": ("#c80", N_("● Not connected")),
    "error": ("#d33", N_("● Error")),
}


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_file() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents" / f"{APP_ID}.plist"
    return _xdg("XDG_CONFIG_HOME", ".config") / "autostart" / f"{APP_ID}.desktop"


def launch_args() -> list[str]:
    """Commando waarmee deze installatie de app start."""
    if getattr(sys, "frozen", False):
        # Gebundelde build; een AppImage draait vanuit een tijdelijke mount.
        return [os.environ.get("APPIMAGE") or sys.executable]
    installed = shutil.which("ha-desktop")
    if installed:
        return [installed]
    package_root = Path(__file__).resolve().parent.parent
    return ["env", f"PYTHONPATH={package_root}", sys.executable, "-m", "ha_desktop"]


def desktop_exec(args: list[str]) -> str:
    """Exec-regel voor een .desktop-bestand (die kent alleen dubbele aanhalingstekens)."""
    return " ".join(f'"{a}"' if " " in a else a for a in args)


def autostart_enabled() -> bool:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, APP_ID)
            return True
        except OSError:
            return False
    return autostart_file().exists()


def set_autostart(enabled: bool) -> None:
    args = [*launch_args(), "--hidden"]
    if sys.platform == "win32":
        import subprocess
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, subprocess.list2cmdline(args))
            else:
                try:
                    winreg.DeleteValue(key, APP_ID)
                except OSError:
                    pass
        return
    path = autostart_file()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        import plistlib

        path.write_bytes(plistlib.dumps({"Label": APP_ID, "ProgramArguments": args, "RunAtLoad": True}))
        return
    path.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        f"Exec={desktop_exec(args)}\n"
        f"Icon={APP_ID}\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


# Ruimte voor de titelbalk en vensterrand, die niet bij de hoogte van het venster horen.
TITLE_BAR = 48


class SettingsDialog(QDialog):
    change_server = Signal()
    open_path = Signal(str)
    notifications_changed = Signal()
    # Indeling of token van de snelbediening veranderd.
    quick_changed = Signal()
    install_update = Signal()

    def __init__(self, config: Config, api, tokens, push, tray_available: bool, parent=None,
                 update_ready: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Settings — {app}").format(app=APP_NAME))
        self.setMinimumWidth(520)
        self.config, self.api, self.tokens, self.push = config, api, tokens, push
        # De groepen scrollen als het scherm te laag is; Opslaan en Annuleren blijven altijd in beeld.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._groups = QWidget()
        self._scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setWidget(self._groups)
        self._groups.setAutoFillBackground(False)
        self._scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(self._scroll, 1)
        layout = QVBoxLayout(self._groups)

        # Server
        server = QGroupBox(_("Server"))
        row = QHBoxLayout(server)
        row.addWidget(QLabel(f"<b>{config.server_url}</b>"), 1)
        change = QPushButton(_("Change server…"))
        change.clicked.connect(self._change_server)
        row.addWidget(change)
        layout.addWidget(server)

        # Meldingen
        notify = QGroupBox(_("Notifications"))
        col = QVBoxLayout(notify)
        self.notify_enabled = QCheckBox(_("Show notifications from Home Assistant"))
        self.notify_enabled.setChecked(config.notifications)
        col.addWidget(self.notify_enabled)
        self.status = _wrap("")
        col.addWidget(self.status)
        col.addWidget(_wrap(_(TOKEN_HELP)))
        col.addWidget(_wrap(_(DEVICE_HELP)))
        make_token = QPushButton(_("Create token in Home Assistant…"))
        make_token.clicked.connect(self._open_token_page)
        col.addWidget(make_token)
        self.token_form = TokenForm(config, api, tokens)
        if tokens.get(config.server_url):
            self.token_form.token.setPlaceholderText(_("A token is saved — leave empty to keep it"))
        self.token_form.registered.connect(self._registered)
        col.addWidget(self.token_form)
        layout.addWidget(notify)
        self.notify_enabled.toggled.connect(self.token_form.setEnabled)
        self.notify_enabled.toggled.connect(lambda _: self._show_status())
        self.token_form.setEnabled(config.notifications)

        # Snelbediening
        quick = QGroupBox(_("Quick controls"))
        row = QHBoxLayout(quick)
        self.quick_label = _wrap("")
        row.addWidget(self.quick_label, 1)
        design = QPushButton(_("Design…"))
        design.clicked.connect(self._design_quick)
        row.addWidget(design)
        layout.addWidget(quick)
        self._quick = copy.deepcopy(config.quick_layout)
        self._columns, self._size = config.quick_columns, config.quick_size
        self._show_quick()

        # Venster
        window = QGroupBox(_("Window"))
        col = QVBoxLayout(window)
        self.close_to_tray = QCheckBox(_("Keep running in the background when closed (system tray)"))
        self.close_to_tray.setChecked(config.close_to_tray and tray_available)
        self.close_to_tray.setEnabled(tray_available)
        if not tray_available:
            self.close_to_tray.setToolTip(_("Your desktop has no system tray."))
        self.autostart = QCheckBox(_("Start at login (hidden)"))
        self.autostart.setChecked(autostart_enabled())
        col.addWidget(self.close_to_tray)
        col.addWidget(self.autostart)
        self.hardware = QCheckBox(_("Hardware acceleration (after restarting the app)"))
        self.hardware.setToolTip(_("Turn this off if the page flickers or shows glitches. Uses more processor "
                                   "power. Quit the app completely and open it again to apply."))
        self.hardware.setChecked(config.hardware_acceleration)
        col.addWidget(self.hardware)
        self.check_updates = QCheckBox(_("Check for updates daily"))
        self.check_updates.setToolTip(_("Asks GitHub for the latest version number. "
                                        "Nothing about you or your Home Assistant is sent."))
        self.check_updates.setChecked(config.check_updates)
        self.check_updates.setVisible(self_updating())  # anders regelt dnf het
        col.addWidget(self.check_updates)
        text = _("Version {version}").format(version=__version__)
        if self_updating() and is_newer(config.update_notified):
            link = _("Install version {version} and restart") if update_ready else _("Download version {version}")
            target = INSTALL_TARGET if update_ready else release_url(config.update_notified)
            text += f" · <a href='{target}'>{link.format(version=config.update_notified)}</a>"
        self.version = _wrap(text)
        self.version.setOpenExternalLinks(False)
        self.version.linkActivated.connect(self._version_link)
        col.addWidget(self.version)
        self.repo_text = _wrap("")
        self.repo_button = QPushButton(_("Add update source…"))
        self.repo_button.clicked.connect(self._add_repo)
        row = QHBoxLayout()
        row.addWidget(self.repo_text, 1)
        row.addWidget(self.repo_button)
        col.addLayout(row)
        self._show_repo()
        layout.addWidget(window)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(_("Save"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(_("Cancel"))
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        self._buttons = QWidget()
        row = QHBoxLayout(self._buttons)
        margins = layout.contentsMargins()
        row.setContentsMargins(margins.left(), 0, margins.right(), margins.bottom())
        row.addWidget(buttons)
        outer.addWidget(self._buttons)

        push.status_changed.connect(self._show_status)
        self._show_status(push.state, push.detail)

    def showEvent(self, event) -> None:
        # Hoogte afstemmen op de omgebroken teksten bij deze breedte, maar niet hoger dan het scherm.
        super().showEvent(event)
        screen = self.screen().availableGeometry()
        wanted = (self._groups.layout().totalHeightForWidth(self.width())
                  + self._buttons.sizeHint().height() + self.layout().spacing())
        height = min(wanted, screen.height() - TITLE_BAR)
        if height != self.height():
            self.resize(self.width(), height)
            bottom = screen.bottom() - height
            if self.y() + TITLE_BAR > bottom:
                self.move(self.x(), max(screen.top(), bottom - TITLE_BAR))

    def _show_status(self, state: str = "", detail: str = "") -> None:
        if not self.notify_enabled.isChecked():
            self.status.setText(_("Off."))
            return
        if not self.config.notifications:
            self.status.setText(_("Not active yet — paste a token below and choose <b>Save</b>."))
            return
        state, detail = state or self.push.state, detail or self.push.detail
        color, text = STATE_TEXT.get(state, ("", state))
        text = f"<span style='color:{color}'>{_(text)}</span>" if color else _(text)
        self.status.setText(text + (f"<br><small>{detail}</small>" if detail else ""))

    def _show_quick(self) -> None:
        layout = clean_layout(self._quick)
        tiles = sum(len(section["entities"]) for section in layout)
        count = (_("Tiles: {tiles} · Sections: {sections}").format(tiles=tiles, sections=len(layout))
                 if tiles else _("Nothing chosen yet."))
        self.quick_label.setText(_("Tiles like in Home Assistant for your lights, switches and scenes, "
                                   "right from the system tray.") + f"<br><b>{count}</b>")

    def _design_quick(self) -> None:
        editor = LayoutEditor(self.config, self.api, self.tokens, self._quick, self,
                              columns=self._columns, size=self._size)
        if editor.exec():
            self._quick = editor.layout()
            self._columns, self._size = editor.columns.currentData(), editor.tile_size.currentData()
            self._show_quick()
        if editor.token_saved:
            self.quick_changed.emit()  # al bewaard, ook als je hierna annuleert
        editor.deleteLater()

    def _show_repo(self, error: str = "") -> None:
        """Alleen voor de Fedora-rpm: komen updates al binnen via Discover en dnf?"""
        rpm = repo.rpm_on_fedora()
        added = rpm and repo.has_repo()
        self.repo_text.setVisible(rpm)
        self.repo_button.setVisible(rpm and not added and repo.can_add())
        self.repo_button.setEnabled(True)
        if added:
            self.repo_text.setText(_("Updates arrive through Discover, Software or dnf."))
            return
        text = error or _("Add the COPR source to get updates through Discover, Software or dnf. "
                          "Your system asks for your password.")
        if error or not repo.can_add():
            text += f"<br><code>sudo {' '.join(repo.COMMAND)}</code>"
            self.repo_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.repo_text.setText(text)

    def _add_repo(self) -> None:
        self.repo_button.setEnabled(False)
        self.repo_text.setText(_("Adding the update source…"))

        def done(code: int, detail: str) -> None:
            if not isValid(self):
                return  # venster intussen gesloten
            failed = code not in (0, repo.DISMISSED)
            self._show_repo(_("Adding failed: {error}").format(error=escape(detail or str(code))) if failed else "")

        repo.add_repo(done)

    def _version_link(self, target: str) -> None:
        if target != INSTALL_TARGET:
            QDesktopServices.openUrl(QUrl(target))
        elif self.token_form.busy.isHidden():  # niet midden in een registratie
            self.install_update.emit()
            self.reject()

    def _open_token_page(self) -> None:
        self.open_path.emit("/profile/security")
        self.reject()

    def _change_server(self) -> None:
        answer = QMessageBox.question(
            self, _("Change server"),
            _("Do you want to connect to a different Home Assistant server? You will go through the "
              "first-time setup again."),
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.reject()
            self.change_server.emit()

    def _apply(self) -> None:
        """Pas pas toe als opslaan lukt; na een mislukte registratie kun je nog annuleren."""
        self.config.close_to_tray = self.close_to_tray.isChecked()
        self.config.hardware_acceleration = self.hardware.isChecked()
        self.config.check_updates = self.check_updates.isChecked()
        self.config.quick_layout = self._quick
        self.config.quick_columns, self.config.quick_size = self._columns, self._size

    def _save(self) -> None:
        set_autostart(self.autostart.isChecked())
        if self.notify_enabled.isChecked():
            # TokenForm registreert indien nodig; _registered past daarna de rest toe.
            self.token_form.submit()
            return
        self._apply()
        if self.config.notifications:
            self.config.notifications = False
            self.notifications_changed.emit()
        self.config.save()
        self.quick_changed.emit()
        self.accept()

    def _registered(self) -> None:
        self._apply()
        self.config.save()
        self.notifications_changed.emit()
        self.quick_changed.emit()  # mogelijk ook een nieuw token
        self.accept()

    def done(self, result: int) -> None:
        try:
            self.push.status_changed.disconnect(self._show_status)
        except RuntimeError:
            pass
        super().done(result)
