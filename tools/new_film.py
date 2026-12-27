#!/usr/bin/env python3
"""Legt einen Film aus der Vorlage an:  python3 tools/new_film.py "Warum der Himmel blau ist" [--slug himmel]"""
import argparse
import re
import shutil

from _common import REPO, die, load_json, save_json

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("title")
ap.add_argument("--slug")
a = ap.parse_args()
s = (a.slug or a.title).lower()
for x, y in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
    s = s.replace(x, y)
slug = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].strip("-")
if not slug:
    die("Aus dem Titel lässt sich kein Ordnername bilden: --slug angeben")
dst = REPO / "films" / slug
if dst.exists():
    die(f"films/{slug} gibt es schon")
shutil.copytree(REPO / "templates" / "film", dst)
shutil.copyfile(REPO / "runtime" / "hybrid.js", dst / "hybrid.js")
film = load_json(dst / "film.json")
film.update(title=a.title, slug=slug)
save_json(dst / "film.json", film)
print(f"✔ films/{slug}  (enthält den Beispielfilm als Ausgangspunkt)")
