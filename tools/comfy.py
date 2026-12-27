"""ComfyUI-Bausteine: Bild, Bildbearbeitung mit Referenz, Freistellen, Clip, Musik.

Slots und Eigenheiten der Workflows: comfy/workflows/README.md. Alle Läufe gehen über comfy-cli.
"""
from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
import time
from pathlib import Path

from _common import (WORKFLOWS, comfy, comfy_history_ids, comfy_output, comfy_wait_for_output, die,
                     ffmpeg, run)

# Slot-Zuordnung je Workflow (siehe comfy/workflows/README.md)
IMAGE = {"file": "image_z_image_turbo.json", "prompt": "57.text", "width": "57.width",
         "height": "57.height", "seed": "57.seed", "prefix": "9.filename_prefix"}


I2V = {"file": "video_ltx2_3_i2v.json", "image": "269.image", "prompt": "320.value",
       "enhance": "320.value_1", "width": "320.value_2", "height": "320.value_3",
       "seconds": "320.value_4", "fps": "320.value_5", "seed": "320.noise_seed",
       "prefix": "75.filename_prefix"}


MUSIC = {"file": "audio_ace_step1_5_xl_turbo.json", "tags": "94.tags", "lyrics": "94.lyrics",
         "bpm": "94.bpm",
         # 99 ist ein reiner UI-PrimitiveNode (nicht in object_info) – comfy-cli ≥ 1.13 lehnt
         # Slots darauf ab. Beim Konvertieren ins API-Format zählen ohnehin die Widget-Werte
         # der Ziel-Nodes, deshalb die Dauer direkt in 98/94 setzen.
         "seconds": ["98.seconds", "94.duration"], "seed": "109.value", "prefix": "111.filename_prefix"}


# Qwen Image 2.1 Turbo Edit: 1 Bild (Umstilen, z. B. Foto → Figur) bzw. 2 Bilder (Szene + Referenzfigur).
# 459.switch=true → Ausgabegröße aus width/height; bei false übernimmt Qwen die Größe von Bild 1
# (ein 2142×2856-Handyfoto ergab so 2144×2848 und ~16 min statt < 1 min).
QEDIT = {"file": "image_qwen_2_1_turbo_edit.json", "prompt": "459.prompt", "width": "459.width",
         "height": "459.height", "switch": "459.switch", "seed": "459.seed", "image": "470.image",
         "prefix": "461.filename_prefix"}


QEDIT_REF = {**QEDIT, "file": "image_qwen_2_1_turbo_edit_ref.json", "ref": "600.image"}


# Qwen Edit braucht auf dem Mac (MPS) bei großen Bildern deutlich länger als auf CUDA
QEDIT_TIMEOUT = 2400


# Eingabebilder für Qwen Edit höchstens so groß (längere Seite) – größer kostet nur Zeit
QEDIT_MAX_SIDE = 1536


# BiRefNet (in ComfyUI eingebaut): Bild → RGBA-PNG
CUTOUT = {"file": "image_birefnet_rmbg.json", "image": "17.image", "prefix": "18.filename_prefix"}


CLIP_SIZE = {"landscape": (1280, 720), "portrait": (720, 1280), "square": (960, 960)}


# LTX-2.3 blendet die letzten ~2 s eines Clips nach Schwarz ab (beobachtet bei i2v, 25 fps).
# Clips deshalb länger erzeugen als die Szene; reicht auch das nicht (Szene > ~7,7 s bei
# max. 10 s), spielt der Compositor den Clip leicht verlangsamt (visual.props.playbackRate).
LTX_FADE_TAIL = 2.3


CLIP_EXTRA = 3


CLIP_MAX = 10


def run_workflow(pdir: Path, name: str, spec: dict, overrides: dict, timeout: int, dry: bool) -> Path | None:
    """Arbeitskopie der Vorlage anlegen, Slots setzen, ausführen, Ausgabe als lokale Datei.

    Gibt `comfy run` nach `timeout` auf, läuft der Job in ComfyUI aber weiter, wartet die Funktion
    noch einmal bis zu `timeout` Sekunden und holt das Ergebnis aus der ComfyUI-History
    (erkannt am filename_prefix, nur Jobs, die nach dem Start dieses Aufrufs entstanden sind)."""
    work = pdir / ".work" / f"{name}.json"
    work.parent.mkdir(exist_ok=True)
    shutil.copyfile(WORKFLOWS / spec["file"], work)  # absoluter spec["file"] (generiert) bleibt absolut
    pairs = [f"{slot}={v}" for k, v in overrides.items()
             for slot in (spec[k] if isinstance(spec[k], list) else [spec[k]])]
    if dry:
        print(f"  [dry] {spec['file']}: " + "  ".join(p[:70] for p in pairs))
        return None
    env = comfy("workflow", "set-slot", str(work), *pairs)
    if not env["ok"]:
        die(f"set-slot {name}: {env['error']}")
    prefix = str(overrides.get("prefix") or "")
    before = comfy_history_ids() if prefix else set()
    t0 = time.time()
    try:
        env = comfy("run", "--workflow", str(work), "--wait", "--timeout", str(timeout), timeout=timeout + 60)
    except subprocess.TimeoutExpired:
        env = {"ok": False, "error": f"comfy run nach {timeout + 60} s abgebrochen"}
    if env["ok"] and (env.get("data") or {}).get("status") == "completed":
        outs = env["data"].get("outputs") or []
        if not outs:
            die(f"{name}: keine Ausgabedatei gemeldet")
        print(f"  ✔ {name} in {time.time() - t0:.0f} s")
        return comfy_output(outs[0], pdir)
    problem = env.get("error") or env.get("data")
    if prefix:
        print(f"  … {name}: comfy run meldet {str(problem)[:200]} – prüfe, ob der Job in ComfyUI weiterläuft")
        url = comfy_wait_for_output(prefix, before, max_wait=timeout)
        if url:
            print(f"  ✔ {name} in {time.time() - t0:.0f} s (Ergebnis aus der ComfyUI-History)")
            return comfy_output(url, pdir)
    die(f"{name} fehlgeschlagen: {problem}\n→ MCP get_logs / job(action='status') prüfen")
    return None


def fit_image(src: Path, dst: Path, max_side: int, min_height: int | None = None) -> None:
    """Bild so skalieren, dass die längere Seite ≤ max_side ist (und optional die Höhe ≥ min_height).

    Läuft komplett in ffmpeg-Ausdrücken, damit die EXIF-Drehung von Handyfotos (ffmpeg dreht
    automatisch) schon berücksichtigt ist."""
    L = max_side
    if min_height:
        M = min_height
        w = f"if(gte(iw,ih),if(gt(iw,{L}),{L},if(lt(ih,{M}),-2,iw)),-2)"
        h = f"if(gte(iw,ih),if(gt(iw,{L}),-2,if(lt(ih,{M}),{M},ih)),if(gt(ih,{L}),{L},if(lt(ih,{M}),{M},ih)))"
    else:
        w = f"if(gte(iw,ih),if(gt(iw,{L}),{L},iw),-2)"
        h = f"if(gte(iw,ih),-2,if(gt(ih,{L}),{L},ih))"
    dst.parent.mkdir(parents=True, exist_ok=True)
    cp = run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf",
              f"scale='{w}':'{h}':flags=lanczos", "-frames:v", "1", str(dst)])
    if cp.returncode != 0:
        die(f"ffmpeg (Skalieren {src.name}): {cp.stderr.strip()}")


def stage(pdir: Path, src: Path, name: str, dry: bool, max_side: int | None = None) -> str:
    """Datei unter `name` in ComfyUIs input/ hochladen (lokal oder entfernt).
    Mit `max_side` wird ein Bild vorher auf diese längere Seite verkleinert."""
    if not dry:
        staged = pdir / ".work" / name
        staged.parent.mkdir(exist_ok=True)
        if max_side:
            fit_image(src, staged, max_side)
        else:
            shutil.copyfile(src, staged)
        env = comfy("upload", str(staged), "--overwrite")
        if not env["ok"]:
            die(f"Upload {name}: {env['error']}")
    return name


def qedit_refs_spec(pdir: Path, n: int) -> dict:
    """Slot-Zuordnung für Qwen Edit mit Szenenbild + n Referenzfiguren.

    n = 1 ist die Vorlage `image_qwen_2_1_turbo_edit_ref.json`. Für n > 1 entsteht daraus eine
    Arbeitskopie in .work/ mit weiteren LoadImage-Nodes an `images.image_3` … – so bleibt es eine
    Vorlage, und es hängen nie unbenutzte Bildeingänge am Subgraph. Slots: ref, ref_2, ref_3, …"""
    if n <= 1:
        return QEDIT_REF
    w = json.loads((WORKFLOWS / QEDIT_REF["file"]).read_text(encoding="utf-8"))
    nodes = {nd["id"]: nd for nd in w["nodes"]}
    edit, template = nodes[459], nodes[600]
    image_inputs = [i for i in edit["inputs"] if i["name"].startswith("images.")]
    next_node = max(max(nodes), w.get("last_node_id", 0)) + 1
    next_link = max([lk[0] for lk in w["links"]] + [w.get("last_link_id", 0)]) + 1
    spec = {**QEDIT_REF}
    for j in range(1, n):
        target = image_inputs[j + 1]  # images.image_3, image_4, …
        nd = copy.deepcopy(template)
        nd["id"] = next_node
        nd["pos"] = [template["pos"][0], template["pos"][1] + 360 * j]
        nd["outputs"][0]["links"] = [next_link]
        w["nodes"].append(nd)
        w["links"].append([next_link, next_node, 0, 459, edit["inputs"].index(target), "IMAGE"])
        target["link"] = next_link
        spec[f"ref_{j + 1}"] = f"{next_node}.image"
        next_node += 1
        next_link += 1
    w["last_node_id"], w["last_link_id"] = next_node - 1, next_link - 1
    path = pdir / ".work" / f"qedit_refs{n}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(w, ensure_ascii=False), encoding="utf-8")
    return {**spec, "file": str(path)}

def size_for(aspect: str, megapixels: float = 1.03) -> tuple[int, int]:
    """Breite×Höhe zum Seitenverhältnis, Vielfache von 16, rund ein Megapixel (Arbeitsbereich der Modelle)."""
    fixed = {"16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024)}
    if aspect in fixed:
        return fixed[aspect]
    try:
        a, b = (float(x) for x in aspect.split(":"))
        ratio = a / b
        if not 0.2 <= ratio <= 5:
            raise ValueError
    except (ValueError, ZeroDivisionError):
        die(f"Seitenverhältnis '{aspect}' ungültig (Breite:Höhe, z. B. 16:9, 2.35:1, 3:4)")
    w = math.sqrt(megapixels * 1e6 * ratio)
    return max(256, round(w / 16) * 16), max(256, round(w / ratio / 16) * 16)


def clip_size(w: int, h: int) -> tuple[int, int]:
    return CLIP_SIZE["landscape" if w > h * 1.1 else "portrait" if h > w * 1.1 else "square"]


CLIP_LIMIT = CLIP_MAX - LTX_FADE_TAIL      # nutzbare Sekunden: LTX blendet das Ende nach Schwarz ab


def make_image(pdir: Path, tag: str, name: str, prompt: str, size: tuple[int, int], seed: int, dry=False) -> Path | None:
    return run_workflow(pdir, name, IMAGE, {"prompt": prompt, "width": size[0], "height": size[1], "seed": seed,
                                            "prefix": f"hybrid/{tag}/{name}"}, timeout=900, dry=dry)


def make_edit(pdir: Path, tag: str, name: str, prompt: str, images: list[Path], size: tuple[int, int], seed: int,
              dry=False) -> Path | None:
    """Neues Bild aus 1–10 Eingabebildern; im Prompt heißen sie <image1>, <image2> …"""
    if not 1 <= len(images) <= 10:
        die(f"{name}: 1 bis 10 Referenzbilder möglich, nicht {len(images)}")
    names = [stage(pdir, p, f"hybrid_{tag}_{name}_in{i}.png", dry, max_side=QEDIT_MAX_SIDE)
             for i, p in enumerate(images, 1)]
    spec = QEDIT if len(names) == 1 else qedit_refs_spec(pdir, len(names) - 1)
    refs = {("ref" if i == 0 else f"ref_{i + 1}"): n for i, n in enumerate(names[1:])}
    return run_workflow(pdir, name, spec, {"prompt": prompt, "width": size[0], "height": size[1], "switch": "true",
                                           "seed": seed, "image": names[0], **refs, "prefix": f"hybrid/{tag}/{name}"},
                        timeout=QEDIT_TIMEOUT, dry=dry)


def make_cutout(pdir: Path, tag: str, name: str, image: Path, dry=False) -> Path | None:
    src = stage(pdir, image, f"hybrid_{tag}_{name}_src.png", dry)
    return run_workflow(pdir, f"{name}_cutout", CUTOUT, {"image": src, "prefix": f"hybrid/{tag}/{name}_cutout"},
                        timeout=600, dry=dry)


def make_clip(pdir: Path, tag: str, name: str, image: Path, motion: str, seconds: float, size: tuple[int, int],
              seed: int, dry=False) -> Path | None:
    secs = min(max(math.ceil(seconds) + CLIP_EXTRA, 3), CLIP_MAX)
    src = stage(pdir, image, f"hybrid_{tag}_{name}_start.png", dry)
    return run_workflow(pdir, name, I2V, {"image": src, "prompt": motion, "enhance": "false", "width": size[0],
                                          "height": size[1], "seconds": secs, "fps": 25, "seed": seed,
                                          "prefix": f"hybrid/{tag}/{name}"}, timeout=3600, dry=dry)


def make_music(pdir: Path, tag: str, name: str, tags: str, bpm: int, seconds: float, seed: int, dry=False) -> Path | None:
    # ACE-Step klingt einige Sekunden vor dem Ende aus: länger erzeugen, der Mix blendet aus
    return run_workflow(pdir, name, MUSIC, {"tags": tags, "lyrics": "[instrumental]", "bpm": bpm,
                                            "seconds": math.ceil(seconds + 12), "seed": seed,
                                            "prefix": f"hybrid/{tag}/{name}"}, timeout=1800, dry=dry)
