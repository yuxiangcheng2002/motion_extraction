// motion_extraction web UI. The preview is computed here, in the browser, with the same formula
// as the renderer: out = 128 + contrast * (now - gain * then), per channel (abs: contrast * |...|).
// Video: while playing, recent frames are kept in a ring buffer (up to RING_SECONDS) and each new
// frame is compared with the buffered frame one delay earlier; while paused or scrubbing, a second
// hidden <video> seeks to the reference time. Image sequences: the server plans which photo is
// each frame's reference (timestamps, tolerance) and serves 960 px previews; alignment shifts come
// from the server's align(). Render runs the full-quality job on the server.

const token = document.querySelector('meta[name=token]').content;
const $ = id => document.getElementById(id);
const RING_SECONDS = 6, PREVIEW_WIDTH = 960;

async function api(path, body) {
  const init = body === undefined ? { headers: { 'X-Token': token } }
    : { method: 'POST', headers: { 'X-Token': token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const response = await fetch(path, init);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}
const withToken = url => url + (url.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(token);

// ---- state -------------------------------------------------------------------------------------------
const state = { src: null, ref: 'delay', mode: 'signed', contrast: 0.5, comparing: false, lastCur: null, lastOut: null };
const view = $('view'), viewCtx = view.getContext('2d');
const work = document.createElement('canvas'), workCtx = work.getContext('2d', { willReadFrequently: true });
let W = 960, H = 540;

function setSize(w, h) {
  W = Math.min(PREVIEW_WIDTH, w); H = Math.max(2, Math.round(h * W / w));
  view.width = work.width = W; view.height = work.height = H;
  $('well').style.aspectRatio = `${w} / ${h}`;
}

function note(text, error = false) { $('note').textContent = text || ''; $('note').classList.toggle('error', error); }

// ---- delays ------------------------------------------------------------------------------------------
const UNITS = { ms: 0.001, s: 1, sec: 1, m: 60, min: 60, h: 3600, d: 86400, w: 604800, y: 31557600 };
function parseDelay(text) {
  const m = /^\s*(\d+(?:\.\d+)?)\s*(f|ms|s|sec|m|min|h|d|w|y)?\s*$/.exec(text || '');
  if (!m || Number(m[1]) <= 0) return null;
  return m[2] === 'f' ? { frames: Number(m[1]) } : { seconds: Number(m[1]) * UNITS[m[2] || 's'] };
}
const delaySeconds = d => (d.frames != null ? d.frames / (state.src?.fps || 30) : d.seconds);
function channelDelays() {
  if (state.ref === 'delay') { const d = parseDelay($('delay').value); return d && [d, d, d]; }
  if (state.ref === 'delays') { const ds = ['delayR', 'delayG', 'delayB'].map(id => parseDelay($(id).value)); return ds.every(Boolean) ? ds : null; }
  return null;
}
function fixedSeconds() {
  const text = $('fixed').value.trim();
  if (/^\d+f?$/.test(text)) return Number(text.replace('f', '')) / (state.src?.fps || 30);
  const d = parseDelay(text); return d ? delaySeconds(d) : null;
}

// Delay slider (video): logarithmic, one frame to ten seconds.
function sliderToDelay(v) {
  const fps = state.src?.fps || 30, lo = 1 / fps, s = lo * (10 / lo) ** (v / 1000);
  const frames = Math.round(s * fps);
  return frames <= 6 ? `${Math.max(1, frames)}f` : `${s < 1 ? s.toFixed(2) : s.toFixed(1)}s`;
}
function delayToSlider(text) {
  const d = parseDelay(text); if (!d) return null;
  const fps = state.src?.fps || 30, lo = 1 / fps;
  return Math.max(0, Math.min(1000, 1000 * Math.log(delaySeconds(d) / lo) / Math.log(10 / lo)));
}
// Contrast slider: logarithmic, 0.1 to 4.
const sliderToContrast = v => 0.1 * 40 ** (v / 1000);
const contrastToSlider = c => 1000 * Math.log(c / 0.1) / Math.log(40);

function showChips() {
  const video = state.src?.kind === 'video';
  const chips = video ? [['1 frame', '1f'], ['0.2 s', '0.2s'], ['0.5 s', '0.5s'], ['1 s', '1s'], ['3 s', '3s']]
    : [['Previous photo', '1f'], ['1 hour', '1h'], ['1 day', '1d'], ['1 week', '1w'], ['1 year', '1y']];
  $('delayChips').replaceChildren(...chips.map(([label, value]) => {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'raised'; b.textContent = label;
    b.addEventListener('click', () => { $('delay').value = value; syncDelaySlider(); changed(true); });
    return b;
  }));
  $('delaySlider').hidden = !video;
  $('delayHint').textContent = video ? 'Units: f (frames), ms, s. Longer delays show slower change.'
    : 'Units: f (photos), m, h, d, w, y. Each photo is compared with the photo nearest that much earlier.';
}
function syncDelaySlider() { const v = delayToSlider($('delay').value); if (v != null) $('delaySlider').value = v; }

// ---- the effect --------------------------------------------------------------------------------------
function gains(cur, ref) {
  const sum = [0, 0, 0, 0, 0, 0];
  for (let i = 0; i < cur.length; i += 64) for (let c = 0; c < 3; c++) { sum[c] += cur[i + c]; sum[c + 3] += ref[i + c]; }
  return [0, 1, 2].map(c => Math.min(2, Math.max(0.5, sum[c] / Math.max(1, sum[c + 3]))));
}
function overlay(cur, refs) {
  const out = viewCtx.createImageData(W, H), o = out.data, mode = state.mode, k = state.contrast, n = W * H * 4;
  const normalize = $('normalize').checked;
  for (let c = 0; c < 3; c++) {
    const ref = refs[c];
    if (!ref) { const v = mode === 'signed' ? 128 : 0; for (let i = c; i < n; i += 4) o[i] = v; continue; }
    const r = ref.data, g = normalize ? (ref.gain ??= gains(cur, r))[c] : 1, dx = ref.dx | 0, dy = ref.dy | 0;
    if (!dx && !dy) {
      if (mode === 'signed') for (let i = c; i < n; i += 4) o[i] = 128 + k * (cur[i] - g * r[i]);
      else for (let i = c; i < n; i += 4) o[i] = k * Math.abs(cur[i] - g * r[i]);
    } else {
      for (let y = 0; y < H; y++) {
        const ry = Math.min(H - 1, Math.max(0, y + dy));
        for (let x = 0; x < W; x++) {
          const i = (y * W + x) * 4 + c, j = (ry * W + Math.min(W - 1, Math.max(0, x + dx))) * 4 + c, v = cur[i] - g * r[j];
          o[i] = mode === 'signed' ? 128 + k * v : k * Math.abs(v);
        }
      }
    }
  }
  for (let i = 3; i < n; i += 4) o[i] = 255;
  return out;
}
function draw(cur, refs) {
  state.lastCur = cur; state.lastRefs = refs;
  state.lastOut = overlay(cur, refs);
  paint();
}
function paint() {
  if (state.comparing && state.lastCur) viewCtx.putImageData(new ImageData(new Uint8ClampedArray(state.lastCur), W, H), 0, 0);
  else if (state.lastOut) viewCtx.putImageData(state.lastOut, 0, 0);
}
function redraw() { if (state.lastCur && state.lastRefs) { state.lastRefs.forEach(r => r && delete r.gain); draw(state.lastCur, state.lastRefs); } }
function grab(source) { workCtx.drawImage(source, 0, 0, W, H); return workCtx.getImageData(0, 0, W, H).data; }

// ---- video -------------------------------------------------------------------------------------------
const video = $('video'), refVideo = $('refVideo');
let ring = [], refCache = new Map(), refQueue = Promise.resolve(), generation = 0;

function seekRef(t) {
  const key = t.toFixed(4);
  if (refCache.has(key)) return Promise.resolve(refCache.get(key));
  refQueue = refQueue.then(() => new Promise(resolve => {
    const done = () => { refVideo.removeEventListener('seeked', done); const data = grab(refVideo); refCache.set(key, data); if (refCache.size > 16) refCache.delete(refCache.keys().next().value); resolve(data); };
    refVideo.addEventListener('seeked', done); refVideo.currentTime = t;
  }));
  return refQueue;
}
function refTimes(t) {
  // Seconds of each channel's reference, or null where it would fall before the start.
  if (state.ref === 'fixed') { const f = fixedSeconds(); return f == null ? null : [f, f, f]; }
  const ds = channelDelays(); if (!ds) return null;
  return ds.map(d => { const s = t - delaySeconds(d); return s < -1e-6 ? null : s; });
}
async function renderPaused() {
  if (state.src?.kind !== 'video' || !video.videoWidth) return;
  const gen = ++generation, t = video.currentTime, fps = state.src.fps, cur = grab(video);
  const times = refTimes(t);
  if (!times) { note('Enter a delay such as 1s or 12f.', true); return; }
  const refs = [];
  for (const s of times) refs.push(s == null ? null : { data: await seekRef(s + 0.1 / fps) });
  if (gen !== generation) return;
  draw(cur, refs);
  note(times.some(s => s == null) ? 'The reference would fall before the start of the video: move later.' : '');
}
function onVideoFrame(now, meta) {
  video.requestVideoFrameCallback(onVideoFrame);
  if (state.src?.kind !== 'video') return;
  updateClock();
  if (video.paused) return;
  const t = meta.mediaTime, fps = state.src.fps, cur = grab(video);
  ring = ring.filter(f => f.t < t - 1e-4 && f.t > t - RING_SECONDS - 0.2);
  ring.push({ t, data: cur });
  const times = refTimes(t);
  if (!times) return;
  let waiting = false;
  const refs = times.map(s => {
    if (s == null) return null;
    if (state.ref === 'fixed') { const key = (s + 0.1 / fps).toFixed(4); if (refCache.has(key)) return { data: refCache.get(key) }; seekRef(s + 0.1 / fps); waiting = true; return null; }
    let best = null; for (const f of ring) if (!best || Math.abs(f.t - s) < Math.abs(best.t - s)) best = f;
    if (best && Math.abs(best.t - s) <= 0.6 / fps) return { data: best.data };
    waiting = true; return null;
  });
  draw(cur, refs);
  const longest = Math.max(...times.map((s, i) => (s == null ? 0 : t - s)));
  note(longest > RING_SECONDS && state.ref !== 'fixed' ? `Delays over ${RING_SECONDS} s preview only while paused.` : waiting ? 'Collecting the delay…' : '');
}
video.requestVideoFrameCallback?.(onVideoFrame);
video.addEventListener('seeked', () => { ring = []; renderPaused(); });
video.addEventListener('pause', () => { setPlaying(false); renderPaused(); });
video.addEventListener('play', () => setPlaying(true));
video.addEventListener('ended', () => setPlaying(false));
video.addEventListener('error', () => note(`This browser cannot decode ${state.src?.name || 'this file'}, so there is no preview. Render still works.`, true));

// ---- image sequences ---------------------------------------------------------------------------------
const seq = { frames: [], i: 0, cache: new Map(), pairs: new Map(), playing: false, timer: 0 };
function loadStill(name) {
  if (seq.cache.has(name)) return seq.cache.get(name);
  const promise = new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      if (!seq.sized) { setSize(img.naturalWidth, img.naturalHeight); seq.sized = true; }
      resolve(grab(img));
    };
    img.onerror = () => reject(new Error(`could not load ${name}`));
    img.src = withToken('/api/still?' + new URLSearchParams({ input: state.src.input, name, w: PREVIEW_WIDTH }));
  });
  seq.cache.set(name, promise);
  promise.catch(() => seq.cache.delete(name));
  while (seq.cache.size > 80) seq.cache.delete(seq.cache.keys().next().value);
  return promise;
}
async function renderStill() {
  const f = seq.frames[seq.i]; if (!f) return;
  const gen = ++generation;
  try {
    const cur = await loadStill(f.name);
    const refs = await Promise.all(f.refs.map(async name => {
      if (!name) return null;
      const ref = { data: await loadStill(name) };
      if ($('align').checked) {
        const key = `${f.name}|${name}`;
        if (!seq.pairs.has(key)) seq.pairs.set(key, api('/api/pair?' + new URLSearchParams({ input: state.src.input, frame: f.name, ref: name, w: PREVIEW_WIDTH })));
        Object.assign(ref, await seq.pairs.get(key));
      }
      return ref;
    }));
    if (gen !== generation) return;
    draw(cur, refs);
    const names = [...new Set(f.refs.filter(Boolean))];
    note(names.length ? `${f.name} vs ${names.join(', ')}` : `${f.name}: no reference`);
  } catch (e) { if (gen === generation) note(e.message, true); }
  updateClock();
  for (let k = 1; k <= 4; k++) { const next = seq.frames[seq.i + k]; if (next) [next.name, ...next.refs].filter(Boolean).forEach(n => loadStill(n).catch(() => {})); }
}
async function playStills() {
  while (seq.playing && seq.i < seq.frames.length - 1) {
    const started = performance.now();
    seq.i++; await renderStill();
    const fps = Math.min(24, Number($('fps').value) || 12);
    await new Promise(r => setTimeout(r, Math.max(0, 1000 / fps - (performance.now() - started))));
  }
  setPlaying(false);
}
let planTimer = 0;
function replan() {
  clearTimeout(planTimer);
  planTimer = setTimeout(async () => {
    const keep = seq.frames[seq.i]?.name, p = params();
    try {
      const plan = await api('/api/plan', p);
      seq.frames = plan.frames;
      const at = seq.frames.findIndex(f => f.name === keep);
      seq.i = at >= 0 ? at : Math.min(seq.i, Math.max(0, seq.frames.length - 1));
      $('scrub').max = String(Math.max(0, seq.frames.length - 1));
      if (!seq.frames.length) { note(`No photo has a reference within ${plan.tolerance_s} s (${plan.missing} without one). Try another delay or keep frames without a reference.`, true); return; }
      if (plan.missing) note(`${plan.missing} of ${plan.targets} photos have no reference and are skipped.`);
      renderStill();
    } catch (e) { note(e.message, true); }
    updateCommand();
  }, 250);
}

// ---- transport ---------------------------------------------------------------------------------------
function setPlaying(on) {
  $('play').textContent = on ? '❚❚' : '▶'; $('play').setAttribute('aria-label', on ? 'Pause' : 'Play');
}
function fmt(t) { const m = Math.floor(t / 60), s = t - 60 * m; return `${m}:${s.toFixed(2).padStart(5, '0')}`; }
function updateClock() {
  if (state.src?.kind === 'video') {
    $('clock').textContent = fmt(video.currentTime);
    if (document.activeElement !== $('scrub')) $('scrub').value = String(Math.round(1000 * video.currentTime / (video.duration || 1)));
  } else if (state.src) {
    const f = seq.frames[seq.i];
    $('clock').textContent = f ? `${f.label.slice(5, 16)} · ${seq.i + 1}/${seq.frames.length}` : '—';
    if (document.activeElement !== $('scrub')) $('scrub').value = String(seq.i);
  }
}
$('play').addEventListener('click', () => {
  if (state.src?.kind === 'video') { if (video.paused) { ring = []; video.play(); } else video.pause(); }
  else if (state.src) { seq.playing = !seq.playing; setPlaying(seq.playing); if (seq.playing) { if (seq.i >= seq.frames.length - 1) seq.i = 0; playStills(); } }
});
$('scrub').addEventListener('input', () => {
  if (state.src?.kind === 'video') video.currentTime = Number($('scrub').value) / 1000 * (video.duration || 0);
  else if (state.src) { seq.i = Number($('scrub').value); renderStill(); }
});
for (const target of [$('compare'), view]) {
  target.addEventListener('pointerdown', () => { state.comparing = true; paint(); });
}
addEventListener('pointerup', () => { if (state.comparing) { state.comparing = false; paint(); } });
addEventListener('keydown', e => {
  if (e.target.closest('input, select, textarea, dialog') || !state.src) return;
  if (e.key === ' ') { e.preventDefault(); $('play').click(); }
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault(); const step = e.key === 'ArrowRight' ? 1 : -1;
    if (state.src.kind === 'video') { video.pause(); video.currentTime = Math.max(0, video.currentTime + step / state.src.fps); }
    else { seq.i = Math.min(seq.frames.length - 1, Math.max(0, seq.i + step)); renderStill(); }
  }
});

// ---- settings ----------------------------------------------------------------------------------------
function changed(planNeeded = false) {
  updateCommand();
  if (!state.src) return;
  if (state.src.kind === 'video') { if (video.paused) { refCache = new Map(); renderPaused(); } }
  else if (planNeeded) replan(); else redraw();
}
document.querySelectorAll('[data-ref]').forEach(b => b.addEventListener('click', () => {
  state.ref = b.dataset.ref;
  document.querySelectorAll('[data-ref]').forEach(x => x.setAttribute('aria-checked', String(x === b)));
  document.querySelectorAll('[data-show]').forEach(x => { x.hidden = x.dataset.show !== state.ref; });
  changed(true);
}));
document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => {
  state.mode = b.dataset.mode;
  document.querySelectorAll('[data-mode]').forEach(x => x.setAttribute('aria-checked', String(x === b)));
  setContrast(state.mode === 'signed' ? 0.5 : 3);   // the renderer's defaults for each mode
  changed();
}));
function setContrast(c) { state.contrast = c; $('contrast').value = String(contrastToSlider(c)); $('contrastOut').value = c.toFixed(2); }
$('contrast').addEventListener('input', () => { state.contrast = sliderToContrast(Number($('contrast').value)); $('contrastOut').value = state.contrast.toFixed(2); changed(); });
$('delaySlider').addEventListener('input', () => { $('delay').value = sliderToDelay(Number($('delaySlider').value)); changed(true); });
for (const id of ['delay', 'delayR', 'delayG', 'delayB', 'fixed']) $(id).addEventListener('input', () => { if (id === 'delay') syncDelaySlider(); changed(true); });
for (const id of ['from', 'to', 'keepMissing']) $(id).addEventListener('change', () => changed(true));
$('align').addEventListener('change', () => changed(state.src?.kind === 'images'));
$('normalize').addEventListener('change', () => changed());
for (const id of ['out', 'width', 'crf', 'start', 'duration', 'audio', 'fps']) $(id).addEventListener('input', updateCommand);
$('fixHere').addEventListener('click', () => {
  if (state.src?.kind === 'video') $('fixed').value = `${video.currentTime.toFixed(3)}s`;
  else { const f = seq.frames[seq.i]; if (f) $('fixed').value = f.label.length > 12 ? f.label : `${f.index}f`; }
  changed(true);
});

function params() {
  const p = { input: state.src?.input, mode: state.mode, contrast: Number(state.contrast.toFixed(3)),
    align: $('align').checked, normalize: $('normalize').checked, out: $('out').value.trim() || undefined,
    width: $('width').value || undefined, crf: Number($('crf').value) };
  if (state.ref === 'delay') p.delay = $('delay').value.trim();
  if (state.ref === 'delays') p.delays = ['delayR', 'delayG', 'delayB'].map(id => $(id).value.trim());
  if (state.ref === 'fixed') p.fixed = $('fixed').value.trim();
  if (state.src?.kind === 'video') Object.assign(p, { start: $('start').value.trim() || undefined, duration: $('duration').value.trim() || undefined, no_audio: !$('audio').checked });
  else Object.assign(p, { from: $('from').value.trim() || undefined, to: $('to').value.trim() || undefined, fps: $('fps').value.trim() || undefined, keep_missing: $('keepMissing').checked });
  return p;
}
const FLAG = { out: '-o', delay: '--delay', delays: '--delays', fixed: '--fixed', mode: '--mode', contrast: '--contrast', align: '--align', normalize: '--normalize',
  start: '--start', duration: '--duration', no_audio: '--no-audio', from: '--from', to: '--to', fps: '--fps', keep_missing: '--keep-missing', width: '--width', crf: '--crf' };
const quote = s => (/^[\w@%+=:,./-]+$/.test(s) ? s : `'${String(s).replace(/'/g, `'\\''`)}'`);
function updateCommand() {
  if (!state.src) { $('command').textContent = ''; return; }
  const p = params(), parts = ['motion_extraction', quote(p.input)];
  const defaults = { mode: 'signed', crf: 18, contrast: state.mode === 'signed' ? 0.5 : 3, fps: '24' };
  const auto = state.src.kind !== 'video';
  for (const [key, value] of Object.entries(p)) {
    if (key === 'input' || value === undefined || value === '' || value === false || defaults[key] === value) continue;
    if ((key === 'align' || key === 'normalize') && value === auto) continue;
    if (value === true && (key === 'no_audio' || key === 'keep_missing')) { parts.push(FLAG[key]); continue; }
    const v = key === 'delays' ? value.join(',') : typeof value === 'boolean' ? (value ? 'on' : 'off') : String(value);
    parts.push(FLAG[key], quote(v));
  }
  $('command').textContent = parts.join(' ');
}
$('copyCommand').addEventListener('click', async () => { await navigator.clipboard.writeText($('command').textContent); $('copyCommand').textContent = 'Copied'; setTimeout(() => { $('copyCommand').textContent = 'Copy command'; }, 1200); });

// ---- render ------------------------------------------------------------------------------------------
let job = null;
$('render').addEventListener('click', async () => {
  if (job) { await api(`/api/jobs/${job}/cancel`, {}); return; }
  $('result').textContent = '';
  try {
    job = (await api('/api/render', params())).job;
    $('renderLabel').textContent = 'Starting… (click to cancel)';
    poll();
  } catch (e) { $('result').textContent = e.message; }
});
async function poll() {
  const j = await api(`/api/jobs/${job}`);
  if (j.state === 'running') {
    const f = j.total ? j.done / j.total : 0;
    $('renderFill').style.width = `${(100 * f).toFixed(1)}%`;
    $('renderLabel').textContent = j.total ? `Rendering ${Math.round(100 * f)}% · click to cancel` : `Rendering ${j.done} frames · click to cancel`;
    setTimeout(poll, 400); return;
  }
  job = null; $('renderFill').style.width = '0'; $('renderLabel').textContent = 'Render';
  if (j.state === 'done') {
    const r = j.result, link = document.createElement('a');
    link.href = r.url ? withToken(r.url) : '#'; link.target = '_blank'; link.rel = 'noopener'; link.textContent = r.output;
    const count = r.frames_written != null ? `${r.frames_written} frames` : 'one frame';
    $('result').replaceChildren('Saved ', link, ` · ${count} · ${r.elapsed_s} s`);
  } else $('result').textContent = j.state === 'cancelled' ? 'Cancelled.' : `Render failed: ${j.error}`;
}

// ---- opening a source --------------------------------------------------------------------------------
async function openSource(input) {
  note('Opening…');
  try {
    const src = await api('/api/open', { input });
    state.src = src; $('source').value = src.input;
    document.body.classList.add('has-source');
    $('transport').hidden = false; $('rangeGroup').hidden = false; $('render').disabled = false;
    document.querySelectorAll('[data-kind]').forEach(x => { x.hidden = x.dataset.kind !== src.kind; });
    $('out').value = src.default_out;
    $('align').checked = $('normalize').checked = src.kind === 'images';   // the renderer's "auto"
    showChips();
    state.lastCur = state.lastOut = null; viewCtx.clearRect(0, 0, view.width, view.height);
    seq.playing = false; setPlaying(false); generation++;
    if (src.kind === 'video') {
      $('delay').value = '1s'; syncDelaySlider();
      setSize(src.width, src.height); ring = []; refCache = new Map();
      video.src = refVideo.src = withToken(src.url);
      $('scrub').max = '1000';
      video.addEventListener('loadeddata', () => { video.currentTime = Math.min(src.duration / 2, 1.5); }, { once: true });
      note(src.playable ? '' : `${src.name}: this browser may not decode it; the preview may stay empty, but Render works.`);
    } else {
      video.removeAttribute('src'); refVideo.removeAttribute('src');
      $('delay').value = '1f';
      seq.frames = []; seq.i = 0; seq.cache = new Map(); seq.pairs = new Map(); seq.sized = false;
      note(`${src.count} photos, ${src.first} to ${src.last}${src.timed ? '' : ' (no timestamps: frame delays only)'}`);
      replan();
    }
    updateCommand();
  } catch (e) { note(e.message, true); }
}
$('sourceForm').addEventListener('submit', e => { e.preventDefault(); if ($('source').value.trim()) openSource($('source').value.trim()); });

// ---- file browser ------------------------------------------------------------------------------------
const dialog = $('browser');
async function browseTo(path) {
  try {
    const listing = await api('/api/browse' + (path ? '?' + new URLSearchParams({ path }) : ''));
    dialog.dataset.path = listing.path; dialog.dataset.parent = listing.parent || '';
    $('browserPath').textContent = listing.path;
    $('useFolder').hidden = !listing.images_here; $('useFolder').textContent = `Open this folder (${listing.images_here} photos)`;
    $('browserList').replaceChildren(...listing.entries.map(entry => {
      const li = document.createElement('li'), b = document.createElement('button');
      b.type = 'button';
      const meta = entry.kind === 'dir' ? (entry.images ? `${entry.images} photos` : '') : `${(entry.size / 1e6).toFixed(1)} MB`;
      b.innerHTML = `<span class="kind">${entry.kind === 'dir' ? '▸' : '▶'}</span><span></span><span class="meta"></span>`;
      b.children[1].textContent = entry.name; b.children[2].textContent = meta;
      b.addEventListener('click', () => { if (entry.kind === 'dir') browseTo(entry.path); else { dialog.close(); openSource(entry.path); } });
      li.append(b); return li;
    }));
    if (!listing.entries.length) $('browserList').innerHTML = '<li class="meta" style="padding:8px">No videos or folders here.</li>';
  } catch (e) { $('browserPath').textContent = e.message; }
}
function openBrowser() { dialog.showModal(); browseTo(dialog.dataset.path || ''); }
$('browseButton').addEventListener('click', openBrowser);
$('emptyBrowse').addEventListener('click', openBrowser);
$('upButton').addEventListener('click', () => dialog.dataset.parent && browseTo(dialog.dataset.parent));
$('homeButton').addEventListener('click', () => browseTo(''));
$('useFolder').addEventListener('click', () => { dialog.close(); openSource(dialog.dataset.path); });
$('mitDate').value = new Date(Date.now() - 864e5).toISOString().slice(0, 10);
$('mitDate').max = new Date().toISOString().slice(0, 10);
$('mitOpen').addEventListener('click', () => { dialog.close(); openSource(`mit:${$('mitCamera').value}:${$('mitDate').value}`); });

setContrast(0.5); showChips(); syncDelaySlider();
