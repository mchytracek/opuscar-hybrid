#!/usr/bin/env python3
"""ElevenLabs-Zugang (Konto, Stimmen, Vertonung mit Zeitstempeln).

  python3 tools/elevenlabs.py quota                   # Tarif und freie Credits
  python3 tools/elevenlabs.py mine                    # Stimmen im eigenen Konto
  python3 tools/elevenlabs.py voices --gender female --use-case narrative_story [--previews <ordner>]
  python3 tools/elevenlabs.py add <public_owner_id> <voice_id> --name "Erzählerin"

Schlüssel: Umgebungsvariable ELEVENLABS_API_KEY oder ~/.config/vidgen/elevenlabs.env (dieselbe Datei wie im
Repo vidgen). Er steht nie im Repo und wird nie ausgegeben.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from _common import CONFIG_HOME, _read_env_file, die

API = os.environ.get("ELEVENLABS_API_URL", "https://api.elevenlabs.io").rstrip("/")
KEY_FILE = CONFIG_HOME / "elevenlabs.env"
DEFAULT_MODEL = "eleven_multilingual_v2"
DEFAULT_SETTINGS = {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True}
LANG_CODE_MODELS = {"eleven_flash_v2_5", "eleven_turbo_v2_5", "eleven_v3", "eleven_v4", "eleven_v4_turbo"}
# Nachbarsätze als Kontext nehmen nur diese Modelle sicher an
CONTEXT_MODELS = {"eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"}


def has_key() -> bool:
    return bool(os.environ.get("ELEVENLABS_API_KEY", "").strip() or _read_env_file(KEY_FILE).get("ELEVENLABS_API_KEY"))


def api_key() -> str:
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip() or _read_env_file(KEY_FILE).get("ELEVENLABS_API_KEY", "")
    if not key:
        die(f"Kein ElevenLabs-Schlüssel. In {KEY_FILE} eintragen (Zeile ELEVENLABS_API_KEY=…, danach chmod 600) "
            "oder als Umgebungsvariable setzen.")
    return key


def request(method: str, path: str, *, query: dict | None = None, body: dict | None = None, soft: bool = False,
            timeout: int = 180):
    url = f"{API}{path}"
    if query:
        url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v not in (None, "")})
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"xi-api-key": api_key(), "Content-Type": "application/json",
                                          "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if soft:
            return None
        detail = e.read().decode(errors="replace")[:500]
        hint = {401: "Schlüssel falsch oder ihm fehlt eine Berechtigung (nötig: Text to Speech, Voices lesen)",
                402: "Kontingent oder Abo reicht nicht", 429: "zu viele Anfragen, später erneut"}.get(e.code, "")
        die(f"ElevenLabs {path}: HTTP {e.code}{' – ' + hint if hint else ''}\n{detail}")
    except (urllib.error.URLError, TimeoutError) as e:
        if soft:
            return None
        die(f"ElevenLabs nicht erreichbar: {getattr(e, 'reason', e)}")


def synthesize(text: str, voice_id: str, *, model: str, settings: dict, seed: int, language: str,
               before: str | None = None, after: str | None = None) -> tuple[bytes, dict]:
    """Text → (MP3-Daten, Ausrichtung je Zeichen {characters, character_start_times_seconds, character_end_times_seconds})."""
    body: dict = {"text": text, "model_id": model, "voice_settings": {**DEFAULT_SETTINGS, **settings}, "seed": seed}
    if model in LANG_CODE_MODELS:
        body["language_code"] = language
    if model in CONTEXT_MODELS:
        if before:
            body["previous_text"] = before
        if after:
            body["next_text"] = after
    res = request("POST", f"/v1/text-to-speech/{urllib.parse.quote(voice_id)}/with-timestamps",
                  query={"output_format": "mp3_44100_128"}, body=body)
    if not res.get("audio_base64"):
        die("ElevenLabs lieferte kein Audio")
    return base64.b64decode(res["audio_base64"]), res.get("alignment") or {}


def subscription() -> dict:
    """Tarif und Kontingent; leer, wenn dem Schlüssel „User: Lesen“ fehlt."""
    return request("GET", "/v1/user/subscription", soft=True) or {}


def credits_left(sub: dict) -> int | None:
    try:
        return int(sub["character_limit"]) - int(sub["character_count"])
    except (KeyError, TypeError, ValueError):
        return None


def cmd_quota(_a) -> None:
    sub = subscription()
    if not sub:
        die("Kontingent nicht lesbar (Schlüssel falsch, offline, oder ihm fehlt die Berechtigung „User: Lesen“)")
    print(f"Tarif: {sub.get('tier')} · frei: {credits_left(sub)} von {sub.get('character_limit')} Credits")
    if sub.get("tier") == "free":
        print("⚠ Kostenloser Tarif: Aufnahmen sind nicht kommerziell nutzbar.")


def cmd_mine(_a) -> None:
    for v in request("GET", "/v2/voices", query={"page_size": 100}).get("voices", []):
        labels = ", ".join(f"{k}={x}" for k, x in (v.get("labels") or {}).items())
        print(f"{v['voice_id']}  {v['name'][:32]:32} {v.get('category', ''):12} {labels}")


def cmd_voices(a) -> None:
    voices = request("GET", "/v1/shared-voices", query={
        "language": a.language, "gender": a.gender, "use_cases": a.use_case, "search": a.search,
        "sort": "usage_character_count_1y", "page_size": a.limit}).get("voices", [])
    if not voices:
        print("Keine Treffer, Filter lockern.")
    for n, v in enumerate(voices, 1):
        print(f"{n:2}. {v['name'][:32]:32} {v.get('gender', ''):8} {v.get('age', ''):12} {v.get('use_case', '')}")
        print(f"    add {v['public_owner_id']} {v['voice_id']}")
        if a.previews and v.get("preview_url"):
            d = Path(a.previews)
            d.mkdir(parents=True, exist_ok=True)
            dst = d / f"{n:02d}_{re.sub(r'[^A-Za-z0-9-]+', '_', v['name'])[:30]}.mp3"
            try:
                with urllib.request.urlopen(v["preview_url"], timeout=60) as r:
                    dst.write_bytes(r.read())
            except OSError as exc:
                print(f"    Hörprobe nicht ladbar: {exc}")


def cmd_add(a) -> None:
    res = request("POST", f"/v1/voices/add/{a.public_owner_id}/{a.voice_id}", body={"new_name": a.name})
    print(f"✔ {a.name}: {res.get('voice_id', a.voice_id)}  (in film.json unter voice.cast eintragen)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("quota")
    sub.add_parser("mine")
    v = sub.add_parser("voices")
    v.add_argument("--language", default="de")
    v.add_argument("--gender", choices=["male", "female", "neutral"])
    v.add_argument("--use-case")
    v.add_argument("--search")
    v.add_argument("--limit", type=int, default=15)
    v.add_argument("--previews", metavar="ORDNER")
    d = sub.add_parser("add")
    d.add_argument("public_owner_id")
    d.add_argument("voice_id")
    d.add_argument("--name", required=True)
    a = ap.parse_args()
    {"quota": cmd_quota, "mine": cmd_mine, "voices": cmd_voices, "add": cmd_add}[a.cmd](a)


if __name__ == "__main__":
    main()
