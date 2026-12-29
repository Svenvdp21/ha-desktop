"""Hoofdvenster, systeemvak en het samenvoegen van alle onderdelen."""

from __future__ import annotations

import argparse
import copy
import getpass
import logging
import os
import sys

from PySide6.QtCore import QLibraryInfo, QLocale, QRect, QSize, QTimer, QTranslator, QUrl, Qt
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from ha_desktop import APP_ID, APP_NAME, __version__, kwin
from ha_desktop.config import Config, TokenStore, hardware_acceleration_enabled
from ha_desktop.designer import LayoutEditor
from ha_desktop.haapi import HaApi
from ha_desktop.i18n import _, language
from ha_desktop.notifier import Notifier, notification_target
from ha_desktop.onboarding import Onboarding, _card, _title, _wrap
from ha_desktop.panel import QuickPanel, context_panel
from ha_desktop.push import PushClient
from ha_desktop.quick import QuickClient, entity_name, rename_tile
from ha_desktop.resources import app_icon
from ha_desktop.settings import SettingsDialog
from ha_desktop.updates import (
    INSTALL_TARGET, RELEASES_URL, SOFTWARE_FLAG, UpdateChecker, release_url, self_updating,
)
from ha_desktop.webview import HaView, make_profile

log = logging.getLogger(__name__)

RETRY_SECONDS = 10
# Verborgen venster (systeemvak): de pagina meteen pauzeren en na deze tijd helemaal
# uit het geheugen halen. Bij weer tonen laadt Qt hem vanzelf opnieuw.
DISCARD_AFTER_MS = 5 * 60_000
INSTANCE_KEY = f"{APP_ID}-{getpass.getuser()}"


class ErrorPage(QWidget):
    """Wordt getoond als de server onbereikbaar is; probeert automatisch opnieuw."""

    def __init__(self, retry, settings, parent=None) -> None:
        super().__init__(parent)
        self._retry = retry
        self.detail = _wrap("")
        self.countdown = QLabel()
        again = QPushButton(_("Try again now"))
        again.clicked.connect(self._fire)
        other = QPushButton(_("Settings…"))
        other.clicked.connect(settings)
        row = QWidget()
        buttons = QHBoxLayout(row)
        buttons.addWidget(other)
        buttons.addStretch(1)
        buttons.addWidget(again)
        QVBoxLayout(self).addWidget(_card(_title(_("Can't connect to Home Assistant")),
                                          self.detail, self.countdown, row))
        self._remaining = 0
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._tick)

    def show_error(self, message: str) -> None:
        self.detail.setText(message)
        self._remaining = RETRY_SECONDS
        self._tick_label()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._remaining -= 1
        if self._remaining <= 0:
            self._fire()
        else:
            self._tick_label()

    def _tick_label(self) -> None:
        self.countdown.setText(_("Retrying automatically in {seconds} s…").format(seconds=self._remaining))

    def _fire(self) -> None:
        self._timer.stop()
        self._retry()


class MainWindow(QMainWindow):
    def __init__(self, app: "HaDesktop") -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1280, 820)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.onboarding = Onboarding(app.config, app.api, app.tokens)
        self.onboarding.finished.connect(app.onboarding_finished)

        browser = QWidget()
        col = QVBoxLayout(browser)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.banner = self._make_banner()
        col.addWidget(self.banner)
        self.view = HaView(app.config, app.profile)
        self.view.settings_requested.connect(app.open_settings)
        self.view.load_failed.connect(self._load_failed)
        self.view.titleChanged.connect(self._title_changed)
        self.view.loadFinished.connect(self._load_finished)
        col.addWidget(self.view)

        self.error = ErrorPage(self.view.reload, app.open_settings)

        for page in (self.onboarding, browser, self.error):
            self.stack.addWidget(page)
        self.browser_page = browser

        shortcuts = [
            (QKeySequence.StandardKey.Refresh, self.view.reload),
            ("Ctrl+R", self.view.reload),
            ("Alt+Left", self.view.back),
            ("Alt+Right", self.view.forward),
            ("Alt+Home", lambda: self.view.open_path("")),
            ("F11", self.toggle_fullscreen),
            ("Ctrl+=", lambda: self.view.change_zoom(0.1)),
            ("Ctrl++", lambda: self.view.change_zoom(0.1)),
            ("Ctrl+-", lambda: self.view.change_zoom(-0.1)),
            ("Ctrl+0", lambda: self.view.change_zoom(None)),
            ("Ctrl+,", app.open_settings),
            ("Ctrl+Q", app.quit),
        ]
        for key, slot in shortcuts:
            QShortcut(QKeySequence(key), self, activated=slot)

        # Pagina pas laden als het venster echt zichtbaar is (bijv. niet bij --hidden).
        self._deferred: str | None = None
        self._discard_timer = QTimer(self, singleShot=True, interval=DISCARD_AFTER_MS)
        self._discard_timer.timeout.connect(lambda: self._set_page_state(QWebEnginePage.LifecycleState.Discarded))

    def _make_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("banner")
        banner.setStyleSheet("#banner { background: palette(alternate-base); border-bottom: 1px solid palette(mid); }")
        row = QHBoxLayout(banner)
        row.setContentsMargins(12, 6, 6, 6)
        row.addWidget(QLabel(_("Get Home Assistant notifications on this computer?")), 1)
        setup = QPushButton(_("Set up…"))
        setup.clicked.connect(self.app.open_settings)
        dismiss = QPushButton(_("Not now"))
        dismiss.setFlat(True)
        dismiss.clicked.connect(self._dismiss_banner)
        row.addWidget(setup)
        row.addWidget(dismiss)
        banner.hide()
        return banner

    def _dismiss_banner(self) -> None:
        self.app.config.notif_prompt_dismissed = True
        self.app.config.save()
        self.banner.hide()

    def update_banner(self) -> None:
        cfg = self.app.config
        self.banner.setVisible(not cfg.notifications and not cfg.notif_prompt_dismissed)

    def show_onboarding(self) -> None:
        self.error.stop()
        self.onboarding.restart()
        self.stack.setCurrentWidget(self.onboarding)

    def show_browser(self, target: str = "") -> None:
        self.error.stop()
        self.stack.setCurrentWidget(self.browser_page)
        self.update_banner()
        if self.isVisible() and not self.isMinimized():
            self._deferred = None
            self.view.open_path(target)
        else:
            self._deferred = target

    # -- geheugen sparen als het venster verborgen is ---------------------------

    def _set_page_state(self, state) -> None:
        page = self.view.page()
        # Qt staat Frozen/Discarded alleen toe voor een onzichtbare pagina.
        if page and not page.isVisible() and page.lifecycleState() != state:
            if state == QWebEnginePage.LifecycleState.Frozen and \
                    page.lifecycleState() == QWebEnginePage.LifecycleState.Discarded:
                return
            page.setLifecycleState(state)

    def _went_away(self) -> None:
        self.error.stop()
        # Eerst laten verwerken dat de pagina onzichtbaar is, dan bevriezen (geen CPU meer).
        QTimer.singleShot(0, lambda: self._set_page_state(QWebEnginePage.LifecycleState.Frozen))
        self._discard_timer.start()

    def _came_back(self) -> None:
        self._discard_timer.stop()
        if self._deferred is not None and self.stack.currentWidget() is self.browser_page:
            target, self._deferred = self._deferred, None
            self.view.open_path(target)
        elif self.stack.currentWidget() is self.error:
            self.view.reload()  # Meteen opnieuw proberen in plaats van af te tellen.
        # Een bevroren/verwijderde pagina wordt door Qt zelf weer actief (en zo nodig herladen).

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if not self.isVisible():
            self._went_away()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.isMinimized():
            self._came_back()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self._went_away() if self.isMinimized() else self._came_back()

    def _load_failed(self, message: str) -> None:
        if self.stack.currentWidget() is self.onboarding:
            return
        self.stack.setCurrentWidget(self.error)
        self.error.show_error(_("{url} can't be reached.").format(url=self.app.config.server_url)
                              + f"<br><small>{message}</small>")
        if not self.isVisible() or self.isMinimized():
            self.error.stop()  # Niet op de achtergrond blijven herladen; bij tonen opnieuw.

    def _load_finished(self, ok: bool) -> None:
        if ok and self.stack.currentWidget() is self.error:
            self.error.stop()
            self.stack.setCurrentWidget(self.browser_page)

    def _title_changed(self, title: str) -> None:
        # HA zet bijv. "Overzicht – Home Assistant"; houd het kort.
        title = title.replace(" – Home Assistant", "").replace(" - Home Assistant", "").strip()
        self.setWindowTitle(f"{title} — {APP_NAME}" if title and "://" not in title else APP_NAME)

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def closeEvent(self, event) -> None:
        if self.app.tray and self.app.config.close_to_tray and not self.app.quitting:
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.app.quit()


class HaDesktop:
    def __init__(self, qapp: QApplication, start_hidden: bool) -> None:
        self.qapp = qapp
        self.quitting = False
        self.config = Config.load()
        self.tokens = TokenStore()
        self.api = HaApi(self.config)
        self.profile = make_profile(qapp)
        self.push = PushClient(self.config)
        self.notifier = Notifier()
        self.quick = QuickClient(self.config)
        self._panel: QuickPanel | None = None
        # Instellingen of ontwerper; nooit allebei, anders overschrijft de een de indeling van de ander.
        self._dialog: QDialog | None = None
        self.tray: QSystemTrayIcon | None = None

        self.window = MainWindow(self)
        self._setup_tray()
        self.notifier.set_tray(self.tray)
        self.notifier.clicked.connect(self.open_target)
        self.push.notification.connect(self._on_notification)
        self.push.status_changed.connect(self._on_push_status)
        self.quick.call_failed.connect(lambda message: self.notifier.show(APP_NAME, message))
        self.updates = UpdateChecker(lambda: self.config.check_updates and self.config.is_configured, qapp)
        self.updates.available.connect(self._update_available)
        if self_updating():
            self.updates.start()
        self.profile.setNotificationPresenter(self._present_web_notification)
        if sys.platform == "darwin":
            # Klik op het Dock-icoon: verborgen venster weer tonen.
            qapp.applicationStateChanged.connect(self._on_app_state)

        if self.config.is_configured:
            self.window.show_browser()
            self.restart_push()
            self.restart_quick()
        else:
            self.window.show_onboarding()

        if not (start_hidden and self.tray and self.config.is_configured):
            self.show_window()

    # -- venster en systeemvak -----------------------------------------------

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(app_icon(), self.qapp)
        tray.setToolTip(APP_NAME)
        # Rechtsklik: waar het kan het tegelpaneel (Openen enz. staan daar onderin), anders een menu.
        # Windows meldt die rechtsklik zelf (activated: Context) en krijgt dus geen menu.
        if not (context_panel() and sys.platform == "win32"):
            menu = QMenu()
            if context_panel():
                # KDE: Qt geeft de rechtsklik niet door, wel dat het menu open wil. Leeg toont Plasma het niet.
                menu.aboutToShow.connect(self._toggle_panel)
            else:
                menu.addAction(QAction(_("Quick controls…"), menu, triggered=self.open_panel))
                menu.addSeparator()
                for text, slot in [(_("Open"), self.show_window), (_("Reload"), self.window.view.reload),
                                   (_("Settings…"), self.open_settings)]:
                    menu.addAction(QAction(text, menu, triggered=slot))
                menu.addSeparator()
                menu.addAction(QAction(_("Quit"), menu, triggered=self.quit))
            tray.setContextMenu(menu)
            self._tray_menu = menu
        tray.activated.connect(self._tray_activated)
        tray.show()
        self.tray = tray

    def _tray_activated(self, reason) -> None:
        Reason = QSystemTrayIcon.ActivationReason
        if reason == Reason.Trigger:
            if self.window.isVisible() and self.window.isActiveWindow():
                self.window.hide()
            else:
                self.show_window()
        elif reason == Reason.Context and self.tray.contextMenu() is None:
            self._toggle_panel()

    def show_window(self) -> None:
        self.window.show()
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def _panel_anchor(self) -> QRect:
        anchor = self.tray.geometry() if self.tray else QRect()
        if anchor.isEmpty():
            # Linux-panelen geven de plek van het icoon niet door; de muis staat er vlakbij.
            anchor = QRect(QCursor.pos(), QSize(1, 1))
        return anchor

    @property
    def panel(self) -> QuickPanel:
        """Pas bij het eerste gebruik gemaakt: dat laadt het iconenlettertype en vraagt KWin om hulp."""
        if self._panel is None:
            self._panel = QuickPanel(self.quick)
            self._panel.open_requested.connect(self.show_window)
            self._panel.settings_requested.connect(self.open_settings)
            self._panel.design_requested.connect(self.design_quick)
            self._panel.rename_requested.connect(self.rename_quick)
            self._panel.quit_requested.connect(self.quit)
        return self._panel

    def _toggle_panel(self) -> None:
        # Een open dialoog blokkeert het paneel; haal dan liever die dialoog naar voren.
        if not self._dialog_open():
            self.panel.toggle(self._panel_anchor())

    def open_panel(self) -> None:
        anchor = self._panel_anchor()
        # Pas tonen als het tray-menu helemaal dicht is, anders sluit de popup meteen weer.
        QTimer.singleShot(0, lambda: self._dialog_open() or self.panel.popup(anchor))

    def open_target(self, target: str) -> None:
        if target == INSTALL_TARGET:
            self.install_update()
            return
        if target.startswith(RELEASES_URL):
            QDesktopServices.openUrl(QUrl(target))
            return
        self.show_window()
        if self.config.is_configured:
            self.window.show_browser(target)

    def open_settings(self) -> None:
        if not self.config.is_configured or self._dialog_open():
            return
        self.show_window()
        dialog = SettingsDialog(self.config, self.api, self.tokens, self.push,
                                self.tray is not None, self.window,
                                update_ready=self.updates.ready is not None)
        install = []
        dialog.install_update.connect(lambda: install.append(True))
        dialog.change_server.connect(self.change_server)
        dialog.open_path.connect(self.open_target)
        dialog.notifications_changed.connect(self.restart_push)
        dialog.notifications_changed.connect(self.window.update_banner)
        dialog.quick_changed.connect(self.restart_quick)
        self._run_dialog(dialog)
        dialog.deleteLater()
        if install:
            self.install_update()

    def design_quick(self) -> None:
        """Potlood in de snelbediening: de ontwerper zonder omweg; OK bewaart meteen."""
        cfg = self.config
        if not cfg.is_configured or self._dialog_open():
            return
        server = cfg.server_url
        editor = LayoutEditor(cfg, self.api, self.tokens, copy.deepcopy(cfg.quick_layout),
                              columns=cfg.quick_columns, size=cfg.quick_size)
        accepted = self._run_dialog(editor) and cfg.server_url == server
        if accepted:
            cfg.quick_layout = editor.layout()
            cfg.quick_columns, cfg.quick_size = editor.columns.currentData(), editor.tile_size.currentData()
            cfg.save()
        if accepted or editor.token_saved:
            self.restart_quick()
        editor.deleteLater()

    def rename_quick(self, entry: dict) -> None:
        """Rechtsklik op een tegel: andere naam, of leeg voor die uit Home Assistant."""
        cfg = self.config
        if not cfg.is_configured or self._dialog_open():
            return
        server, entity_id = cfg.server_url, entry["entity_id"]
        # Nu opvragen: valt de verbinding intussen weg, dan is de naam uit HA onbekend.
        original = entity_name(entity_id, self.quick.states.get(entity_id))
        dialog = QInputDialog()
        dialog.setWindowTitle(_("Rename — {app}").format(app=APP_NAME))
        dialog.setLabelText(_("New name for “{name}”.\nLeave empty for the name from Home Assistant.").format(
            name=original))
        dialog.setTextValue(entry.get("name") or original)
        dialog.setOkButtonText(_("OK"))
        dialog.setCancelButtonText(_("Cancel"))
        dialog.resize(420, dialog.sizeHint().height())
        if self._run_dialog(dialog) and cfg.server_url == server:
            name = dialog.textValue().strip()
            layout = rename_tile(cfg.quick_layout, entry, "" if name == original else name)
            if layout != cfg.quick_layout:
                cfg.quick_layout = layout
                cfg.save()
                self.restart_quick()
        dialog.deleteLater()

    def _dialog_open(self) -> bool:
        """Staat er al een venster open? Haal dat dan naar voren."""
        if self._dialog is None:
            return False
        self._dialog.raise_()
        self._dialog.activateWindow()
        return True

    def _run_dialog(self, dialog: QDialog) -> bool:
        self._dialog = dialog
        try:
            return bool(dialog.exec())
        finally:
            self._dialog = None

    def change_server(self) -> None:
        self.push.stop()
        self.quick.configure("", "", [])
        self.window.show_onboarding()

    def onboarding_finished(self) -> None:
        self.window.show_browser()
        self.restart_push()
        self.restart_quick()

    def quit(self) -> None:
        if self.quitting:
            return  # bijv. de installer die ook nog vraagt om te sluiten
        self.quitting = True
        self.push.stop()
        self.quick.stop()
        if self._panel:
            self._panel.close()
            kwin.unload()
        self.notifier.close_all()
        # Pagina vóór het profiel opruimen, anders klaagt QtWebEngine.
        self.window.view.setPage(None)
        if self.tray:
            self.tray.hide()
        self.qapp.quit()

    # -- snelbediening -------------------------------------------------------

    def restart_quick(self) -> None:
        cfg = self.config
        layout = cfg.quick_layout if cfg.is_configured else []
        self.quick.configure(cfg.server_url, self.tokens.get(cfg.server_url) if layout else "", layout)

    # -- meldingen ------------------------------------------------------------

    def restart_push(self) -> None:
        cfg = self.config
        token = self.tokens.get(cfg.server_url) if cfg.notifications else ""
        if cfg.notifications and cfg.is_registered and token:
            self.push.start(cfg.server_url, token, cfg.webhook_id)
        else:
            self.push.stop()

    def _on_notification(self, event: dict) -> None:
        self.notifier.show(str(event.get("title") or ""), str(event.get("message") or ""),
                           notification_target(event))

    def _update_available(self, version: str) -> None:
        """Eén melding per versie; daarna staat hij nog in Instellingen."""
        if version == self.config.update_notified:
            return
        if self._dialog is not None:
            # Een open venster kan halverwege een wijziging zijn; dan niet opslaan.
            QTimer.singleShot(60_000, lambda: self._update_available(version))
            return
        self.config.update_notified = version
        self.config.save()
        if self.updates.ready:
            text, target = _("{app} {version} is ready. Click to install; the app restarts."), INSTALL_TARGET
        else:
            text, target = _("{app} {version} is available. Click to download."), release_url(version)
        self.notifier.show(_("Update available"), text.format(app=APP_NAME, version=version), target)

    def install_update(self) -> None:
        # Niet afsluiten onder een open venster: dat kan niet-bewaarde wijzigingen hebben.
        if self.quitting or self._dialog_open() or QApplication.activeModalWidget():
            return
        if self.updates.launch_installer():
            self.quit()
        else:
            QDesktopServices.openUrl(QUrl(f"{RELEASES_URL}latest"))

    def _on_push_status(self, state: str, detail: str) -> None:
        if self.tray:
            text = {"connected": _("notifications active"), "error": _("notifications: error"),
                    "connecting": _("connecting…")}.get(state, _("not connected"))
            self.tray.setToolTip(f"{APP_NAME} — {text}")
        if state == "error":
            self.notifier.show(APP_NAME, detail)

    def _present_web_notification(self, notification) -> None:
        self.notifier.show(notification.title(), notification.message())

    def _on_app_state(self, state) -> None:
        if (state == Qt.ApplicationState.ApplicationActive and not self.quitting
                and self._dialog is None and not self.window.isVisible()
                and not (self._panel and self._panel.isVisible())):
            self.show_window()

    def wake(self) -> None:
        """Aangeroepen als een tweede instantie wordt gestart."""
        self.show_window()
        self.push.reconnect_now()
        self.quick.reconnect_now()


def _claim_single_instance(app: HaDesktop | None = None) -> QLocalServer | None:
    socket = QLocalSocket()
    socket.connectToServer(INSTANCE_KEY)
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return None
    QLocalServer.removeServer(INSTANCE_KEY)
    server = QLocalServer()
    server.listen(INSTANCE_KEY)
    return server


def _userns_restricted() -> bool:
    try:
        with open("/proc/sys/kernel/apparmor_restrict_unprivileged_userns") as f:
            return f.read().strip() == "1"
    except OSError:
        return False


def _apply_hardware_acceleration() -> None:
    """Moet vóór QApplication: Chromium leest de vlaggen maar één keer."""
    if not hardware_acceleration_enabled():
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} {SOFTWARE_FLAG}".strip()


def _self_test(qapp: QApplication) -> int:
    """Controleert of een gebundelde build compleet is (gebruikt in CI)."""
    from PySide6.QtWebEngineWidgets import QWebEngineView

    from ha_desktop.resources import icon_path

    print("icon:", icon_path().exists(), "| taal:", language(),
          "| keyring:", type(TokenStore()._keyring or TokenStore()._secret).__name__)
    view = QWebEngineView()
    result: list[bool] = []
    view.loadFinished.connect(lambda ok: (result.append(ok), qapp.quit()))
    QTimer.singleShot(90_000, qapp.quit)
    view.setHtml("<title>ok</title><p>ok</p>")
    qapp.exec()
    ok = bool(result and result[0] and icon_path().exists())
    print("self-test:", "OK" if ok else "MISLUKT")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="ha-desktop", description=f"{APP_NAME} {__version__}")
    parser.add_argument("--hidden", action="store_true", help=_("start hidden in the system tray"))
    parser.add_argument("--debug", action="store_true", help=_("verbose logging"))
    parser.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)
    args, qt_args = parser.parse_known_args(argv[1:])
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux") and _userns_restricted():
        # Ubuntu 24.04+ staat de Chromium-sandbox alleen toe met een AppArmor-profiel;
        # zonder dat start de webweergave niet. De app laadt alleen je eigen server.
        os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")

    if sys.platform == "win32":
        # Eigen taakbalkgroep en icoon in plaats van die van Python.
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)

    _apply_hardware_acceleration()
    qapp = QApplication([argv[0], *qt_args])
    qapp.setApplicationName("ha-desktop")
    qapp.setApplicationDisplayName(APP_NAME)
    qapp.setApplicationVersion(__version__)
    qapp.setDesktopFileName(APP_ID)
    qapp.setWindowIcon(app_icon())
    qapp.setQuitOnLastWindowClosed(False)
    # Standaardknoppen (Ja/Nee, OK) in dezelfde taal als de app.
    translator = QTranslator(qapp)
    if translator.load(QLocale(language()), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        qapp.installTranslator(translator)

    if args.self_test:
        return _self_test(qapp)

    server = _claim_single_instance()
    if server is None:
        log.info("%s draait al; bestaand venster getoond", APP_NAME)
        return 0

    app = HaDesktop(qapp, args.hidden)

    def on_connection() -> None:
        conn = server.nextPendingConnection()
        conn.readyRead.connect(app.wake)
        conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(on_connection)
    return qapp.exec()
