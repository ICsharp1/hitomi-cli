"""Download media with per-user defaults, independent of Hitomi's GUI state."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


CONFIG = Path(os.environ.get("APPDATA", Path.home() / ".config")) / "hitomi-cli" / "settings.json"
DEFAULTS = {
    "folder": str(Path.home() / "Downloads" / "Hitomi"),
    "format": "mp4",
    "quality": "1080p",
    "playlist": "off",
    "engine": "auto",
    "hitomi-path": "",
}
CHOICES = {
    "format": ("mp4", "mkv", "original", "mp3", "m4a", "flac", "wav"),
    "playlist": ("on", "off"),
    "engine": ("auto", "video", "gallery", "hitomi"),
}
AUDIO = {"mp3", "m4a", "flac", "wav"}
VIDEO_CONTAINERS = ("mp4", "webm", "mkv", "m4v", "mov", "avi", "flv", "ts", "m2ts", "ogv", "3gp")
MEDIA = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".mp3", ".opus", ".wav",
         ".ogg", ".ogv", ".m4a", ".aac", ".flac", ".m3u8", ".mpd", ".avi"}


def normalize(key, value, *, check_path=True):
    if key not in DEFAULTS:
        raise ValueError(f"Unknown setting {key!r}. Choose from {', '.join(DEFAULTS)}.")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Enter a value for {key}.")
    if key in ("folder", "hitomi-path"):
        path = Path(os.path.expandvars(value)).expanduser().resolve()
        if check_path and key == "folder" and path.exists() and not path.is_dir():
            raise ValueError(f"Not a directory: {path}")
        if check_path and key == "hitomi-path" and (not path.is_file() or path.suffix.lower() != ".exe"):
            raise ValueError("Provide the full path to hitomi_downloader_GUI.exe.")
        return str(path)
    value = value.strip().lower()
    if key == "quality" and value != "best":
        if not re.fullmatch(r"[1-9][0-9]{1,4}p?", value):
            raise ValueError("Use best or a maximum video height such as 1080p.")
        return value.removesuffix("p") + "p"
    if key in CHOICES and value not in CHOICES[key]:
        raise ValueError(f"Choose {key} from {', '.join(CHOICES[key])}.")
    return value


def mode_name(value):
    if not re.fullmatch(r"[\w][\w.-]{0,63}", value):
        raise ValueError("Mode names need 1-64 letters, digits, underscores, dots or hyphens.")
    return value.casefold()


def read_settings():
    if not CONFIG.exists():
        return {}, {}

    def read_group(group):
        if not isinstance(group, dict):
            raise ValueError("Expected a group of settings")
        return {k: normalize(k, v, check_path=False) for k, v in group.items()}

    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("modes", {}), dict):
            raise ValueError("Expected a settings object")
        modes = {mode_name(k): read_group(v) for k, v in data.get("modes", {}).items()}
        return read_group(data.get("defaults", {})), modes
    except ValueError as exc:
        raise ValueError(f"Check {CONFIG}. {exc}") from exc


def save_settings(defaults, modes):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=CONFIG.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump({"defaults": defaults, "modes": modes}, file, indent=2, ensure_ascii=False)
            file.write("\n")
        os.replace(tmp, CONFIG)
    finally:
        Path(tmp).unlink(missing_ok=True)


def parse_url(url):
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise ValueError("Quote the URL and encode spaces as %20.")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("Provide a full http:// or https:// link.")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Use a URL without embedded credentials.")
    _ = parts.port  # Validate malformed port numbers before starting a downloader.
    return parts


def select_engine(parts, url, settings):
    if settings["engine"] != "auto":
        return settings["engine"]
    if Path(parts.path).suffix.lower() in MEDIA:
        return "video"
    from gallery_dl import extractor
    match = extractor.find(url)
    if match is None:
        return "video"
    if match.category == "directlink":
        return "gallery"
    if (match.category == "instagram" and match.subcategory == "reel"
            or match.category == "tiktok" and "/video/" in parts.path):
        return "video"
    return "gallery"


def video_args(settings, url):
    fmt = settings["format"]
    if fmt not in AUDIO and Path(urlsplit(url).path).suffix.lower() in {
        ".mp3", ".m4a", ".flac", ".wav", ".aac", ".opus", ".ogg"
    }:
        fmt = "original"
    # FFmpeg removes its input after conversion. Keep different outputs from
    # ever sharing the same intermediate file, even for the same URL.
    label = fmt if fmt in AUDIO else "%(height&{}p |)s" + fmt
    template = f"%(title).140B [%(id).50B] [{label}].%(ext)s"
    args = [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-overwrites",
            "--windows-filenames", "--paths", settings["folder"],
            "-o", template, "--print", "after_move:filepath",
            "--progress"]
    if shutil.which("node"):
        args.extend(["--js-runtimes", "node"])
    if settings["playlist"] == "on":
        args.append("--yes-playlist")
    else:
        args.extend(["--no-playlist", "--playlist-items", "1"])

    if fmt in AUDIO:
        args.extend(["-f", "ba/b", "-x", "--audio-format", fmt, "--audio-quality", "0"])
    else:
        if settings["quality"] != "best":
            height = int(settings["quality"][:-1])
            limit = f"[height<=?{height}]"
            args.extend(["-f", f"bv*{limit}+ba/b{limit}"])
        if fmt in {"mp4", "mkv"}:
            mapping = "/".join(f"{src}>{fmt}" for src in VIDEO_CONTAINERS if src != fmt)
            args.extend(["--merge-output-format", fmt, "--remux-video", mapping])
        if fmt == "mp4":
            args.extend(["-S", "res,fps,vcodec:h264,acodec:aac"])
    return args + ["--", url]


def gallery_args(settings, url):
    args = [sys.executable, "-m", "gallery_dl", "--config-ignore", "--windows-filenames"]
    from gallery_dl import extractor
    match = extractor.find(url)
    if match and match.category == "directlink":
        args.extend(["-D", settings["folder"], "-f", "{filename}.{extension}"])
    else:
        args.extend(["-d", settings["folder"]])
    return args + ["--", url]


def download(settings, url):
    engine = select_engine(parse_url(url), url, settings)
    if engine == "hitomi":
        path = settings["hitomi-path"] or shutil.which("hitomi_downloader_GUI.exe")
        if not path:
            raise ValueError('Set the desktop app with hitomi --set hitomi-path "C:\\...\\hitomi_downloader_GUI.exe"')
        subprocess.Popen([path, url, "--no-admin", "--tray"], cwd=Path(path).parent)
        print("Sent URL to Hitomi Downloader. Check its queue for progress. GUI settings apply.")
        return 0
    if engine == "video":
        if settings["format"] != "original" and not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            raise ValueError("Install FFmpeg and ffprobe on PATH for media conversion.")
        args = video_args(settings, url)
    else:
        args = gallery_args(settings, url)
    Path(settings["folder"]).mkdir(parents=True, exist_ok=True)
    print(f"{engine.title()} -> {settings['folder']}", flush=True)
    return subprocess.run(args).returncode


def parser():
    cli = argparse.ArgumentParser(
        prog="hitomi", description="Download a link using saved defaults.",
        epilog='Create a mode with hitomi --add-mode music --format mp3. '
               'Use it with hitomi --download "URL" --mode music.',
        allow_abbrev=False,
    )
    action = cli.add_mutually_exclusive_group()
    action.add_argument("-d", "--download", metavar="URL", help="download a video, audio, image or gallery")
    action.add_argument("--settings", "--show", action="store_true", help="show saved defaults")
    action.add_argument("--set", nargs=2, metavar=("SETTING", "VALUE"), action="append",
                        help="save defaults (repeat for more settings)")
    action.add_argument("--reset", action="store_true", help="restore defaults and keep named modes")
    action.add_argument("--add-mode", metavar="NAME", help="create a named mode using the options below")
    action.add_argument("--remove-mode", metavar="NAME", help="delete a named mode")
    action.add_argument("--modes", action="store_true", help="list modes and their saved overrides")
    cli.add_argument("--mode", metavar="NAME", help="use a mode with --download, --settings or --set")
    override = cli.add_argument_group("mode settings and one-time download overrides")
    for key in DEFAULTS:
        override.add_argument("--" + key, choices=CHOICES.get(key),
                              help={"quality": "best or maximum height, e.g. 1080p",
                                    "folder": "download directory",
                                    "hitomi-path": "desktop EXE for the optional hitomi engine"}.get(key))
    return cli


def show_modes(modes):
    if not modes:
        print("No modes yet. Try hitomi --add-mode music --format mp3")
    for name, values in sorted(modes.items()):
        print(name, "  ", ", ".join(f"{k}={v}" for k, v in values.items()))


def run(cli, opts):
    changes = {k: v for k in DEFAULTS if (v := getattr(opts, k.replace("-", "_"))) is not None}
    if changes and opts.download is None and opts.add_mode is None:
        cli.error("Use --set SETTING VALUE, --add-mode NAME or --download URL.")
    if opts.mode is not None and not (opts.download is not None or opts.set or opts.settings):
        cli.error("Use --mode with --download, --settings or --set.")

    defaults, modes = read_settings()
    name = mode_name(opts.mode) if opts.mode is not None else None
    if name and name not in modes:
        raise ValueError(f"Unknown mode '{name}'. Run hitomi --modes to see saved modes.")
    overrides = {k: normalize(k, v) for k, v in changes.items()}
    if opts.download is not None:
        return download(DEFAULTS | defaults | modes.get(name, {}) | overrides, opts.download)
    if opts.modes:
        show_modes(modes)
        return 0
    if opts.remove_mode is not None:
        name = mode_name(opts.remove_mode)
        if name not in modes:
            raise ValueError(f"Unknown mode '{name}'.")
        del modes[name]
        save_settings(defaults, modes)
        print(f"Removed mode '{name}'.")
        return 0
    if opts.add_mode is not None:
        name = mode_name(opts.add_mode)
        if name in modes:
            raise ValueError(f"Mode '{name}' exists. Edit it with --mode {name} --set SETTING VALUE.")
        if not overrides:
            cli.error("Specify at least one setting, e.g. --add-mode music --format mp3")
        modes[name] = overrides
    elif opts.set:
        target = modes[name] if name else defaults
        for key, value in opts.set:
            target[key] = normalize(key, value)
    elif opts.reset:
        defaults = {k: v for k, v in defaults.items() if k == "hitomi-path"}
    elif not opts.settings:
        cli.print_help()
        return 0
    if not opts.settings:
        save_settings(defaults, modes)
    group = modes.get(name, {})
    if name:
        print(f"Mode '{name}' (* saved in this mode)")
    for key, value in (DEFAULTS | defaults | group).items():
        label = key + ("*" if key in group else "")
        print(f"{label:13} {value or '(unset)'}")
    print(f"Settings      {CONFIG}")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    cli = parser()
    opts = cli.parse_args(argv)
    try:
        return run(cli, opts)
    except (ValueError, OSError) as exc:
        print(f"hitomi: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
