# DokiDub

**Every line in Doki Doki Literature Club, voiced by AI.**

**Supports the base game and Blue Skies.** DokiDub adds voices for Monika, Natsuki, Sayori and Yuri. It comes with a launcher that handles setup, settings, mute and updates, and it hides to the tray while you play.

> DokiDub is a fan project. It does not include any DDLC game files or art, and it is not affiliated with Team Salvato, Fish Audio, or any voice actor.

## Features
- Voices for all four girls, with an emotion, volume and voice ID for each one.
- Works with the base game and Blue Skies.
- Finds your game on Steam, itch.io or GOG.
- Launcher with a mute toggle and master volume, and a tray icon.
- Pronunciation table for names and words the voice gets wrong.
- Automatic update check at startup.
- Bug report button, so you can send logs without your API key.

## Download
Grab the latest release: **[Releases](https://github.com/doomAWL2/DokiDub/releases/latest)**

| File | Use it when |
| --- | --- |
| `DokiDub_Installer.exe` | You want a normal install in Program Files-style folders with Start Menu and desktop shortcuts. |
| `DokiDub_Portable.zip` | You want everything in one folder you can move around. Unzip it and run the exe. |

Not sure which version you have, or whether to update? See the [changelog](CHANGELOG.md).

## Install
1. Run `DokiDub_Installer.exe`, or unzip the portable zip and run the exe inside it.
2. Let it find DDLC. If it can't, pick `DDLC.exe` yourself.
3. Open DokiDub, paste your Fish Audio API key in **Settings**, and press **launch**.

You need your own [Fish Audio](https://fish.audio) API key. DokiDub doesn't include one, and voice lines are ran on your account.

## Updates
DokiDub checks for a new release when it starts. When one is out, a **get 1.x.x** button appears on the settings page. Press it, and the new installer downloads and opens.

## Troubleshooting
- **A line isn't spoken:** open the launcher's console. It shows why each line was skipped or what Fish returned.
- **Something else is wrong:** press **bug report** in Settings and attach the zip it makes to your issue.
- **Your name or a name isn't pronounced right:** add it to the **PRONOUNCE** field, like `Doki=Dokey`.

## For maintainers
Bump `VERSION` in `DokiDub.py` and `SETUP_VERSION` in `Setup.py` to the same number, add a section for it at the top of `CHANGELOG.md`, and push to `main`. The release workflow builds `DokiDub_Installer.exe` and `DokiDub_Portable.zip`, and publishes them with that changelog section as the release notes. If that version already has a release, nothing is built.

## License
Not decided yet. All rights reserved until a license is added.
