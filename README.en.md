<div align="center">

<img src="ha_desktop/data/com.nordicnode.HADesktop.svg" width="128" alt="">

# Home Assistant Desktop

*Unofficial Home Assistant app for Linux*

[🇳🇱 Nederlands](README.md) · **🇬🇧 English**

**Your Home Assistant dashboard as a real desktop app — with notifications on your desktop.**

![License: MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)
![Vibecoded](https://img.shields.io/badge/vibecoded-with%20Claude-D97757?style=flat-square)
![Unofficial](https://img.shields.io/badge/unofficial-not%20by%20Home%20Assistant-lightgrey?style=flat-square)

[![Download](https://img.shields.io/badge/download-RPM-18BCF2?style=for-the-badge&logo=homeassistant&logoColor=white)](../../releases/latest)
![Platforms](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-555?style=for-the-badge)
![Qt](https://img.shields.io/badge/Qt-PySide6-41CD52?style=for-the-badge&logo=qt&logoColor=white)

<img src="docs/screenshots/en/onboarding.png" width="720" alt="Welcome screen">

</div>

---

## 💡 Why this app?

On Linux you can install Home Assistant as a **PWA** (*"Install app"* in your browser).
That works, but you don't get notifications from your automations: the official apps
with push notifications only exist for Android and iOS.

This app **replaces that PWA** and adds what's missing: real **desktop notifications**.
Your PC becomes a device in Home Assistant, just like your phone, and you send
notifications to it with `notify.mobile_app_<name>`.

> 🤖 **Vibecoded.** This app was written entirely by AI (Claude by Anthropic), directed by
> a user without programming experience. It is covered by automated tests and daily use,
> but has not been reviewed by an experienced developer. Use at your own risk; please
> report problems via *Issues*.

## ✨ Features

| | |
|---|---|
| 🏠 **Its own window** | The full Home Assistant interface, without browser tabs or an address bar. |
| 🚀 **Easy setup** | Enter your server address; the app checks that Home Assistant is really running there. |
| 🔐 **Stays logged in** | Log in once, even across restarts. |
| 🔔 **Notifications** | Send notifications from automations to your PC, just like to your phone. Click one and the right page opens. |
| 📥 **System tray** | Keeps running in the background so you don't miss a notification. Can start at login. |
| 💡 **Quick controls** | Tiles like in Home Assistant, right from the system tray: switch lights, switches and scenes and dim lights. You design the layout yourself. |
| 🔒 **Local and secure** | Notifications come straight from your own server, not through a cloud. Your token is stored in the keyring (KWallet / GNOME Keyring). |
| 🔁 **Robust** | Server briefly down or laptop waking from sleep? The app reconnects by itself. |
| 🌍 **English and Dutch** | Follows your system language. |

## 📦 Install

Download the file for your system from **[Releases](../../releases/latest)**:

| System | File | Install |
|---|---|---|
| 🪟 **Windows** 10/11 | `…-windows-x64-setup.exe` | Double-click and follow the steps. No admin rights needed. |
| 🍎 **macOS** Apple Silicon (M1–M4) | `…-macos-arm64.dmg` | Open the dmg and drag the app to *Applications*. |
| 🍎 **macOS** Intel | `…-macos-x86_64.dmg` | Same. |
| 🐧 **Ubuntu / Debian / Mint** | `ha-desktop_…_amd64.deb` | `sudo apt install ./ha-desktop_*_amd64.deb` |
| 🐧 **Fedora** 44 | `ha-desktop-…fc44.noarch.rpm` | `sudo dnf install ./ha-desktop-*.noarch.rpm` |
| 🐧 **Any Linux** | `…-x86_64.AppImage` | Right-click → *Properties* → *Executable*, then double-click. |

<details>
<summary><b>Fedora: add as a repo (automatic updates)</b></summary>

<br>

Via **COPR** (recommended; built for Fedora 43, 44, 45 and Rawhide):

```sh
sudo dnf copr enable svenvdp21/ha-desktop
sudo dnf install ha-desktop
```

Or via this project's **own repo** (Fedora 44):

```sh
sudo dnf config-manager addrepo --from-repofile=https://svenvdp21.github.io/ha-desktop/ha-desktop.repo
sudo dnf install ha-desktop
```

Updates then arrive through `dnf upgrade` or Discover/Software. The packages are signed;
the first time, dnf asks whether you trust the key (fingerprint
`8EA3 A1F2 1D6D 751D 4A4B 4E57 555E 1BD8 3947 0668`).
</details>

<details>
<summary><b>Windows or macOS shows a warning</b></summary>

<br>

The app is not *signed* (that costs money with Microsoft and Apple), so your system doesn't
know the publisher.

- **Windows:** at *"Windows protected your PC"* click **More info** → **Run anyway**.
- **macOS:** open the app once, click **Done**, then go to **System Settings → Privacy &
  Security**. At the bottom, next to Home Assistant Desktop, click **Open Anyway**.
  Or in Terminal: `xattr -dr com.apple.quarantine "/Applications/Home Assistant Desktop.app"`
</details>

<details>
<summary><b>Linux: notifications and keyring</b></summary>

<br>

Notifications use `notify-send` (package `libnotify-bin` on Debian/Ubuntu, `libnotify` on
Fedora). The token goes to GNOME Keyring or KWallet. On Ubuntu 24.04+ the web view in the .deb
and AppImage runs without the Chromium sandbox, because AppArmor blocks it otherwise; the app
only loads your own server.
</details>

<details>
<summary><b>Verify your download</b></summary>

<br>

Every release includes a `SHA256SUMS` file. Check your download with:

```sh
sha256sum -c SHA256SUMS --ignore-missing
```

Every file also has a GitHub **build attestation**: proof that it was built by the workflow in
this repository and not modified afterwards. To verify (with the GitHub CLI):

```sh
gh attestation verify <file> --repo Svenvdp21/ha-desktop
```
</details>

<details>
<summary><b>From source</b></summary>

<br>

You need Python 3 and PySide6 with QtWebEngine (Fedora: `python3-pyside6`,
Arch: `pyside6`, Debian/Ubuntu: the `python3-pyside6.*` packages or `pip install PySide6`).

```sh
git clone https://github.com/Svenvdp21/ha-desktop.git
cd ha-desktop
./install.sh            # adds the app to your menu
./install.sh --remove   # remove it again
```

Keep the folder afterwards: the app runs from it.
</details>

## 🚀 First run

1. Enter your server address, for example `http://homeassistant.local:8123` or your
   Home Assistant Link address. If you use a self-signed certificate, the app asks
   whether you want to trust it.
2. Log in as usual. Tick **Keep me logged in**.
3. Want notifications? Follow the steps below, or choose *Skip* and do it later.

## 🔔 Setting up notifications

<img align="right" src="docs/screenshots/en/settings.png" width="340" alt="Settings">

Notifications use a **token**: a kind of password the app uses to talk to your server
on its own.

1. Open the settings in the app (`Ctrl+,`) and click
   **Create token in Home Assistant…**
2. Scroll **all the way down** to *Long-lived access tokens* and click
   **Create token**.
3. Copy the token right away (you only see it once), paste it into the app and click
   **Save**.

Your PC is now a device in Home Assistant. Send a notification with:

```yaml
action: notify.mobile_app_my_laptop   # your device name
data:
  title: Doorbell
  message: Someone is at the door
  data:
    url: /lovelace/cameras   # optional: opens when clicked
```

<br clear="right">

## 💡 Quick controls

<img align="right" src="docs/screenshots/en/quick.png" width="340" alt="Quick controls">

Control your lights without opening the main window, with tiles like in Home Assistant:

1. Click the pencil in the quick controls, or open the settings (`Ctrl+,`) and click
   **Design…** under **Quick controls**.
2. On the left are your lights, switches, scenes, covers, thermostats, media players and
   sensors, with a filter per type; tick what you want. On the right you
   create sections (for example *Living room*, *Kitchen*) and drag tiles into place.
   Double-click a name or icon to change it; icons are
   [Material Design Icons](https://pictogrammers.com/library/mdi/) like `mdi:sofa`, just as in
   Home Assistant. **Arrange by area** creates one section per area in one go
   (without sensors); **Untick all** removes all tiles but
   keeps your sections, **Clear all** starts over completely. At the bottom you choose 1 to 4 columns and
   compact, normal or large tiles.
3. Right-click the icon in the system tray: the panel with tiles appears right away, with
   **Open**, **Settings** and **Quit** at the bottom. Click a tile to toggle it, drag sideways
   to dim, or to adjust position, volume or temperature. Right-click a tile to rename it.

Quick controls use the same token as notifications; if you don't have one yet, paste it in
the design window.

On Windows and KDE Plasma the panel appears at the system tray and closes when you click
outside it (on KDE with Wayland through a KWin script, from Plasma 6). On macOS and other
desktops, such as GNOME, right-clicking gives a regular menu; **Quick controls…** in it opens
the panel (on Wayland as a small separate window).

## ⌨️ Keyboard shortcuts

| Key | Action |
|---|---|
| `F5` / `Ctrl+R` | Reload |
| `Alt+←` / `Alt+→` | Back / forward |
| `Alt+Home` | Home page |
| `F11` | Full screen |
| `Ctrl +` / `Ctrl -` / `Ctrl 0` | Zoom |
| `Ctrl+,` | Settings |
| `Ctrl+Q` | Quit (closing the window keeps the app running in the system tray) |

Settings are also available from the right-click menu and the system tray.

## ❓ Troubleshooting

<details>
<summary><b>"Can't connect to Home Assistant"</b></summary>

Check that the address is correct and that your server is running. The app retries every
10 seconds. Does the address work in your browser? Choose *Settings → Change server…* and
enter it again.
</details>

<details>
<summary><b>I'm not getting notifications</b></summary>

- Check the settings: it should say **● Connected**.
- The app must be running (the system tray is enough).
- Does it say *rejected the token*? Create a new token and paste it again.
- In Home Assistant, check under *Settings → Devices → Mobile App* that your PC is listed.
</details>

<details>
<summary><b>The page flickers or shows glitches</b></summary>

Turn off **Hardware acceleration** in the settings, choose **Quit** in the system tray and open
the app again. This does use more processor power.
</details>

<details>
<summary><b>I keep having to log in</b></summary>

Tick **Keep me logged in** on the login page.
</details>

<details>
<summary><b>How do I get updates?</b></summary>

- **Windows:** the app checks GitHub once a day and downloads a new version in advance (about
  125 MB). Click the notification to install it; the app then restarts by itself.
- **macOS, AppImage and .deb:** you get the same notification, but a click opens the download page.
  You install it yourself.
- **Fedora:** through Discover, Software or `dnf upgrade`, if you added the repo. You can also do that in
  the app: *Settings → Add update source*. The app itself doesn't check.

The app sends nothing about you or your Home Assistant; GitHub does see your IP address. You can
turn this off under *Settings → Check for updates daily*.
</details>

<details>
<summary><b>Using the app in another language</b></summary>

The app follows your system language: Dutch on a Dutch system, English otherwise.
To force a language, start it with `HA_DESKTOP_LANG=en ha-desktop` (or `nl`).
</details>

<details>
<summary><b>Where is my data stored?</b></summary>

| What | Where |
|-----|------|
| Settings | `~/.config/ha-desktop/config.json` |
| Token | Keyring, or otherwise `~/.config/ha-desktop/token` (readable only by you) |
| Login and cookies | `~/.local/share/ha-desktop/webengine` |
| Cache | `~/.cache/ha-desktop` |
</details>

## 🛠️ For developers

```sh
python3 -m ha_desktop --debug                                       # run from source
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v  # tests
./packaging/build-rpm.sh                                            # build RPM -> dist/
```

UI text in the code is English and wrapped in `_("...")`; the Dutch translation lives in
`ha_desktop/translations.py`. The tests check that every string has a translation.

The tests run against a simulated Home Assistant (`tests/fake_ha.py`): server check,
device registration, the push channel and reconnecting.

Releasing a new version: bump `__version__` in `ha_desktop/__init__.py`, build the RPM and
create a release. Existing installs update with `sudo dnf install` of the new RPM.

The notification protocol (`mobile_app` registration with `push_websocket_channel`)
follows the same approach as [go-hass-agent](https://github.com/joshuar/go-hass-agent). Want
sensors from your PC in Home Assistant too (CPU, battery, …)? You can run go-hass-agent
alongside; just enable notifications in only one of the two.

---

## 📄 License

The code is released under the [MIT license](LICENSE): you may freely use, modify and
share it, with attribution.

<sub>**This is not an official Home Assistant project** and is not affiliated with the
[Open Home Foundation](https://www.openhomefoundation.org/) or Nabu Casa. The Home Assistant
name and logo are trademarks of the Open Home Foundation, are not covered by the MIT
license, and are used here non-commercially only, to indicate what the app is for. The icons
come from [Material Design Icons](https://pictogrammers.com/) (Apache 2.0).</sub>
