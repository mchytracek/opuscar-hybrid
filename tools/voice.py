#!/usr/bin/env python3
"""Vertont alle Sprechtexte mit ElevenLabs. Ersetzt Opuscars tts.py (Kokoro) und tts_zh.py (edge-tts).

  python3 tools/voice.py <film>                  # lines.json → voices/*.wav, dur.json, words.json
  python3 tools/voice.py <film> --cost           # nur zeigen, was es kosten würde
  python3 tools/voice.py <film> --draft          # stumme Platzhalter mit geschätzter Dauer, kostenlos
  python3 tools/voice.py <film> --only s2 --force    # einen Satz neu sprechen
  python3 tools/voice.py lines.json voices/      # Aufruf wie core/tts/tts.py

lines.json: [{"id": "s1", "text": "…", "voice": "erzaehler", "seed": 7, "say": "…", "settings": {…}, "speed": 1.0}]
  voice  Name aus voice.cast in film.json oder eine ElevenLabs-voice_id; ohne Angabe voice.default
  say    abweichender Sprechtext (Zahlen, Abkürzungen); auf dem Bildschirm und im Untertitel steht text

Kosten: Unveränderte Sätze werden nie erneut gesprochen. Ein Lauf stoppt vor der Vertonung, wenn er mehr als
voice.maxChars Zeichen (Vorgabe 3000, --max-chars) senden würde. Scheitert die Hörprüfung mit whisper-cli,
folgen bis zu voice.retries (Vorgabe 1) neue Versuche innerhalb derselben Grenze.
"""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import re
import shutil
import sys
import tempfile
import wave
from pathlib import Path

import elevenlabs as el
import speech_check as sc
from _common import REPO, die, ffmpeg, film_dir, load_json, save_json

WPS = (1.3, 4.2)              # plausibles Sprechtempo, Wörter/s
DRAFT_WPS = 2.3
KOKORO = re.compile(r"^[a-z][fm]_[a-z]+$|Neural$")   # Stimmnamen aus Opuscars Anleitungen


def voice_config(film: dict | None) -> dict:
    base = load_json(REPO / "voice.json", {})
    own = (film or {}).get("voice") or {}
    return {**base, **own, "cast": {**(base.get("cast") or {}), **(own.get("cast") or {})},
            "settings": {**(base.get("settings") or {}), **(own.get("settings") or {})},
            "lexicon": {**(base.get("lexicon") or {}), **(own.get("lexicon") or {})}}


def resolve_voice(name: str | None, cfg: dict) -> tuple[str, dict]:
    """Name → (voice_id, Einstellungen der Rolle)."""
    cast = cfg["cast"]
    if name and name not in cast:
        if re.fullmatch(r"[A-Za-z0-9]{20}", name):
            return name, {}
        if not KOKORO.search(name):
            die(f"Stimme '{name}' steht nicht in voice.cast (vorhanden: {', '.join(cast) or '–'})")
        name = None                          # Kokoro-/Edge-Name aus einer Opuscar-Vorlage → Standardstimme
    name = name or cfg.get("default")
    if name not in cast:
        die("Keine Standardstimme: voice.default und voice.cast in film.json oder voice.json setzen")
    role = cast[name]
    return (role, {}) if isinstance(role, str) else (role["id"], role.get("settings") or {})


def plan(lines: list[dict], cfg: dict) -> list[dict]:
    seen, out = set(), []
    for i, L in enumerate(lines):
        lid = str(L.get("id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", lid) or lid in seen:
            die(f"lines.json: id '{lid}' fehlt, ist doppelt oder enthält Sonderzeichen")
        if not (L.get("text") or "").strip():
            die(f"lines.json: {lid} hat keinen Text")
        seen.add(lid)
        vid, role = resolve_voice(L.get("voice"), cfg)
        settings = {**cfg["settings"], **role, **(L.get("settings") or {})}
        if "speed" in L:
            settings["speed"] = min(1.2, max(0.7, float(L["speed"])))
        job = {"id": lid, "text": L["text"].strip(), "voice": vid, "settings": settings,
               "say": sc.apply_lexicon((L.get("say") or L["text"]).strip(), cfg["lexicon"]),
               "model": L.get("model") or cfg.get("model") or el.DEFAULT_MODEL,
               "seed": int(L.get("seed", cfg.get("seed", 7))), "language": (L.get("lang") or cfg.get("language") or "de")[:2]}
        job["fp"] = hashlib.sha256(json.dumps([job[k] for k in ("say", "voice", "settings", "model", "seed", "language")],
                                              sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        out.append(job)
    for i, j in enumerate(out):                      # Nachbarsätze derselben Stimme für natürliche Übergänge
        j["before"] = out[i - 1]["say"] if i and out[i - 1]["voice"] == j["voice"] else None
        j["after"] = out[i + 1]["say"] if i + 1 < len(out) and out[i + 1]["voice"] == j["voice"] else None
    return out


def spoken_words(alignment: dict) -> list[list]:
    """Zeichen-Zeiten → [[wort, start, ende], …]"""
    words, cur, t0, t1 = [], "", 0.0, 0.0
    for ch, a, b in zip(alignment.get("characters") or [], alignment.get("character_start_times_seconds") or [],
                        alignment.get("character_end_times_seconds") or []):
        if ch.isspace():
            if cur:
                words.append([cur, t0, t1])
            cur = ""
            continue
        if not cur:
            t0 = a
        cur, t1 = cur + ch, b
    if cur:
        words.append([cur, t0, t1])
    return words


def screen_words(words: list[list], text: str) -> list[list]:
    """Zeiten auf die Wörter des Bildschirmtexts legen, wenn Lexikon oder `say` anders buchstabieren."""
    shown = text.split()
    if not words or not shown:
        return words
    if len(words) == len(shown):
        return [[w, a, b] for w, (_, a, b) in zip(shown, words)]
    t0, t1 = words[0][1], words[-1][2]               # Wortzahl weicht ab: nach Zeichenlänge verteilen
    total, pos, out = sum(len(w) for w in shown), 0, []
    for w in shown:
        a, pos = pos, pos + len(w)
        out.append([w, t0 + (t1 - t0) * a / total, t0 + (t1 - t0) * pos / total])
    return out


def trim(src: Path, dst: Path, rate: int) -> tuple[float, float]:
    """MP3 → Mono-WAV ohne Stille an den Rändern. Gibt (Versatz am Anfang, Dauer) zurück."""
    raw = dst.with_name(dst.name + ".raw.wav")
    ffmpeg(["-i", str(src), "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", str(raw)], "Stimme dekodieren")
    with wave.open(str(raw)) as w:
        a = array.array("h", w.readframes(w.getnframes()))
    raw.unlink()
    if sys.byteorder == "big":
        a.byteswap()
    limit = max((abs(x) for x in a), default=0) * 0.02
    if not limit:
        die(f"{dst.stem}: Aufnahme ist stumm")
    first = next(i for i, x in enumerate(a) if abs(x) > limit)
    last = len(a) - next(i for i, x in enumerate(reversed(a)) if abs(x) > limit)
    first, last = max(0, first - int(0.03 * rate)), min(len(a), last + int(0.10 * rate))
    write_wav(dst, a[first:last], rate)
    return first / rate, (last - first) / rate


def write_wav(dst: Path, samples: array.array, rate: int) -> None:
    if sys.byteorder == "big":
        samples = array.array("h", samples)
        samples.byteswap()
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


def judge(job: dict, wav: Path, dur: float) -> list[str]:
    problems = []
    wps = len(job["say"].split()) / dur
    if len(job["say"].split()) >= 4 and not WPS[0] <= wps <= WPS[1]:
        problems.append(f"Tempo {wps:.1f} Wörter/s")
    if job["language"] == "de" and sc.stt_available():
        heard = " ".join(w for w, _, _ in sc.transcribe_words(wav, "de"))
        ok, why = sc.check_transcript(job["text"], heard)
        if not ok and job["say"] != job["text"]:
            ok, why = sc.check_transcript(job["say"], heard)
        if not ok:
            problems += [*why, f"gehört: {heard}"]
    return problems


def speak(job: dict, out: Path, rate: int, retries: int, budget: list[int]) -> dict:
    with tempfile.TemporaryDirectory() as td:
        best = None
        for take in range(retries + 1):
            if take and budget[0] < len(job["say"]):
                print("    Zeichengrenze erreicht, kein weiterer Versuch")
                break
            budget[0] -= len(job["say"])
            mp3, align = el.synthesize(job["say"], job["voice"], model=job["model"], settings=job["settings"],
                                       seed=job["seed"] + 1000 * take, language=job["language"],
                                       before=job["before"], after=job["after"])
            src, wav = Path(td) / f"{take}.mp3", Path(td) / f"{take}.wav"
            src.write_bytes(mp3)
            offset, dur = trim(src, wav, rate)
            words = [[w, round(max(0, a - offset), 3), round(min(dur, b - offset), 3)] for w, a, b in
                     screen_words(spoken_words(align), job["text"])]
            problems = judge(job, wav, dur)
            print(f"    {dur:.2f} s " + ("✔" if not problems else "✖ " + "; ".join(problems)))
            if best is None or len(problems) < len(best[3]):
                best = (wav, dur, words, problems)
            if not problems:
                break
        shutil.copyfile(best[0], out / f"{job['id']}.wav")
        return {"dur": round(best[1], 3), "words": best[2], "problems": best[3]}


def draft(job: dict, out: Path, rate: int) -> dict:
    n = len(job["say"].split())
    dur = round(max(0.8, n / DRAFT_WPS), 3)
    write_wav(out / f"{job['id']}.wav", array.array("h", bytes(2 * int(dur * rate))), rate)
    words = [[w, round(a, 3), round(b, 3)] for w, a, b in screen_words([["", 0.0, 0.0], ["", 0.0, dur]], job["text"])] \
        if len(job["text"].split()) != 2 else [[w, i * dur / 2, (i + 1) * dur / 2] for i, w in enumerate(job["text"].split())]
    return {"dur": dur, "words": words, "problems": []}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film", help="Filmordner bzw. Name unter films/ – oder lines.json")
    ap.add_argument("out", nargs="?", help="Zielordner (nur mit lines.json)")
    ap.add_argument("--only", help="IDs, kommagetrennt")
    ap.add_argument("--force", action="store_true", help="auch Unverändertes neu sprechen (neuer Seed bei jedem Mal)")
    ap.add_argument("--cost", action="store_true", help="nur Zeichenzahl und Guthaben zeigen")
    ap.add_argument("--draft", action="store_true", help="stumme Platzhalter, ohne ElevenLabs")
    ap.add_argument("--max-chars", type=int)
    ap.add_argument("--rate", type=int, default=48000, help="Abtastrate der WAV-Dateien")
    a = ap.parse_args()

    if a.film.endswith(".json"):
        src = Path(a.film).resolve()
        if not a.out:
            die("Zielordner fehlt: voice.py lines.json voices/")
        out, film = Path(a.out).resolve(), load_json(src.parent / "film.json")
        if not src.is_file():
            die(f"{src} fehlt")
    else:
        pdir = film_dir(a.film)
        src, out, film = pdir / "lines.json", pdir / "voices", load_json(pdir / "film.json")
    lines = load_json(src)
    if not isinstance(lines, list) or not lines:
        die(f"{src}: Liste mit Sprechtexten erwartet")
    cfg = voice_config(film)
    jobs = plan(lines, cfg)
    only = {x.strip() for x in a.only.split(",")} if a.only else None
    if only and only - {j["id"] for j in jobs}:
        die(f"Unbekannte IDs: {', '.join(sorted(only - {j['id'] for j in jobs}))}")

    out.mkdir(parents=True, exist_ok=True)
    state = load_json(out / "state.json", {}) or {}
    todo = []
    for j in jobs:
        cur = state.get(j["id"]) or {}
        fresh = cur.get("fp") == j["fp"] and cur.get("rate") == a.rate and (out / f"{j['id']}.wav").is_file()
        real = fresh and not cur.get("draft")
        if only and j["id"] not in only:
            continue
        if a.draft and cur and not cur.get("draft") and (out / f"{j['id']}.wav").is_file():
            continue                                  # Bezahltes nie durch einen Platzhalter ersetzen
        if a.force and not a.draft:
            j["seed"] += 10_000 * (int(cur.get("n", 0)) + 1)
            todo.append(j)
        elif not (fresh if a.draft else real):
            todo.append(j)

    chars = sum(len(j["say"]) for j in todo)
    if not a.draft:
        print(f"ElevenLabs: {len(todo)} von {len(jobs)} Sätzen neu, {chars} Zeichen")
        if todo or a.cost:
            sub = el.subscription() if el.has_key() else {}
            left = el.credits_left(sub)
            if left is not None:
                print(f"  Tarif {sub.get('tier')}, {left} Credits frei")
                if sub.get("tier") == "free":
                    print("  ⚠ Kostenloser Tarif: Aufnahmen sind nicht kommerziell nutzbar, auch nicht nach einem späteren Upgrade.")
                if chars > left and not a.cost:
                    die("Guthaben reicht nicht")
        if a.cost:
            return
        limit = a.max_chars or int(cfg.get("maxChars", 3000))
        if chars > limit:
            die(f"Der Lauf würde {chars} Zeichen senden, erlaubt sind {limit}. Mit dem User klären, dann --max-chars {chars}.", 3)
        budget = [limit]
        if todo and not (sc.stt_available()):
            print("  Hinweis: whisper-cli oder Modell fehlt, geprüft wird nur das Sprechtempo")

    for j in todo:
        print(f"  {j['id']}: {j['text'][:70]}")
        res = draft(j, out, a.rate) if a.draft else speak(j, out, a.rate, int(cfg.get("retries", 1)), budget)
        n = int((state.get(j["id"]) or {}).get("n", 0)) + (1 if a.force else 0)
        state[j["id"]] = {"fp": j["fp"], "rate": a.rate, "n": n, **res, **({"draft": True} if a.draft else {})}
        save_json(out / "state.json", state)          # nach jedem Satz sichern: Bezahltes geht nicht verloren

    have = [j["id"] for j in jobs if j["id"] in state]
    save_json(out / "dur.json", {i: state[i]["dur"] for i in have})
    save_json(out / "words.json", {i: state[i]["words"] for i in have})
    bad = [i for i in have if state[i].get("problems")]
    if bad:
        print(f"⚠ Bitte anhören: {', '.join(bad)}")
    drafts = [i for i in have if state[i].get("draft")]
    print(f"✔ {len(have)} Sätze, {sum(state[i]['dur'] for i in have):.1f} s" + (" · stumme Platzhalter: " + ", ".join(drafts) if drafts else ""))


if __name__ == "__main__":
    main()
