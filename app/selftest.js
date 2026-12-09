// Logic tests for the game, run only with ?selftest in the URL (tools\regress.py opens that page in a
// headless browser before every publish and APK build). Each test pins down something the user asked
// for or a bug that was fixed, so a later change cannot quietly undo it. Add a test here in the same
// turn as the fix. h = the hooks app.js hands over.
export function run(h) {
  const out = [];
  const t = (name, fn) => {
    try { const r = fn() ?? true; out.push({ name, ok: r === true, info: r === true ? '' : String(r) }); } // a problem is a string
    catch (e) { out.push({ name, ok: false, info: 'threw: ' + e.message }); }
  };
  const eq = (got, want, what) => (JSON.stringify(got) === JSON.stringify(want) ? null : `${what}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
  const all = (...r) => r.find(x => x) || true;
  const song = () => ({
    duration: 60,
    notes: Array.from({ length: 12 }, (_, i) => ({ t: 5 * i + 1, d: 1, p: 60 + i })), // t = 1, 6, ... 56
    lyrics: [{ t: 0, text: 'a' }, { t: 20, text: 'b' }, { t: 40, text: 'c' }],
  });
  const session = (notes, breaths) => {
    h.setS({ notes, ni: 0, ji: 0, stats: null, meta: { breaths }, mode: 'song', pops: [] });
    h.resetStats();
    return h.getS();
  };
  const diff = h.settings.difficulty;
  h.settings.difficulty = 'normal';

  // Movable start / end (2026-12-07: "dynamic so I can move it wherever I want ... it seems to cut out the rest")
  t('clip: setting a start and end deletes nothing', () => {
    const m = h.applyClip(song(), 20, 40);
    return all(eq(m.notes.map(n => n.t), [21, 26, 31, 36], 'playing notes'), eq(m.fullNotes.length, 12, 'kept notes'),
      eq([m.start, m.duration, m.fullDuration], [20, 40, 60], 'start/end/full'), eq(m.fullLyrics.length, 3, 'kept lyrics'));
  });
  t('clip: the start can move earlier again, the end later', () => {
    const m = h.applyClip(h.applyClip(song(), 20, 40), 5, 50);
    return all(eq(m.notes.length, 9, 'playing notes'), eq([m.start, m.duration], [5, 50], 'start/end'), eq(m.fullNotes.length, 12, 'kept notes'));
  });
  t('clip: whole song gives every note back once', () => {
    const m = h.applyClip(h.applyClip(h.applyClip(song(), 20, 40), 5, 50), 0, 60);
    return all(eq(m.notes.length, 12, 'notes'), eq(new Set(m.notes.map(n => n.t)).size, 12, 'different notes'),
      eq([m.start, m.duration, m.fullNotes, m.fullLyrics], [undefined, 60, undefined, undefined], 'cleared'), eq(m.lyrics.length, 3, 'lyrics'));
  });
  t('clip: a note edited inside the part survives moving the ends', () => {
    const m = h.applyClip(song(), 20, 40);
    m.notes[0] = { ...m.notes[0], p: 99 };
    const w = h.applyClip(m, 0, 60);
    return all(eq(w.notes.length, 12, 'notes'), eq(w.notes.find(n => n.t === 21).p, 99, 'edited pitch'));
  });
  t('clip: a note cut short by the end gets its length back', () => {
    const s = song(); s.notes[4] = { t: 21, d: 6, p: 64 }; // runs to 27
    const m = h.applyClip(s, 0, 25);
    const cut = m.notes.find(n => n.t === 21).d;
    return all(eq(cut, 4, 'shortened'), eq(h.applyClip(m, 0, 60).notes.find(n => n.t === 21).d, 6, 'restored'));
  });

  // Breathe markers (2026-11-29: "make the scoring not critical near breathe markers")
  t('breathe: silence or a miss near a marker costs nothing', () => {
    const S = session([{ t: 10, d: 2, p: 60 }], [11]);
    h.scoreFrame(11.1, null); h.scoreFrame(11.2, 65);
    return eq(S.stats[0].tot, 0, 'frames counted');
  });
  t('breathe: a good frame near a marker still counts', () => {
    const S = session([{ t: 10, d: 2, p: 60 }], [11]);
    h.scoreFrame(11.1, 60);
    return eq([S.stats[0].tot, S.stats[0].hit], [1, 1], 'tot/hit');
  });
  t('breathe: away from a marker silence counts as before', () => {
    const S = session([{ t: 10, d: 2, p: 60 }], [11]);
    h.scoreFrame(11.6, null);
    return eq(S.stats[0].tot, 1, 'frames counted');
  });

  // Quick notes (2026-11-23: "if the pitch level passes through the marker it at least counts ... no points if it misses")
  t('quick note: touching the target earns at least 60%', () => {
    const S = session([{ t: 10, d: 0.3, p: 60 }]);
    h.scoreFrame(10.1, 60); h.scoreFrame(10.12, 65); h.scoreFrame(10.14, 65); h.scoreFrame(10.16, 65);
    return eq(h.noteScore(S.stats[0]), 0.6, 'score');
  });
  t('quick note: sliding through the target earns at least 40%', () => {
    const S = session([{ t: 10, d: 0.3, p: 60 }]);
    h.scoreFrame(10.1, 63); h.scoreFrame(10.12, 58);
    return eq(h.noteScore(S.stats[0]), 0.4, 'score');
  });
  t('quick note: missing it entirely earns 0', () => {
    const S = session([{ t: 10, d: 0.3, p: 60 }]);
    h.scoreFrame(10.1, 65); h.scoreFrame(10.12, 65);
    return eq(h.noteScore(S.stats[0]), 0, 'score');
  });
  t('long note: no quick-note bonus', () => {
    const S = session([{ t: 10, d: 1, p: 60 }]);
    h.scoreFrame(10.1, 60); h.scoreFrame(10.12, 65); h.scoreFrame(10.14, 65); h.scoreFrame(10.16, 65);
    return eq(h.noteScore(S.stats[0]), 0.25, 'score');
  });

  // Scoring ignores octaves (2026-11-24), and the tolerance steps
  t('scoring ignores octaves', () => all(eq(h.foldCents(72, 60), 0, 'octave up'), eq(h.foldCents(36, 60), 0, 'two down'), eq(h.foldCents(48.5, 60), 50, 'half a semitone')));
  t('tolerance: Easy 100, Normal 60, Hard 40 cents', () => eq(h.TOL, { easy: 100, normal: 60, hard: 40 }, 'TOL'));
  t('half credit up to twice the tolerance', () => {
    const S = session([{ t: 10, d: 1, p: 60 }]);
    h.scoreFrame(10.1, 61); // 100 cents: outside 60, inside 120
    return eq(S.stats[0].hit, 0.5, 'hit');
  });

  // Lyrics gate (2026-11-23: "lets bump the lyrics accuracy check to >95%")
  t('lyrics: exactly 95% does not ship, above does', () => {
    const at = { lyrics: [{ t: 0, text: 'a' }], lyricsCheck: { source: 'x', agree: 0.95, coverage: 0.99 } };
    const over = { lyrics: [{ t: 0, text: 'a' }], lyricsCheck: { source: 'x', agree: 0.96, coverage: 0.96 } };
    return all(eq(h.dropUnverified(at), true, 'at 95% removed'), eq(at.lyrics.length, 0, 'lyrics left'), eq(h.dropUnverified(over), false, 'over 95% kept'));
  });
  t('lyrics: lines the user typed are never removed', () => {
    const m = { lyrics: [{ t: 0, text: 'a' }], lyricsCheck: { source: 'manual' } };
    return all(eq(h.dropUnverified(m), false, 'kept'), eq(m.lyrics.length, 1, 'lines'));
  });
  t('lyrics: a copy with no check record loses its lyrics', () => {
    const m = { lyrics: [{ t: 0, text: 'a' }] };
    return all(eq(h.dropUnverified(m), true, 'removed'), eq(m.lyrics.length, 0, 'lines'));
  });

  // Controls on the page
  const el = id => document.getElementById(id);
  const rng = id => [el(id)?.min, el(id)?.max, el(id)?.step];
  t('speed slider: 10 to 100% in steps of 5', () => eq(rng('speedSel'), ['10', '100', '5'], 'speedSel'));
  t('mic delay slider goes to 1000 ms', () => eq(rng('setLatency').slice(0, 2), ['0', '1000'], 'setLatency'));
  t('buttons exist: breathe, start/end, practice here, I-sing octave', () =>
    eq(['edBreath', 'btnClip', 'clipStart', 'clipEnd', 'clipAll', 'clipDone', 'btnPracticeHere', 'voiceOct', 'importInput'].filter(i => !el(i)), [], 'missing'));
  t('notes view lets a sideways swipe through (touch-action pan-y)', () => eq(getComputedStyle(document.querySelector('canvas')).touchAction, 'pan-y', 'touch-action'));
  t('short song name: "Artist - Title" shows the title', () => eq(h.autoName({ title: 'Some Artist - My Song | Official Video', meta: {} }), 'My Song', 'name'));

  h.setS(null);
  h.settings.difficulty = diff;
  const bad = out.filter(r => !r.ok).length;
  const pre = document.createElement('pre');
  pre.id = 'selftestOut'; pre.hidden = true;
  pre.textContent = JSON.stringify(out);
  document.body.appendChild(pre);
  document.title = `SELFTEST ${bad ? 'FAIL' : 'PASS'} ${out.length - bad}/${out.length}`;
  return out;
}
