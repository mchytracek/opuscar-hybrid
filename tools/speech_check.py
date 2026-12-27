"""Vollständigkeitsprüfung deutscher Sprachaufnahmen mit whisper-cli (aus vidgen übernommen).

Fehlt whisper-cli oder das Modell, meldet stt_available() False und voice.py prüft nur das Sprechtempo."""
from __future__ import annotations

import difflib
import os
import re
import shutil
import tempfile
from pathlib import Path

from _common import run

WHISPER_MODEL = Path(os.environ.get(
    "VIDGEN_WHISPER_MODEL", Path.home() / ".local/share/whisper-cpp/ggml-large-v3-turbo-q5_0.bin"))


def apply_lexicon(text: str, lexicon: dict | None) -> str:
    """Aussprache-Lexikon (voice.lexicon) anwenden – nur für die Sprachausgabe, nicht für Bildschirmtext."""
    for src, dst in (lexicon or {}).items():
        text = re.sub(rf"(?<![\w-]){re.escape(src)}(?![\w-])", dst, text, flags=re.IGNORECASE)
    return text


def stt_available() -> bool:
    return shutil.which("whisper-cli") is not None and WHISPER_MODEL.is_file()


def transcribe_words(path: Path, lang: str = "de") -> list[tuple[str, float, float]]:
    """Whisper mit Zeitstempel je Wort: [(wort, start_s, ende_s), …]."""
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "a.wav"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-ar", "16000", "-ac", "1", str(wav)])
        cp = run(["whisper-cli", "-m", str(WHISPER_MODEL), "-l", lang, "-np", "-ml", "1", "-sow", "-f", str(wav)])
    out = []
    for line in cp.stdout.splitlines():
        m = re.match(r"\[(\d+):(\d+):([\d.]+) --> (\d+):(\d+):([\d.]+)\][ \t]*(.*)$", line.strip())
        if not m or not m.group(7).strip():
            continue
        h1, m1, s1, h2, m2, s2, w = m.groups()
        out.append((w.strip(), int(h1) * 3600 + int(m1) * 60 + float(s1), int(h2) * 3600 + int(m2) * 60 + float(s2)))
    return out


def lexicon_may_explain(problems: list[str], lexicon: dict | None) -> bool:
    """Lautschrift-Fassung nur gelten lassen, wenn ausschließlich Lexikon-Wörter fehlen – nie bei Abkürzungen."""
    lex_words = {w for k in (lexicon or {}) if not re.fullmatch(r"[A-ZÄÖÜ]{2,}", k) for w in _words(k)}
    missing = [w for p in problems if p.startswith("fehlt: ") for w in p[7:].split(", ")]
    only_missing = all(p.startswith("fehlt: ") for p in problems)
    return only_missing and bool(missing) and set(missing) <= lex_words


def _words(text: str) -> list[str]:
    text = re.sub(r"(?<=[a-zA-ZäöüÄÖÜ])\.(?=[a-zA-Z])", " punkt ", text)  # „beispiel.de“ = gesprochen „punkt“
    return re.findall(r"[a-zäöüß0-9]+", text.lower().replace("-", " "))


def koelner_phonetik(word: str) -> str:
    """Kölner Phonetik: gleich klingende deutsche Wörter → gleicher Code (Road ≈ Root, Haus ≠ raus)."""
    w = word.lower().replace("ä", "a").replace("ö", "o").replace("ü", "u").replace("ß", "s")
    w = re.sub(r"[^a-z]", "", w)
    codes = []
    for i, ch in enumerate(w):
        prev = w[i - 1] if i else "#"
        nxt = w[i + 1] if i + 1 < len(w) else "#"  # „#“ statt "", weil "" in "abc" immer True ist
        if ch in "aeijouy":
            c = "0"
        elif ch == "h":
            c = ""
        elif ch == "b" or (ch == "p" and nxt != "h"):
            c = "1"
        elif ch in "dt":
            c = "8" if nxt in "csz" else "2"
        elif ch in "fvw" or (ch == "p" and nxt == "h"):
            c = "3"
        elif ch in "gkq":
            c = "4"
        elif ch == "c":
            if i == 0:
                c = "4" if nxt in "ahkloqrux" else "8"
            else:
                c = "8" if prev in "sz" or nxt not in "ahkoqux" else "4"
        elif ch == "x":
            c = "8" if prev in "ckq" else "48"
        elif ch == "l":
            c = "5"
        elif ch in "mn":
            c = "6"
        elif ch == "r":
            c = "7"
        elif ch in "sz":
            c = "8"
        else:
            c = ""
        codes.append(c)
    out = ""
    for c in "".join(codes):
        if not out or c != out[-1]:
            out += c
    return out[0] + out[1:].replace("0", "") if out else ""


def _similar(a: str, b: str) -> bool:
    if len(a) >= 4 and len(b) >= 3 and koelner_phonetik(a) == koelner_phonetik(b):
        return True
    if len(a) <= 3 and (not b or a[0] != b[0]):  # „dir“ ≠ „ihr“, aber „von“ ≈ „vom“
        return False
    need = 0.8 if len(a) > 3 else 0.66
    return difflib.SequenceMatcher(None, a, b).ratio() >= need


_ONES = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn",
         "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]


_TENS = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]


def zahl_de(n: int) -> str:
    """Ganzzahl → deutsches Zahlwort (bis 999 999 999), z. B. 37 → „siebenunddreißig“."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        one = "ein" if n % 10 == 1 else _ONES[n % 10]
        return (one + "und" if n % 10 else "") + _TENS[n // 10]
    if n < 1000:
        rest = n % 100
        return ("ein" if n // 100 == 1 else _ONES[n // 100]) + "hundert" + (zahl_de(rest) if rest else "")
    if n < 1_000_000:
        rest = n % 1000
        head = "ein" if n // 1000 == 1 else zahl_de(n // 1000)
        return head + "tausend" + (zahl_de(rest) if rest else "")
    if n < 1_000_000_000:
        mio, rest = divmod(n, 1_000_000)
        head = "eine million" if mio == 1 else zahl_de(mio) + " millionen"
        return head + (" " + zahl_de(rest) if rest else "")
    return str(n)


def _spell_numbers(words: list[str]) -> list[str]:
    """Whisper schreibt Zahlen als Ziffern („37“) – für den Vergleich mit dem Skript ausschreiben."""
    out: list[str] = []
    for w in words:
        out.extend(zahl_de(int(w)).split() if w.isdigit() and len(w) <= 9 else [w])
    return out


def check_transcript(expected: str, heard: str) -> tuple[bool, list[str]]:
    """Jedes Wort (≥ 2 Zeichen) des Skripts muss in Reihenfolge vorkommen; keine Wiederholung, nichts Überzähliges."""
    exp, got = _spell_numbers(_words(expected)), _spell_numbers(_words(heard))
    acronyms = {a.lower() for a in re.findall(r"\b[A-ZÄÖÜ]{2,}\b", expected)}  # DNS, IP: exakt prüfen
    missing, cur = [], 0
    for w in exp:
        if len(w) < 2:
            continue
        hit = None
        if len(w) == 2:  # kurze Wörter nur in unmittelbarer Nähe suchen (oft in Komposita verschluckt)
            for j in range(cur, min(cur + 3, len(got))):
                if _similar(w, got[j]) or w in got[j]:
                    hit = j
                    break
            if hit is None:
                missing.append(w)
            continue
        for j in range(cur, len(got)):
            for n in (1, 2, 3):
                if j + n > len(got):
                    break
                c = "".join(got[j:j + n])
                if (c == w) if w in acronyms else (_similar(w, c) or (len(w) >= 4 and w in c)):
                    hit = j + n - 1  # Position des letzten beteiligten Wortes
                    break
            if hit is not None:
                break
        if hit is None:
            missing.append(w)
        else:
            cur = hit  # gleiche Position darf erneut passen (Komposita wie „beispielpunkt“)
    problems = [f"fehlt: {', '.join(missing)}"] if missing else []
    if len(got) > len(exp) * 1.25 + 1:
        problems.append(f"zu viele Wörter ({len(got)} statt {len(exp)})")
    tail = " ".join(got[-3:])
    if len(got) >= 6 and tail in " ".join(got[:-3]):
        problems.append(f"Wiederholung: „{tail}“")
    return not problems, problems
