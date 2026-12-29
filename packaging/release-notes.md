## ✨ New / Nieuw

**Notifications keep arriving:** after the first notification, Home Assistant closed the connection
within 10 seconds and later ones were lost. That is fixed.
**Updates:** the app checks GitHub once a day. On Windows it downloads the new version and installs
it after one click; on macOS, AppImage and .deb the notification opens the download page. On Fedora
you can add the COPR update source from Settings.
**Display:** the background now follows your Home Assistant theme instead of white. If the page still
flickers, turn off the new Hardware acceleration setting.

**Meldingen blijven binnenkomen:** na de eerste melding verbrak Home Assistant de verbinding binnen
10 seconden, waardoor latere meldingen wegvielen. Dat is opgelost.
**Updates:** de app kijkt één keer per dag op GitHub. Op Windows haalt hij de nieuwe versie op en
installeert die na één klik; op macOS, AppImage en .deb opent de melding de downloadpagina. Op Fedora
voeg je de COPR-updatebron toe vanuit Instellingen.
**Beeld:** de achtergrond volgt nu je Home Assistant-thema in plaats van wit. Flitst de pagina nog?
Zet dan de nieuwe instelling Hardwareversnelling uit.

**Using 0.5.4 or older? Install this version yourself once.**
**Heb je 0.5.4 of ouder? Installeer deze versie dan één keer zelf.**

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
