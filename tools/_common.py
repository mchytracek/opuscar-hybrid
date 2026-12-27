"""Gemeinsame Helfer (nur Standardbibliothek). ComfyUI-Anbindung aus dem Repo vidgen übernommen."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIBRARY = REPO / "library"          # Lemo-Opuscar, von scripts/setup.sh geholt
WORKFLOWS = REPO / "comfy" / "workflows"
DEFAULT_COMFY_URL = "http://127.0.0.1:8188"
# Gemeinsam mit vidgen: Server-Adresse (env) und ElevenLabs-Schlüssel (elevenlabs.env)
CONFIG_HOME = Path(os.environ.get("VIDGEN_CONFIG", "~/.config/vidgen")).expanduser()


def comfy_url() -> str:
    """ComfyUI-Adresse: $COMFYUI_URL > .hybrid.env (dieses Repo) > ~/.config/vidgen/env > 127.0.0.1:8188."""
    for val in (os.environ.get("COMFYUI_URL"),
                _read_env_file(REPO / ".hybrid.env").get("COMFYUI_URL"),
                _read_env_file(CONFIG_HOME / "env").get("COMFYUI_URL")):
        if val and val.strip():
            url = val.strip().rstrip("/")
            return url if "://" in url else f"http://{url}"
    return DEFAULT_COMFY_URL


def _read_env_file(path: Path) -> dict[str, str]:
    """Einfache KEY=VALUE-Datei (Kommentare mit #, optionale Anführungszeichen)."""
    out: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip("'\"")
    return out


def comfy_is_remote(url: str | None = None) -> bool:
    from urllib.parse import urlparse
    host = urlparse(url or comfy_url()).hostname or ""
    return not (host in ("localhost", "::1") or host.startswith("127."))


def comfy_env() -> dict[str, str]:
    """Umgebung für comfy-cli: COMFY_LOCAL_URL lenkt run/upload/download auf den konfigurierten Server."""
    url = comfy_url()
    return {**os.environ, "COMFY_LOCAL_URL": url, "COMFYUI_URL": url}


def die(msg: str, code: int = 1) -> None:
    print(f"✖ {msg}", file=sys.stderr)
    sys.exit(code)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, capture_output=True, **kw)


_OBJECT_INFO: Path | None = None


def comfy_object_info() -> Path:
    """object_info des konfigurierten Servers als Datei (einmal pro Prozess geladen).

    comfy-cli ≥ 1.13 lädt object_info (für `workflow set-slot`/`slots`) im lokalen Modus nur
    von Loopback-Adressen (SSRF-Schutz) und verweist für andere Quellen auf `--input <datei>`.
    Für einen entfernten ComfyUI im LAN/VPN holen wir die Datei deshalb selbst – von genau der
    Adresse, die der User in .hybrid.env bzw. COMFYUI_URL konfiguriert hat.
    """
    global _OBJECT_INFO
    if _OBJECT_INFO and _OBJECT_INFO.is_file():
        return _OBJECT_INFO
    import tempfile
    import urllib.request
    from urllib.parse import urlparse
    url = comfy_url()
    host = re.sub(r"[^A-Za-z0-9.-]", "_", urlparse(url).netloc)
    dst = Path(tempfile.gettempdir()) / f"hybrid-object_info-{host}-{os.getpid()}.json"
    try:
        with urllib.request.urlopen(f"{url}/object_info", timeout=60) as r, open(dst, "wb") as f:
            shutil.copyfileobj(r, f)
    except OSError as exc:
        die(f"object_info von {url} nicht ladbar – läuft ComfyUI dort?\n{exc}")
    _OBJECT_INFO = dst
    return dst


def comfy(*args: str, timeout: int | None = None) -> dict:
    """Ruft `comfy --json …` auf und gibt das letzte envelope/1-Objekt zurück.

    Bei einem entfernten Server bekommen `workflow set-slot|slots` und `validate` das
    object_info als `--input` (siehe comfy_object_info)."""
    if not shutil.which("comfy"):
        die("comfy-cli nicht gefunden (pip install comfy-cli)")
    if comfy_is_remote() and "--input" not in args:
        if args[:1] == ("workflow",) and args[1:2] in (("set-slot",), ("slots",)):
            args = (*args[:2], "--input", str(comfy_object_info()), *args[2:])
        elif args[:1] == ("validate",):
            args = (args[0], "--input", str(comfy_object_info()), *args[1:])
    cp = run(["comfy", "--json", *args], timeout=timeout, env=comfy_env())
    env = None
    for line in cp.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") == "envelope":
                env = obj
    if env is None:
        die(f"comfy {' '.join(args[:2])}: keine JSON-Antwort\n{cp.stderr[-2000:]}")
    return env


def comfy_output(out: str, pdir: Path) -> Path:
    """Ausgabe eines comfy-run als lokale Datei. Lokal liefert comfy-cli einen Pfad im
    ComfyUI-Ordner, bei einem entfernten Server eine /view-URL – die wird nach .work/ geladen."""
    if not out.startswith(("http://", "https://")):
        return Path(out)
    import urllib.request
    from urllib.parse import parse_qs, urlparse
    name = Path(parse_qs(urlparse(out).query).get("filename", ["output.bin"])[0]).name
    dst = pdir / ".work" / "comfy_out" / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(out, timeout=300) as r, open(dst, "wb") as f:
            shutil.copyfileobj(r, f)
    except OSError as exc:
        die(f"Download der ComfyUI-Ausgabe fehlgeschlagen: {out}\n{exc}")
    return dst


def comfy_api(path: str, timeout: int = 30):
    """GET auf den konfigurierten ComfyUI-Server, Antwort als JSON."""
    import urllib.request
    with urllib.request.urlopen(f"{comfy_url()}{path}", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _history_outputs(entry: dict) -> list[dict]:
    files = []
    for node_out in (entry.get("outputs") or {}).values():
        for key in ("images", "gifs", "videos", "audio", "files"):
            for f in node_out.get(key) or []:
                if isinstance(f, dict) and f.get("filename"):
                    files.append(f)
    return files


def _matches_prefix(f: dict, prefix: str) -> bool:
    """filename_prefix 'hybrid/x/s03' ↔ Ausgabe subfolder 'hybrid/x', filename 's03_00001_.png'."""
    full = "/".join(p for p in (f.get("subfolder") or "", f["filename"]) if p)
    # ComfyUI hängt _00001_ an – so passt 's02' nicht auf 's02_swap…' und 'x_1' nicht auf 'x_10…'
    return full.startswith(prefix) and re.match(r"_\d{4,}_?\.", full[len(prefix):]) is not None


def comfy_history_ids() -> set[str]:
    """IDs der Jobs, die ComfyUI gerade in seiner History hat (leer, wenn nicht erreichbar)."""
    try:
        return set(comfy_api("/history?max_items=500"))
    except (OSError, ValueError):
        return set()


def comfy_wait_for_output(prefix: str, exclude: set[str], max_wait: int, poll: int = 15) -> str | None:
    """Wartet auf einen *neuen* fertigen Job mit diesem filename_prefix und gibt seine /view-URL zurück.

    Für den Fall, dass comfy-cli nach `--timeout` aufgibt, der Job in ComfyUI aber weiterläuft
    (große Bilder/Clips auf dem Mac). Gibt None zurück, wenn der Job weder fertig noch in der
    Warteschlange ist (Fehler/abgebrochen) oder `max_wait` überschritten wird."""
    import time
    from urllib.parse import urlencode
    deadline = time.time() + max_wait
    while True:
        try:
            hist = comfy_api("/history?max_items=500")
            for pid in reversed(list(hist)):
                if pid in exclude:
                    continue
                entry = hist[pid]
                for f in _history_outputs(entry):
                    if _matches_prefix(f, prefix):
                        q = urlencode({"filename": f["filename"], "subfolder": f.get("subfolder", ""),
                                       "type": f.get("type", "output")})
                        return f"{comfy_url()}/view?{q}"
            queue = comfy_api("/queue")
            waiting = any(prefix in json.dumps(item[2] if len(item) > 2 else item)
                          for item in (queue.get("queue_running") or []) + (queue.get("queue_pending") or []))
        except (OSError, ValueError) as exc:
            print(f"  ComfyUI nicht erreichbar ({exc}) – versuche es weiter", file=sys.stderr)
            waiting = True
        if not waiting or time.time() > deadline:
            return None
        time.sleep(poll)


def media_duration(path: Path) -> float:
    """Dauer in Sekunden – ffprobe, sonst macOS afinfo."""
    if shutil.which("ffprobe"):
        cp = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                  "-of", "default=nw=1:nk=1", str(path)])
        if cp.returncode == 0 and cp.stdout.strip():
            return float(cp.stdout.strip())
    if shutil.which("afinfo"):
        cp = run(["afinfo", str(path)])
        m = re.search(r"estimated duration:\s*([\d.]+)", cp.stdout)
        if m:
            return float(m.group(1))
    die(f"Dauer von {path} nicht messbar (ffprobe fehlt?)")
    return 0.0


def load_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"{path}: kein gültiges JSON ({exc})")


def save_json(path: Path, data) -> None:
    """Erst daneben schreiben, dann umbenennen: ein Abbruch hinterlässt nie eine halbe Datei."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def film_dir(arg: str) -> Path:
    p = Path(arg).expanduser()
    for cand in (p, REPO / "films" / arg):
        if (cand / "film.json").is_file():
            return cand.resolve()
    die(f"Kein Film unter {arg} (film.json fehlt). Neu anlegen: python3 tools/new_film.py \"<Titel>\"")


def ffmpeg(args: list[str], what: str) -> None:
    if not shutil.which("ffmpeg"):
        die("ffmpeg fehlt (brew install ffmpeg)")
    cp = run(["ffmpeg", "-y", "-loglevel", "error", *args])
    if cp.returncode != 0:
        die(f"ffmpeg ({what}): {cp.stderr.strip()[-800:]}")


if __name__ == "__main__":
    # `python3 tools/_common.py comfy-url`  bzw.  `… comfy <comfy-cli-Argumente>`
    if sys.argv[1:] == ["comfy-url"]:
        print(comfy_url())
    elif sys.argv[1:2] == ["comfy"] and len(sys.argv) > 2:
        result = comfy(*sys.argv[2:])
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result.get("ok") else 1)
    else:
        die("Aufruf: python3 tools/_common.py comfy-url | comfy <comfy-cli-Argumente>")
