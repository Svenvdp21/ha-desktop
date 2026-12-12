## ✨ New / Nieuw

**Lighter:** when the app is hidden in the system tray, the Home Assistant page is paused
right away and unloaded from memory after 5 minutes: about 60% less RAM (≈ 530 MB in our
test). It reloads by itself when you open the window. Notifications no longer leave
processes running in the background.

**Lichter:** staat de app verborgen in het systeemvak, dan wordt de Home Assistant-pagina
meteen gepauzeerd en na 5 minuten uit het geheugen gehaald: zo'n 60% minder RAM (≈ 530 MB
in onze test). Bij openen laadt hij vanzelf weer. Meldingen laten geen processen meer op de
achtergrond draaien.

## 📦 Downloads

| System | File |
|---|---|
| **Windows** 10/11 (64-bit) | `HomeAssistantDesktop-…-windows-x64-setup.exe` |
| **macOS** Apple Silicon (M1–M4) | `HomeAssistantDesktop-…-macos-arm64.dmg` |
| **macOS** Intel | `HomeAssistantDesktop-…-macos-x86_64.dmg` |
| **Ubuntu / Debian / Mint** | `ha-desktop_…_amd64.deb` |
| **Fedora** 44 | `ha-desktop-…fc44.noarch.rpm` |
| **Any Linux** | `HomeAssistantDesktop-…-x86_64.AppImage` |

The Windows and macOS builds are not signed. The first time you open them you get a
warning; see the README for how to continue.
De Windows- en macOS-versies zijn niet ondertekend; zie de README voor de eerste keer openen.

🤖 Vibecoded: written entirely by AI (Claude). Unofficial, not affiliated with Home Assistant.

🔐 Verify / Controleren: `sha256sum -c SHA256SUMS --ignore-missing` or
`gh attestation verify <file> --repo Svenvdp21/ha-desktop`
