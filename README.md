# DokiDub

A free Doki Doki Literature Club mod that voices the girls with Fish Audio text-to-speech.

## Install
1. Download `DokiDub_Installer.exe` (installer) or `DokiDub_Portable.zip` (portable: the exe and a `.portable` marker that keeps everything in its folder) from the latest release.
2. Run it. It finds your DDLC copy (Steam, itch.io or GOG) and sets up the mod and a launcher.
3. Add your own Fish Audio API key in the launcher's Settings. Voices use your key and your credits.

## Important
- The voices are AI-generated. DokiDub is not affiliated with Team Salvato, Fish Audio, or any voice actor.
- DokiDub does not include any DDLC game files or art. You need your own copy of the game.
- Your API key is stored only on your computer, in `%APPDATA%\DokiDub`.

## Updates
The launcher checks for new releases when it starts. Press the update button to download and run the new installer.

## Building a release
Bump `VERSION` in `DokiDub.py` and `SETUP_VERSION` in `Setup.py` to the same new number, then push to `main`. The workflow builds `DokiDub_Installer.exe` and publishes it as a release tagged `v<version>`. If that version already has a release, nothing is built.
