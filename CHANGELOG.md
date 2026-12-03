# Changelog

Newest first. Each release lists the most useful changes. If you're on an older version, check here before updating.

## v1.2.0
**New look**
- The launcher and installer have a softer design: rounded panels, soft shadows, and a cream background. Every button, card and tab is in the same place as before.
- Friendlier wording throughout, like "Four quick steps, then launch" and "Test line (blank = default)".
- The launcher's station page shows an update box, with a progress bar while the new version downloads.

**Fixes**
- Names in lines like `[y_name]` are spoken again (from 1.1.1).

## v1.1.4
**New**
- Updates download with a progress bar on the station page.
- Updates install by themselves: the launcher closes, the new version installs, DokiDub reopens, and the downloaded installer is deleted.

## v1.1.3
**New**
- "New launcher available" box on the station page, with a button to install the update.
- Voices page has its own save button.

## v1.1.2
**Fixes**
- The launcher now hides to the tray when the game starts and comes back when you quit it. Before, it sometimes popped back up right away.

## v1.1.1
**New**
- Installer (`DokiDub_Installer.exe`) and portable zip (`DokiDub_Portable.zip`) downloads.
- New default voices, volumes and emotions for all four girls.

**Fixes**
- Names are spoken again. DDLC writes `[y_name]` and `[player]`, and these lines were being skipped, so Yuri's name and your name never played.
- Lines with no words (`...`, `?!`) no longer send a request to Fish.
- A `!` or `?` no longer overrides the emotion you picked for each girl.

## v1.1.0
**New**
- Mute voices, with a tray toggle and a master volume slider.
- Text cleanup for stutters and `~`, and a pronunciation table.
- Cache size readout with a clear button.
- Bug report button. It zips your logs with your API key removed.
- Logs hide your API key.
- Steam, itch.io and GOG game detection. DDLC+ is rejected.
- Automatic update check at startup, with a button to install the new version.
- Release workflow that builds the installer on GitHub.
