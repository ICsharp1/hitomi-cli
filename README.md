# Hitomi CLI for Windows

An independent downloader with saved defaults and named modes for videos, music, and galleries. The Hitomi Downloader desktop app is optional.

## Install

Start with Git and Python 3.11 or newer on PATH. Run these commands in PowerShell. The installer uses WinGet to install missing copies of FFmpeg (including ffprobe) and Node.js LTS. Windows may ask you to approve an installation.

```powershell
git clone https://github.com/ICsharp1/hitomi-cli.git
cd hitomi-cli
.\install.ps1
hitomi --settings
```

The installer creates a private Python environment in the checkout. If the installer reports a PATH warning, the command works in the current terminal. Add `%USERPROFILE%\.local\bin` to your user PATH for future terminals.

If WinGet is unavailable, install Windows App Installer or put `ffmpeg`, `ffprobe`, and `node` on PATH yourself. Run `.\install.ps1 -SkipTools` to skip all three checks. The installer leaves existing Node.js versions in place. For sites that require JavaScript, use Node.js 22 or newer.

## Download

Run `hitomi` from PowerShell or Command Prompt. Replace URL with a full HTTP or HTTPS link and keep the quotes, especially when it includes `&`.

```powershell
hitomi --download "URL"
hitomi -d "URL"
```

By default the CLI chooses the best available video up to 1080p, prefers MP4, and saves to `%USERPROFILE%\Downloads\Hitomi`.

**Playlist downloads are on by default.** A playlist link or a video link that includes a playlist downloads all available items into the configured folder. Use `hitomi -d "URL" --playlist off` for just the linked video or the first item of a playlist-only link.

## Save defaults

```powershell
hitomi --settings
hitomi --set folder "D:\Downloads\Videos"
hitomi --set quality 1080p --set format mp4
hitomi --set playlist off
hitomi --reset
```

Reset restores built-in download defaults and keeps your modes and desktop app path. Settings are saved under `%APPDATA%\hitomi-cli\settings.json`. Relative folders become absolute when saved.

## Create and use modes

```powershell
hitomi --add-mode music --format mp3
hitomi --add-mode travel --quality 720p --folder "D:\Travel"
hitomi --download "URL" --mode music
hitomi --modes
hitomi --settings --mode travel
hitomi --mode travel --set quality 480p
hitomi --remove-mode travel
```

Modes store just the settings you give them. For example, changing the default folder affects `music` and leaves `travel` pointing at its own folder. Options supplied with a download override both the mode and defaults for that command only.

```powershell
hitomi -d "URL" --mode music --format flac
hitomi -d "URL" --quality best --playlist off
```

| Setting | Accepted values |
| --- | --- |
| `quality` | `best` or a video height such as `480`, `720p`, `1080p`, `2160p` |
| `format` | `mp4`, `mkv`, `original`, or audio only with `mp3`, `m4a`, `flac`, `wav` |
| `folder` | A directory, created when needed |
| `playlist` | `on` or `off` for video links |
| `engine` | `auto`, `video`, `gallery`, `hitomi` |
| `hitomi-path` | Full path to the Hitomi Downloader desktop executable |

## Site support

Auto uses yt-dlp for video and audio, and gallery-dl for supported images and galleries. Use `--engine video` or `--engine gallery` if a site supports both. A gallery or profile link may include many files. Galleries keep the original media formats and can create subfolders. Video quality, format and playlist flags apply to the video engine.

Video height selects among advertised streams. A direct file without resolution metadata is downloaded as supplied. The CLI does not upscale or downscale. MP4 conversion uses FFmpeg to change the container without re-encoding the video. Some codecs may be incompatible. Try `--format original` in that case. Site support, region restrictions and login requirements can limit availability.

To send a link to the desktop app instead, run `hitomi -d "URL" --engine hitomi`. This optional handoff uses the [desktop command-line switches](https://github-wiki-see.page/m/juansilvadesign/Hitomi-Downloader/wiki/Command%E2%80%90Line%E2%80%90Switches). The desktop app controls all download settings for that link. Check its queue to verify the result. If the executable moves, update `hitomi --set hitomi-path "C:\path\to\hitomi_downloader_GUI.exe"`.

## Maintenance

Keep this project folder in place. The launcher in `%USERPROFILE%\.local\bin` points into its private Python environment. Run the following from the project folder to install or refresh the downloaders and run the offline tests.

```powershell
.\install.ps1
.\.venv\Scripts\python.exe -m unittest -v
```

Requires Python 3.11 or newer, FFmpeg and ffprobe on PATH. Node.js is used when available for video sites that require JavaScript. Run `hitomi --help` for all options.
