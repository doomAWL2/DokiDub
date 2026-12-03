# DokiDub

A free Doki Doki Literature Club mod that voices the girls with Fish Audio text-to-speech.

## Install
1. Download `DokiDub_Setup.exe` from the latest release.
2. Run it. It finds your DDLC copy (Steam, itch.io or GOG) and sets up the mod and a launcher.
3. Add your own Fish Audio API key in the launcher's Settings. Voices use your key and your credits.

## Important
- The voices are AI-generated. DokiDub is not affiliated with Team Salvato, Fish Audio, or any voice actor.
- DokiDub does not include any DDLC game files or art. You need your own copy of the game.
- Your API key is stored only on your computer, in `%APPDATA%\DokiDub`.

## Updates
The launcher checks for new releases when it starts. Press the update button to download and run the new installer.

## Building a release
Push a tag such as `v1.1.1`. The workflow checks that `DokiDub.py` and `Setup.py` have the same version, builds `DokiDub_Setup.exe`, and publishes it as a release. Bump both version numbers first.
