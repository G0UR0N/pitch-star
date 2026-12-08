"""Put lyrics the user typed into a pack, trusted as the user's own (lyricsCheck.source = manual), timed
against the singing as well as the heard words allow (untimed lines get spread by the app).
For songs whose singing the speech recognizer can't make out, so no text can pass the 95% gate
(user, 2026-11-29, Prince Ali Aladdin Jr.: kids' ensemble; they typed the words into a help file).
Input: the song's entry in PrepFiles\\lyrics_onscreen.json ({text, who, spoken} per line).
Usage: lyrics_user.py <file.song>      (backup in PitchScoreGameTools\\backup)"""
import json
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prep"))
import prep  # noqa: E402

path = Path(sys.argv[1])
with zipfile.ZipFile(path) as z:
    meta = json.loads(z.read("song.json"))
    parts = {n: z.read(n) for n in z.namelist() if n != "song.json"}
user = json.loads(prep.ONSCREEN.read_text(encoding="utf-8-sig")).get(meta["title"])
if not user:
    sys.exit(f"no lines for {meta['title']!r} in {prep.ONSCREEN}")
with tempfile.TemporaryDirectory() as td:
    mp3 = Path(td) / "vocals.mp3"
    mp3.write_bytes(parts["vocals.mp3"])
    segs = prep.transcribe(mp3, meta.get("notes"))
_, agree = prep.align_lyrics(segs, [l["text"] for l in user])  # only for the match figure
# Every typed line goes in, in order (align_lyrics drops and repeats lines when the hearing is poor).
# Timing: an in-order word alignment (Needleman-Wunsch) of all typed words against all heard words;
# a line starts at its first word that lines up with a heard word. Lines with none get spread evenly
# between their timed neighbours.
norm = lambda w: "".join(ch for ch in w.lower() if ch.isalnum())
heard = [(norm(w["w"] if "w" in w else w.get("word", "")), w["t"]) for s in segs for w in s["words"]]
heard = [h for h in heard if h[0]]
typed = [(k, norm(w)) for k, l in enumerate(user) for w in l["text"].split() if norm(w)]


def sim(a, b):
    if a == b:
        return 2
    if len(a) > 2 and len(b) > 2 and (a[:3] == b[:3] or a[-3:] == b[-3:]):
        return 1
    return -1


n, m, GAP = len(typed), len(heard), -0.6
S = [[0.0] * (m + 1) for _ in range(n + 1)]
for i in range(1, n + 1):
    S[i][0] = i * GAP
for j in range(1, m + 1):
    S[0][j] = j * GAP
for i in range(1, n + 1):
    for j in range(1, m + 1):
        S[i][j] = max(S[i - 1][j - 1] + sim(typed[i - 1][1], heard[j - 1][0]), S[i - 1][j] + GAP, S[i][j - 1] + GAP)
start = {}
i, j = n, m
while i and j:
    if S[i][j] == S[i - 1][j - 1] + sim(typed[i - 1][1], heard[j - 1][0]):
        if sim(typed[i - 1][1], heard[j - 1][0]) > 0:
            start[typed[i - 1][0]] = heard[j - 1][1]  # walking back: ends on the line's first match
        i, j = i - 1, j - 1
    elif S[i][j] == S[i - 1][j] + GAP:
        i -= 1
    else:
        j -= 1
ts = [start.get(k) for k in range(len(user))]
known = [k for k, t in enumerate(ts) if t is not None]
for k in range(len(user)):
    if ts[k] is None:
        a = max((x for x in known if x < k), default=None)
        b = min((x for x in known if x > k), default=None)
        if a is not None and b is not None:
            ts[k] = ts[a] + (ts[b] - ts[a]) * (k - a) / (b - a)
        elif a is not None:
            ts[k] = ts[a] + 2.0 * (k - a)
        elif b is not None:
            ts[k] = max(0.0, ts[b] - 2.0 * (b - k))
lines = []
for k, (p, t) in enumerate(zip(user, ts)):
    l = {"t": round(t, 2) if t is not None else None, "text": p["text"], "i": k}
    if p.get("who"):
        l["who"] = p["who"]
    if p.get("spoken"):
        l["spoken"] = True
    lines.append(l)
for a, b in zip(lines, lines[1:]):  # keep the order strictly rising
    if a["t"] is not None and b["t"] is not None and b["t"] <= a["t"]:
        b["t"] = round(a["t"] + 0.3, 2)
timed = len(known)
backup = prep.TOOLS / "backup" / f"{path.stem}.{time.strftime('%Y%m%d-%H%M')}.song"
backup.parent.mkdir(exist_ok=True)
shutil.copy2(path, backup)
meta.update(lyrics=lines, lyricsCheck={"source": "manual", "agree": round(agree, 2)}, lyricsTried=True)
# notes the user edited are theirs: never removed (2026-11-29, an exported pack with edits came back)
kept, spoken = (meta["notes"], 0) if meta.get("edited") else prep.drop_spoken(meta["notes"], lines)
if spoken:
    meta.update(notes=kept, phrases=prep.to_phrases(kept))
tmp = path.with_suffix(".tmp")
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
    z.writestr("song.json", json.dumps(meta, separators=(",", ":")))
    for n, data in parts.items():
        z.writestr(n, data)
tmp.replace(path)
print(f"{path.name}: {len(lines)} of {len(user)} lines in, {timed} timed from the singing, "
      f"{spoken} spoken-line notes removed, heard-word match {agree:.0%} (backup {backup.name})")
