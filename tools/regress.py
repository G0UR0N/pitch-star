"""Regression checks: what must stay true in Pitch Star (user, 2026-12-08, relayed by the Jarvis
Brains chat: "I prefer that performance not slide (get forgotten)"). Things the user asked for and
bugs that were fixed must not come back after a /clear, a compaction or a later patch.

Runs three kinds of check and exits 1 if any fails:
  1. source guards   a line that must be (or must not be) in a file
  2. tool tests      the PC tools run on a made-up pack in a temp folder (no Drive, no real songs)
  3. game tests      app\\selftest.js run in a headless browser (Edge or Chrome) on the real game page

publish.ps1 and build_apk.py run this first and stop when it fails.
EVERY fix or feature adds a check here (or a test in app\\selftest.js) in the same turn.
Usage: <venv python> tools\\regress.py [--list]      Report: tools\\regress.log
"""
import functools
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = Path(__file__).with_name("regress.log")
CHECKS = []


def check(what):
    def deco(fn):
        CHECKS.append((what, fn))
        return fn
    return deco


def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def need(rel, pattern, why=""):
    """None when the regex is in the file, else what is missing."""
    return None if re.search(pattern, text(rel)) else f"{rel}: missing /{pattern}/ {why}".rstrip()


def first(*problems):
    return next((p for p in problems if p), None)


# ---------- 1. source guards ----------
@check('swipe scrolls the song without edit mode (2026-12-07: "scroll with my finger swiping on the main screen without entering edit mode")')
def _():
    return first(need("app/app.js", r"if \(!S\.edit\) \{ if \(S\.mode === 'song' && e\.button <= 0\) S\.drag = pan; return; \}"),
                 need("app/app.js", r"\(!S\.edit && !S\.drag\?\.pan\)"),
                 need("app/style.css", r"canvas \{[^}]*touch-action: pan-y"))


@check("slowed speed keeps the pitch (2026-11-25 slow-mo practice)")
def _():
    return first(need("app/app.js", r"a\.preservesPitch = true; a\.webkitPreservesPitch = true"),
                 need("app/app.js", r"S\.backing\.playbackRate = S\.vocals\.playbackRate = r"))


@check('scoring only while the music plays; no 3-2-1 count-in (2026-11-23: "you can kill the 3 second countdown")')
def _():
    return need("app/app.js", r"// no count-in")


@check("breathe markers: drawn, draggable, saved with edits, merged, shifted by a trim (2026-11-29)")
def _():
    return first(need("app/app.js", r"function breathAt\("), need("app/app.js", r"function saveBreaths\("),
                 need("app/app.js", r"breaths: m\.breaths"), need("app/app.js", r"Math\.abs\(ts - b\) < BREATH_GRACE"),
                 need("tools/merge_edits.py", r'if "breaths" in ed'), need("tools/trim_song.py", r'meta\["breaths"\] = \['))


@check("start / end edits never cut the audio in a merge (2026-12-07)")
def _():
    return first(need("app/app.js", r"clipV: m\.fullDuration \? 2 : undefined"),
                 need("tools/merge_edits.py", r'if ed\.get\("clipV"\) == 2:'))


@check("Auto-set delay adds 200 ms for singing, switchable (2026-11-24 / 25)")
def _():
    return first(need("app/app.js", r"const TICK_EXTRA = 200;"), need("app/index.html", r'id="calibExtra"'),
                 need("app/app.js", r"settings\.tickExtra === false \? 0 : TICK_EXTRA"))


@check('the app asks the browser to keep its songs (2026-11-24, after a device lost its library)')
def _():
    return need("app/app.js", r"navigator\.storage\.persist\(\)")


@check('lyrics ship only above 95% in prep and in the app (2026-11-23: ">95%")')
def _():
    return first(need("prep/prep.py", r"(?m)^LYRIC_SHIP = 0\.95$"), need("app/app.js", r"const LYRIC_SHIP = 0\.95;"),
                 need("app/app.js", r"c\.agree <= LYRIC_SHIP \|\| c\.coverage <= LYRIC_SHIP"))


@check("the user's edited notes and typed lyrics are never overwritten by the tools")
def _():
    return first(need("tools/lyrics_user.py", r'\(meta\["notes"\], 0\) if meta\.get\("edited"\)', "(2026-11-29: an export wiped lyrics, then notes were at risk)"),
                 need("prep/prep.py", r'old\.get\("edited"\) or old\.get\("editsMerged"\) or old\.get\("trimmedStart"\)', "(prep must not rebuild an edited pack)"),
                 need("tools/merge_edits.py", r'shutil\.copy2\(pack, backup\)', "(merge backs the pack up first)"))


@check('the singer-tag tool stays removed (2026-11-29: "kill the whole "whose singing" bit")')
def _():
    return "tools/label_voices.py is back" if (ROOT / "tools" / "label_voices.py").exists() else None


@check("JSON from Drive is read with utf-8-sig (2026-11-23: a BOM silently skipped the on-screen lyrics)")
def _():
    return need("tools/merge_edits.py", r'read_text\(encoding="utf-8-sig"\)')


@check('tablet app: own user agent, no service worker, both Drive copies (2026-12-07: "Always")')
def _():
    return first(need("android/src/com/pitchstar/app/MainActivity.java", r'" PitchStarApp/1"'),
                 need("android/src/com/pitchstar/app/MainActivity.java", r'HOST = "appassets\.androidplatform\.net"'),
                 need("android/src/com/pitchstar/app/MainActivity.java", r"shouldOverrideUrlLoading"),
                 need("app/app.js", r"!navigator\.userAgent\.includes\('PitchStarApp'\)"),
                 need("tools/build_apk.py", r'for d in \(DRIVE, DRIVE\.parent / "APKs"\)'),
                 need("tools/build_apk.py", r'"-0", "song"'))


@check("every publish stamps a build id; publish and APK build run these checks first")
def _():
    return first(need("publish.ps1", r"psg-v\$build"), need("publish.ps1", r"regress\.py"),
                 need("tools/build_apk.py", r"regress\.py"),
                 need("app/sw.js", r"const VERSION = 'psg-v\d{12}'"))


@check("offline cache lists every game file the page loads")
def _():
    sw = text("app/sw.js")
    used = set(re.findall(r"from '\./([\w.]+)\?v=", text("app/app.js"))) | {"app.js", "style.css", "index.html"}
    missing = sorted(f for f in used if f"'{f}'" not in sw)
    return f"app/sw.js FILES lacks {missing}" if missing else None


@check("private things stay out of the public repo: rule files, .claude, song packs, audio, lyric text")
def _():
    ig = text(".gitignore").split()
    lack = [x for x in ("songs/", "*.song", "*.apk", ".claude/", "CLAUDE.md", "ChatRules.md", "Agents.md") if x not in ig]
    if lack:
        return f".gitignore lacks {lack}"
    git = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    r = subprocess.run([git, "-C", str(ROOT), "ls-files"], capture_output=True, text=True)
    if r.returncode:
        return f"git ls-files failed: {r.stderr.strip()[:200]}"
    bad = [f for f in r.stdout.splitlines() if re.search(
        r"(?i)(^|/)(CLAUDE|ChatRules|Agents)\.md$|^\.claude/|\.(song|mp3|wav|m4a|apk|keystore)$|lyrics_(answers|onscreen)\.json$|help-needed|\.edits\.", f)]
    return f"tracked by git but private: {bad}" if bad else None


# ---------- 2. tool tests (temp folder, made-up pack) ----------
def fake_pack(path, **extra):
    meta = {"title": "Regress Test", "duration": 60.0, "range": [60, 71],
            "notes": [{"t": 5 * i + 1, "d": 1, "p": 60 + i} for i in range(12)],
            "lyrics": [{"t": 0, "text": "a"}, {"t": 20, "text": "b"}, {"t": 40, "text": "c"}], **extra}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("song.json", json.dumps(meta))
        z.writestr("backing.mp3", b"BACKING-" * 500)
        z.writestr("vocals.mp3", b"VOCALS--" * 500)
    return meta


def read_meta(path):
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read("song.json")), z.read("backing.mp3"), z.read("vocals.mp3")


def run_merge(drive, tools):
    env = dict(os.environ, PSG_SONGS=str(drive), PSG_TOOLS=str(tools), PYTHONIOENCODING="utf-8")
    keep = (ROOT / "tools" / "merge_edits.log")
    old = keep.read_bytes() if keep.exists() else None
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "merge_edits.py")], capture_output=True, text=True, env=env, encoding="utf-8")
    if old is not None:  # the real merge report is not ours to overwrite
        keep.write_bytes(old)
    elif keep.exists():
        keep.unlink()
    return r


@check("merge of a start / end edit keeps the whole song and the audio untouched, and can be undone (2026-12-07)")
def _():
    with tempfile.TemporaryDirectory() as td:
        drive, tools = Path(td) / "PitchStar", Path(td) / "tools"
        (drive / "Songs").mkdir(parents=True)
        (drive / "PrepFiles").mkdir()
        tools.mkdir()
        pack = drive / "Songs" / "regress-test.song"
        m0 = fake_pack(pack)
        part = [n for n in m0["notes"] if 20 <= n["t"] < 40]
        ed = {"type": "pitchstar-edits", "version": 1, "song": "regress-test", "title": "Regress Test", "editedAt": 1000,
              "clipV": 2, "fullDuration": 60.0, "fullNotes": m0["notes"], "fullLyrics": m0["lyrics"], "notes": part,
              "start": 20, "end": 40, "lyrics": [m0["lyrics"][1]], "breaths": [22.5]}
        (drive / "PrepFiles" / "regress-test.edits.txt").write_text(json.dumps(ed), encoding="utf-8")
        r = run_merge(drive, tools)
        if r.returncode:
            return f"merge_edits.py failed: {(r.stderr or r.stdout).strip()[-400:]}"
        m, back, voc = read_meta(pack)
        got = [m.get("start"), m["duration"], m.get("fullDuration"), len(m["notes"]), len(m.get("fullNotes") or []), len(m.get("fullLyrics") or []), m.get("breaths")]
        if got != [20, 40, 60.0, 4, 12, 3, [22.5]]:
            return f"after the merge [start, end, full, notes, kept notes, kept lyrics, breaths] = {got}"
        if back != b"BACKING-" * 500 or voc != b"VOCALS--" * 500:
            return "the merge changed the audio"
        if not list((tools / "backup").glob("regress-test.*.song")):
            return "no backup of the pack was made"
        if not (drive / "PrepFiles" / "merged" / "regress-test.edits.txt").exists():
            return "the edit file was not filed under PrepFiles\\merged"
        # then: back to the whole song
        ed2 = {**ed, "editedAt": 2000, "notes": m0["notes"], "lyrics": m0["lyrics"]}
        for k in ("start", "end", "fullNotes", "fullLyrics"):
            ed2.pop(k)
        (drive / "PrepFiles" / "regress-test.edits.txt").write_text(json.dumps(ed2), encoding="utf-8")
        r = run_merge(drive, tools)
        if r.returncode:
            return f"second merge failed: {(r.stderr or r.stdout).strip()[-400:]}"
        m, back, _ = read_meta(pack)
        got = [m.get("start"), m["duration"], len(m["notes"]), "fullNotes" in m, len(m["lyrics"])]
        return None if got == [None, 60.0, 12, False, 3] and back == b"BACKING-" * 500 else f"whole song again gave [start, end, notes, has kept notes, lyrics] = {got}"


@check("merge of edited notes replaces the notes, keeps typed lyrics, never merges the same edit twice")
def _():
    with tempfile.TemporaryDirectory() as td:
        drive, tools = Path(td) / "PitchStar", Path(td) / "tools"
        (drive / "Songs").mkdir(parents=True)
        (drive / "PrepFiles").mkdir()
        tools.mkdir()
        pack = drive / "Songs" / "regress-test.song"
        m0 = fake_pack(pack, lyricsCheck={"source": "manual"})
        ed = {"type": "pitchstar-edits", "song": "regress-test", "title": "Regress Test", "editedAt": 1000,
              "notes": m0["notes"][:5], "name": "My Name", "group": "Folder"}
        f = drive / "PrepFiles" / "regress-test.edits.txt"
        f.write_text("\ufeff" + json.dumps(ed), encoding="utf-8")  # with a BOM, as a Windows tool saves it
        r = run_merge(drive, tools)
        if r.returncode:
            return f"merge_edits.py failed: {(r.stderr or r.stdout).strip()[-400:]}"
        m, _, _ = read_meta(pack)
        got = [len(m["notes"]), m.get("edited"), m.get("name"), m.get("group"), len(m["lyrics"]), m.get("editsMerged")]
        if got != [5, True, "My Name", "Folder", 3, 1000]:
            return f"[notes, edited, name, folder, lyrics, merged stamp] = {got}"
        f.write_text(json.dumps({**ed, "notes": m0["notes"][:2]}), encoding="utf-8")  # same editedAt: must be skipped
        r = run_merge(drive, tools)
        m, _, _ = read_meta(pack)
        return None if len(m["notes"]) == 5 and "already merged" in r.stdout else "an edit file already merged was merged again"


@check("PC trim shifts notes, lyrics and breathe markers so the song begins at 0")
def _():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        from trim_song import trim_pack
    except Exception as e:  # prep's libraries missing: wrong python
        return f"cannot import trim_song ({e}); run with the PitchScoreGameTools venv python"
    meta = {"duration": 60.0, "notes": [{"t": 5 * i + 1, "d": 1, "p": 60 + i} for i in range(12)],
            "lyrics": [{"t": 0, "text": "a"}, {"t": 20, "text": "b"}, {"t": 40, "text": "c"}], "breaths": [3, 22.5, 50]}
    m, _ = trim_pack(meta, {}, 20, 40)
    got = [m["duration"], [n["t"] for n in m["notes"]], m["breaths"], [l["t"] for l in m["lyrics"]], m.get("trimmedStart")]
    want = [20, [1, 6, 11, 16], [2.5], [0], 20]
    return None if got == want else f"got {got}, want {want}"


# ---------- 3. game tests in a headless browser ----------
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@check("game logic tests (app\\selftest.js) pass in the real game page")
def _():
    exe = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                            r"C:\Program Files\Google\Chrome\Application\chrome.exe") if Path(p).exists()), None)
    if not exe:
        return "no Edge or Chrome found to run the game tests"
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
            url = f"http://127.0.0.1:{srv.server_address[1]}/app/?sim=1&selftest=1&v={int(time.time())}"
            r = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={prof}",
                                "--virtual-time-budget=15000", "--dump-dom", url], capture_output=True, timeout=90)
            dom = r.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return "the headless browser did not finish in 90 s"
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="selftestOut"[^>]*>(.*?)</pre>', dom, re.S)
    if not m:
        t = re.search(r"<title>(.*?)</title>", dom, re.S)
        return f"the game tests did not run (page title: {t.group(1) if t else 'none'}; {len(dom)} bytes of page)"
    res = json.loads(html.unescape(m.group(1)))
    _.detail = [f"{'ok  ' if x['ok'] else 'FAIL'}  {x['name']}{'' if x['ok'] else ': ' + x['info']}" for x in res]
    bad = [x for x in res if not x["ok"]]
    if len(res) < 20:
        return f"only {len(res)} game tests ran; tests were removed?"
    return "; ".join(f"{x['name']}: {x['info']}" for x in bad) if bad else None


def main():
    if "--list" in sys.argv:
        for what, _fn in CHECKS:
            print("-", what)
        return 0
    out, fails = [f"regress {time.strftime('%Y-%m-%d %H:%M')}"], 0
    for what, fn in CHECKS:
        try:
            problem = fn()
        except Exception as e:  # a check that cannot run is a failure, never a skip
            problem = f"check crashed: {type(e).__name__}: {e}"
        fails += bool(problem)
        out.append(f"{'FAIL' if problem else 'ok  '}  {what}" + (f"\n        -> {problem}" if problem else ""))
        out += [f"          {d}" for d in getattr(fn, "detail", [])]
    out.append(f"\n{'FAILED: ' + str(fails) + ' of ' if fails else 'ALL PASS: '}{len(CHECKS)} checks")
    LOG.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out).encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"), flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
