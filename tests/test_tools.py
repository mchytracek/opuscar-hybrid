"""python3 -m unittest discover tests      (braucht ffmpeg; weder ComfyUI noch ElevenLabs)"""
import base64, json, os, shutil, stat, subprocess, sys, tempfile, threading, unittest, wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import comfy as cu, gen, speech_check, voice  # noqa: E402

CALLS = []


class Fake(BaseHTTPRequestHandler):
    """ComfyUI (/system_stats, /history) und ElevenLabs in einem."""
    def log_message(self, *_): pass

    def send(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/system_stats": return self.send({"system": {"comfyui_version": "test"}})
        if self.path.startswith("/history"): return self.send({})
        if self.path == "/v1/user/subscription": return self.send({"tier": "creator", "character_count": 100, "character_limit": 5000})
        self.send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append((self.path, body, self.headers["xi-api-key"]))
        text = body["text"]; n = len(text); dur = max(1.0, len(text.split()) / 2.5)
        mp3 = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=300:r=44100:d={dur}",
                              "-af", "adelay=500,apad=pad_dur=0.7", "-f", "mp3", "-"], capture_output=True, check=True).stdout
        at = [.5 + dur * i / n for i in range(n + 1)]
        self.send({"audio_base64": base64.b64encode(mp3).decode(), "alignment": {"characters": list(text),
                   "character_start_times_seconds": at[:-1], "character_end_times_seconds": at[1:]}})


class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        CALLS.clear()
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "bin").mkdir(); (self.tmp / "c").mkdir()
        fake = self.tmp / "bin" / "comfy"; shutil.copyfile(ROOT / "tests" / "fake_comfy.py", fake); fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        url = f"http://127.0.0.1:{self.srv.server_port}"
        self.env = {**os.environ, "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "FAKE_COMFY_DIR": str(self.tmp / "c"),
                    "COMFYUI_URL": url, "ELEVENLABS_API_URL": url, "ELEVENLABS_API_KEY": "geheim", "VIDGEN_CONFIG": str(self.tmp),
                    "VIDGEN_WHISPER_MODEL": "/gibt/es/nicht"}
        self.film = self.tmp / "film"; shutil.copytree(ROOT / "templates" / "film", self.film)

    def tool(self, name, *args, rc=0):
        cp = subprocess.run([sys.executable, str(ROOT / "tools" / name), *map(str, args)], env=self.env, capture_output=True, text=True)
        self.assertEqual(cp.returncode, rc, cp.stdout + cp.stderr)
        self.assertNotIn("geheim", cp.stdout + cp.stderr)
        return cp.stdout + cp.stderr

    def runs(self):
        f = self.tmp / "c" / "log.jsonl"
        return [e for e in map(json.loads, f.read_text().splitlines()) if e["cmd"] == "run"] if f.exists() else []

    def edit(self, name, fn):
        p = self.film / name; d = json.loads(p.read_text()); fn(d); p.write_text(json.dumps(d))

    def man(self): return json.loads((self.film / "gen/manifest.json").read_text())

    # --- ComfyUI ---
    def test_gen_all_then_nothing(self):
        self.tool("gen.py", self.film)
        m = self.man()
        self.assertEqual(m["wellen"]["frames"], 7 * 24)
        self.assertEqual(len(list((self.film / "gen/wellen").glob("*.jpg"))), 168)
        self.assertEqual(len(self.runs()), 7)                    # 4 Bilder, 2 Freisteller, 1 Clip
        clip = next(r["slots"] for r in self.runs() if "320.value" in r["slots"])
        self.assertEqual(clip["320.value_4"], "10")              # 7 s + 3 s wegen der Abblendung
        self.assertIn("0 erzeugt", self.tool("gen.py", self.film))
        self.assertEqual(len(self.runs()), 7)

    def test_change_renews_dependents_only(self):
        self.tool("gen.py", self.film); n = len(self.runs())
        self.edit("film.json", lambda d: d["assets"]["see"].update(seed=99))
        out = self.tool("gen.py", self.film)
        self.assertEqual(len(self.runs()) - n, 2, out)           # see und wellen

    def test_force_only_does_not_touch_parent(self):
        self.tool("gen.py", self.film); n = len(self.runs())
        self.tool("gen.py", self.film, "--force", "--only", "wellen")
        self.assertEqual(len(self.runs()) - n, 1)

    def test_draft_is_replaced_and_never_replaces(self):
        self.tool("gen.py", self.film, "--draft"); self.assertEqual(self.runs(), [])
        self.tool("gen.py", self.film); self.assertFalse(any(a.get("draft") for a in self.man().values()))
        self.edit("film.json", lambda d: d["assets"]["turm"].update(seed=5))
        self.tool("gen.py", self.film, "--draft"); self.assertNotIn("draft", self.man()["turm"])

    def test_refs_and_music(self):
        def add(d):
            d["assets"]["matrose2"] = {"kind": "figure", "refs": ["matrose", "turm"], "prompt": "waves"}
            d["assets"]["lied"] = {"kind": "music", "tags": "sea", "seconds": 5}
        self.edit("film.json", add)
        self.tool("gen.py", self.film, "--only", "matrose2,lied")
        s = next(r["slots"] for r in self.runs() if "459.prompt" in r["slots"])
        self.assertIn("<image2>", s["459.prompt"]); self.assertIn("600.image", s)
        self.assertEqual(self.man()["lied"]["src"], "lied.wav")

    def test_errors_before_work(self):
        def bad(d): d["assets"].update(x={"kind": "clip", "from": "nix", "motion": "m", "seconds": 9}, y={"kind": "plate", "promt": "z"})
        self.edit("film.json", bad)
        out = self.tool("gen.py", self.film, rc=1)
        for w in ("nix", "7,5", "promt"): self.assertIn(w, out)
        self.assertEqual(self.runs(), [])

    def test_gen_image_like_original(self):
        self.assertIn("ComfyUI test", self.tool("gen_image.py", "--check"))
        env = subprocess.run([sys.executable, str(ROOT / "tools/gen_image.py"), "a cat", "--aspect", "2.35:1", "--name", "k", "--out",
                              str(self.tmp / "o"), "--reasoning", "low"], env=self.env, capture_output=True, text=True)
        path = Path(env.stdout.strip()); self.assertTrue(path.is_file(), env.stdout + env.stderr)   # stdout = nur der Pfad
        w, h = gen.image_dims(path); self.assertLess(abs(w / h / 2.35 - 1), .05)
        self.tool("gen_image.py", "red hat", "--edit", "--ref", path, "--out", self.tmp / "o", "--name", "e")
        self.assertIn("red hat", self.runs()[-1]["slots"]["459.prompt"])
        self.env["COMFYUI_URL"] = "http://127.0.0.1:9"
        self.tool("gen_image.py", "--check", rc=4)

    def test_sizes(self):
        for a in ("16:9", "9:16", "1:1", "2.35:1", "3:4", "4:3", "21:9"):
            w, h = cu.size_for(a); x, y = map(float, a.split(":"))
            self.assertEqual((w % 16, h % 16), (0, 0)); self.assertLess(abs(w / h / (x / y) - 1), .05)

    # --- ElevenLabs ---
    def test_voice_files_timing_and_cache(self):
        self.tool("voice.py", self.film)
        self.assertEqual(len(CALLS), 4)
        self.assertIn("TUKJhQmz3RPYBNAgC5A1/with-timestamps", CALLS[0][0]); self.assertEqual(CALLS[0][2], "geheim")
        self.assertNotIn("previous_text", CALLS[0][1]); self.assertIn("previous_text", CALLS[1][1])
        dur, words = (json.loads((self.film / f"voices/{n}.json").read_text()) for n in ("dur", "words"))
        with wave.open(str(self.film / "voices/s1.wav")) as w: self.assertAlmostEqual(w.getnframes() / w.getframerate(), dur["s1"], 2)
        self.assertEqual([w[0] for w in words["s1"]], "Nachts sieht jede Küste gleich aus.".split())
        self.assertLess(words["s1"][0][1], .1)                    # 0,5 s Stille am Anfang herausgerechnet
        self.tool("voice.py", self.film); self.assertEqual(len(CALLS), 4)
        self.tool("voice.py", self.film, "--force", "--only", "s2"); self.assertEqual(len(CALLS), 5)
        self.assertNotEqual(CALLS[4][1]["seed"], CALLS[1][1]["seed"])
        self.tool("voice.py", self.film); self.assertEqual(len(CALLS), 5)

    def test_voice_cost_guards(self):
        self.assertIn("Zeichen", self.tool("voice.py", self.film, "--cost")); self.assertEqual(CALLS, [])
        self.tool("voice.py", self.film, "--max-chars", "50", rc=3); self.assertEqual(CALLS, [])
        self.edit("lines.json", lambda d: d[0].update(text="wort " * 1000))
        self.assertIn("Guthaben", self.tool("voice.py", self.film, "--max-chars", "9999", rc=1)); self.assertEqual(CALLS, [])

    def test_voice_draft_free_and_never_overwrites(self):
        self.tool("voice.py", self.film, "--draft"); self.assertEqual(CALLS, [])
        words = json.loads((self.film / "voices/words.json").read_text())
        self.assertEqual(" ".join(w[0] for w in words["s3"]), json.loads((self.film / "lines.json").read_text())[2]["text"])
        self.tool("voice.py", self.film); self.assertEqual(len(CALLS), 4)
        self.edit("lines.json", lambda d: d[0].update(text="Ganz neu geschrieben."))
        self.tool("voice.py", self.film, "--draft")
        self.assertNotIn("draft", json.loads((self.film / "voices/state.json").read_text())["s1"])

    def test_voice_like_original_tts(self):
        lines = self.tmp / "l.json"; lines.write_text(json.dumps([{"id": "a", "text": "Hallo du da draußen.", "voice": "bm_george", "speed": .92, "lang": "de"}]))
        shim = ROOT / "library/core/tts/tts_zh.py"
        if not shim.exists(): self.skipTest("library/ fehlt")
        cp = subprocess.run([sys.executable, str(shim), str(lines), str(self.tmp / "v"), "--voice", "zh-CN-X"], env=self.env, capture_output=True, text=True)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        with wave.open(str(self.tmp / "v/a.wav")) as w: self.assertEqual(w.getframerate(), 24000)
        self.assertEqual(CALLS[0][1]["voice_settings"]["speed"], .92)

    def test_words_follow_screen_text(self):
        w = voice.screen_words([["Deh-Enn-Ess", 0, 1], ["hilft", 1, 2]], "DNS hilft"); self.assertEqual(w[0], ["DNS", 0, 1])
        w = voice.screen_words([["neunzehnhundert", 0, 1], ["achtzig", 1, 2]], "1980"); self.assertEqual(w, [["1980", 0, 2]])

    def test_speech_check(self):
        self.assertTrue(speech_check.check_transcript("Zwei Blitze, dann Pause.", "zwei Blitze dann Pause")[0])
        self.assertFalse(speech_check.check_transcript("Zwei Blitze, dann eine lange Pause.", "Zwei Blitze Pause")[0])


if __name__ == "__main__":
    unittest.main()
