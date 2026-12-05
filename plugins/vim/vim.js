// Vim keys for Falkon, injected into every page in an isolated world (see __init__.py).
// The page never sees a key we handle; text fields get their keys (insert mode).
// Browser actions (tabs, history, clipboard, search) go to the plugin through Falkon's web channel.
(() => {
if (window.__falkonVim) return;
window.__falkonVim = true;
window.__falkonVimNone = () => flash('not found');  // from the plugin's find

// Keymap: key sequence -> command, one key per command.
const KEYS = {
  j: 'scroll-down', k: 'scroll-up', h: 'scroll-left', l: 'scroll-right',
  d: 'half-down', u: 'half-up', gg: 'top', G: 'bottom',
  H: 'back', L: 'forward', r: 'reload', R: 'reload-hard',
  J: 'tab-prev', K: 'tab-next', g0: 'tab-first', 'g$': 'tab-last',
  x: 'tab-close', X: 'tab-restore', o: 'open', O: 'open-tab',
  '<': 'tab-left', '>': 'tab-right', yt: 'tab-duplicate', '?': 'help',
  f: 'hint', F: 'hint-tab', yf: 'hint-yank',
  yy: 'yank-url', p: 'paste', P: 'paste-tab',
  '/': 'find', n: 'find-next', N: 'find-prev', gi: 'focus-input', i: 'insert',
  gm: 'mpv', gM: 'hint-mpv',
  zi: 'zoom-in', zo: 'zoom-out', z0: 'zoom-reset',
  za: 'stack-toggle', zM: 'stack-close-all', zR: 'stack-open-all', zs: 'stack-next',  // Tab stacks plugin
};
const HINT_CHARS = 'asdfghjklqweruiopzxcvnm';
const STEP = %STEP%;           // px per j/k tap (plugin settings)
const HOLD_SPEED = %HOLD% / 1000;  // px per ms while j/k is held (settings: px/s)

// Browser actions go to the plugin through Falkon's web channel, which only this isolated
// world has (window.external.extra.vim); it comes up a moment after the page starts.
let bridge = null;
const queued = [];
const connect = () => {
  bridge = (window.external && window.external.extra && window.external.extra.vim) || null;
  if (bridge) queued.splice(0).forEach(([c, a]) => bridge.run(c, a));
};
document.addEventListener('_falkon_external_created', connect);
connect();
const send = (c, a = '') => bridge ? bridge.run(c, a) : queued.push([c, a]);

// --- overlay (badge, hints, find box) in a shadow root, styled by the Noctalia palette ---
let root = null;
function ui() {
  if (root) return root;
  const host = document.createElement('falkon-vim');
  host.style.cssText = 'all: initial; position: fixed; inset: 0; pointer-events: none; z-index: 2147483647;';
  root = host.attachShadow({mode: 'closed'});
  root.innerHTML = `<style>
    :host { --surface: #1d1a16; --fg: #e8e2d4; --primary: #d4a94a; --outline: #4a4438; }
    /*COLORS*/
    #badge { position: fixed; right: 14px; bottom: 12px; padding: 3px 10px; border-radius: 4px;
             font: 12px/1.6 "Exocet Blizzard OT", sans-serif; letter-spacing: .15em; color: var(--fg);
             background: color-mix(in srgb, var(--surface) 82%, transparent); border: 1px solid var(--outline);
             backdrop-filter: blur(8px); display: none; }
    #badge input { all: unset; width: 18em; color: var(--fg); pointer-events: auto; letter-spacing: normal; }
    .hint { position: fixed; padding: 0 4px; border-radius: 4px; font: bold 11px/1.5 monospace;
            text-transform: uppercase; color: var(--surface); background: var(--primary);
            box-shadow: 0 1px 3px #0008; }
    #help { position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%); max-height: 80vh; overflow: auto;
            padding: 14px 20px; border-radius: 8px; color: var(--fg); font: 12px/1.7 sans-serif;
            background: color-mix(in srgb, var(--surface) 88%, transparent); border: 1px solid var(--outline);
            backdrop-filter: blur(12px); columns: 3 14em; column-gap: 28px; pointer-events: auto; }
    #help div { break-inside: avoid; white-space: nowrap; }
    #help kbd { display: inline-block; min-width: 5.5em; color: var(--primary); font: bold 12px/1.7 monospace; }
    .hint b { color: color-mix(in srgb, var(--surface) 45%, var(--primary)); font-weight: bold; }
  </style><div id="layer"></div><div id="badge"></div>`;
  (document.documentElement || document).appendChild(host);
  return root;
}
function help(show) {
  const old = ui().getElementById('help');
  if (old) old.remove();
  if (!show) return;
  const byCmd = {};
  for (const [k, c] of Object.entries(KEYS)) (byCmd[c] = byCmd[c] || []).push(k);
  const box = document.createElement('div');
  box.id = 'help';
  for (const [c, keys] of Object.entries(byCmd)) {
    const row = box.appendChild(document.createElement('div'));
    row.appendChild(document.createElement('kbd')).textContent = keys.join(' ');
    row.append(c.replace(/-/g, ' '));
  }
  ui().appendChild(box);
}
function badge(text) {
  const b = ui().getElementById('badge');
  b.textContent = text || '';
  b.style.display = text ? 'block' : 'none';
}
// a short note; it clears only itself (not the find box or INSERT shown meanwhile)
function flash(text) {
  badge(text);
  setTimeout(() => { if (ui().getElementById('badge').textContent === text) setMode(mode); }, 1200);
}

// --- modes ---
let mode = 'normal', pending = '', count = '', timer = null, hints = null, lastFind = '';
const deepActive = () => {
  let el = document.activeElement;
  while (el && el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
  return el;
};
const TEXT_INPUTS = /^(text|search|email|url|tel|password|number|date|datetime-local|month|week|time)$/;
function editable(el) {
  if (!el) return false;
  if (el.isContentEditable) return true;
  if (el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') return true;
  return el.tagName === 'INPUT' && TEXT_INPUTS.test(el.type || 'text');
}
function setMode(m) {
  mode = m;
  badge(m === 'insert' ? 'INSERT' : m === 'hints' ? 'HINTS' : '');
}

// --- scrolling: which box to scroll, as Vimium's scroller.js chooses it ---
// The box you last clicked in (« activated »); else the page if it scrolls; else the largest
// visible box that really scrolls. From there, walk up to the first box that can move this way.
let activated = null;
window.addEventListener('click', e => { activated = e.composedPath()[0]; }, true);
const pageBox = () => document.scrollingElement || document.body || document.documentElement;
function moves(el, axis, sign) {  // try a 1 px scroll and back, as Vimium's doesScroll
  const prop = axis === 'y' ? 'scrollTop' : 'scrollLeft', before = el[prop];
  el[prop] = before + sign;
  const moved = el[prop] !== before;
  el[prop] = before;
  return moved;
}
function scrollable(el, axis, sign) {
  if (!(el instanceof Element)) return false;
  const st = getComputedStyle(el);
  if (st.display === 'none' || /hidden|collapse/.test(st.visibility)) return false;
  if (el !== pageBox() && st[axis === 'y' ? 'overflowY' : 'overflowX'] === 'hidden') return false;
  return moves(el, axis, sign) || moves(el, axis, -sign);
}
function area(el) {
  const r = el.getBoundingClientRect();
  return Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) *
         Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
}
function firstScrollable(el, axis, sign) {  // largest visible children first
  const kids = [...el.children].map(c => [c, area(c)]).filter(([, a]) => a > 0).sort((x, y) => y[1] - x[1]);
  for (const [c] of kids) if (scrollable(c, axis, sign)) return c;
  for (const [c] of kids) { const f = firstScrollable(c, axis, sign); if (f) return f; }
  return null;
}
function scroller(axis = 'y', sign = 1) {
  const page = pageBox();
  if (activated && (!activated.isConnected || area(activated instanceof Element ? activated : page) === 0)) activated = null;
  let el = activated ||
    (scrollable(page, axis, sign) ? page : firstScrollable(document.body || page, axis, sign)) || page;
  while (el && el !== page && !scrollable(el, axis, sign))
    el = el.parentElement || (el.getRootNode() && el.getRootNode().host) || page;
  return el || page;
}
// Smooth scrolling: a target moves (one step per tap, a steady speed while the key is held;
// OS key repeats are ignored) and each frame the view covers a fixed share of the way to it,
// so it starts at once and slows down softly, as native smooth scrolling does.
const TAU = 45;  // ms the view takes to cover ~63% of the way to the target
let anim = null, held = null;
const prop = axis => axis === 'y' ? 'scrollTop' : 'scrollLeft';
const limit = (el, axis) => axis === 'y' ? el.scrollHeight - el.clientHeight : el.scrollWidth - el.clientWidth;
function scroll(top, left, code = null) {
  const axis = top ? 'y' : 'x', px = top || left;
  const el = scroller(axis, Math.sign(px) || 1);
  if (!anim || anim.el !== el || anim.axis !== axis) {
    if (!anim) requestAnimationFrame(tick);
    const at = el[prop(axis)];
    anim = {el, axis, pos: at, target: at, set: at, dir: 0, last: null};
  }
  anim.target = Math.min(limit(el, axis), Math.max(0, anim.target + px));
  anim.dir = Math.sign(px);
  held = code;
}
function tick(t) {
  const a = anim;
  if (!a) return;
  const dt = a.last === null ? 16 : Math.min(Math.max(t - a.last, 0), 50);
  a.last = t;
  const p = prop(a.axis), now = a.el[p];
  if (Math.abs(now - a.set) > 1) { a.pos += now - a.set; a.target += now - a.set; }  // wheel or page moved it
  if (held && a.dir) a.target += a.dir * HOLD_SPEED * dt;
  a.target = Math.min(limit(a.el, a.axis), Math.max(0, a.target));
  a.pos += (a.target - a.pos) * (1 - Math.exp(-dt / TAU));
  if (Math.abs(a.target - a.pos) < 1.5) a.pos = a.target;  // no 1 px crawl at the end
  const dpr = devicePixelRatio || 1, to = Math.round(a.pos * dpr) / dpr;  // whole device pixels
  a.el.scrollTo(a.axis === 'y' ? {top: to, behavior: 'instant'} : {left: to, behavior: 'instant'});
  a.set = a.el[p];
  if (a.pos !== a.target || held) requestAnimationFrame(tick); else anim = null;
}
function scrollTo(top) {
  const el = scroller('y', top > 0 ? 1 : -1);
  scroll(top - el.scrollTop || (top ? 1 : -1), 0);
  if (anim) anim.target = Math.min(limit(anim.el, 'y'), Math.max(0, top));  // exact, even mid-glide
}

// --- hints ---
const CLICKABLE = 'a[href], button, input:not([type=hidden]), select, textarea, summary, label[for], ' +
  '[role=button], [role=link], [role=tab], [role=checkbox], [role=menuitem], [role=option], ' +
  '[onclick], [contenteditable=""], [contenteditable=true], [tabindex]:not([tabindex="-1"])';
function visible(el) {
  const r = el.getClientRects()[0];
  if (!r || r.width < 2 || r.height < 2 || r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) return null;
  const x = Math.min(Math.max(r.left + 2, 0), innerWidth - 1), y = Math.min(Math.max(r.top + r.height / 2, 0), innerHeight - 1);
  const hit = document.elementFromPoint(x, y);
  return hit && (hit === el || el.contains(hit) || hit.contains(el)) ? r : null;
}
function labels(n) {
  const k = HINT_CHARS.length;
  let len = 1;
  while (k ** len < n) len++;
  return Array.from({length: n}, (_, i) => {
    let s = '';
    for (let j = 0, v = i; j < len; j++, v = Math.floor(v / k)) s = HINT_CHARS[v % k] + s;
    return s;
  });
}
function showHints(action) {
  const found = [];
  for (const el of document.querySelectorAll(CLICKABLE)) {
    const r = visible(el);
    if (r) found.push({el, r});
  }
  if (!found.length) { flash('no hints'); return; }
  const layer = ui().getElementById('layer');
  layer.innerHTML = '';
  const names = labels(found.length);
  hints = {action, typed: '', items: found.map((h, i) => {
    const d = document.createElement('div');
    d.className = 'hint';
    d.style.left = Math.max(h.r.left, 0) + 'px';
    d.style.top = Math.max(h.r.top, 0) + 'px';
    layer.appendChild(d);
    return {...h, name: names[i], div: d};
  })};
  drawHints();
  setMode('hints');
}
function drawHints() {
  for (const h of hints.items) {
    const on = h.name.startsWith(hints.typed);
    h.div.style.display = on ? 'block' : 'none';
    if (on) h.div.innerHTML = `<b>${hints.typed}</b>${h.name.slice(hints.typed.length)}`;
  }
}
function clearHints() {
  hints = null;
  if (root) root.getElementById('layer').innerHTML = '';
  setMode('normal');
}
function hintKey(key) {
  if (key === 'Escape') return clearHints();
  if (key === 'Backspace') { hints.typed = hints.typed.slice(0, -1); return drawHints(); }
  if (!HINT_CHARS.includes(key)) return;
  hints.typed += key;
  const left = hints.items.filter(h => h.name.startsWith(hints.typed));
  if (left.length === 1 && left[0].name === hints.typed) {
    const {el} = left[0], action = hints.action;
    clearHints();
    activate(el, action);
  } else if (!left.length) clearHints();
  else drawHints();
}
function activate(el, action) {
  const href = el.closest('a[href]') && el.closest('a[href]').href;
  if (action === 'hint-yank') return href && send('yank', href);
  if (action === 'hint-tab' && href) return send('open-url-tab', href);
  if (action === 'hint-mpv') return href && (pauseAll(document), send('mpv', href));
  if (editable(el)) { engaged = el; el.focus(); return; }
  el.focus({preventScroll: true});
  el.click();
}

// --- find (search box in the badge; the plugin highlights through Falkon) ---
function startFind() {
  setMode('find');  // first: setMode writes the badge, which would wipe the box
  const b = ui().getElementById('badge');
  b.innerHTML = '/ <input>';
  b.style.display = 'block';
  const input = b.querySelector('input');
  input.value = lastFind;
  input.focus();
  input.select();
  input.addEventListener('blur', () => { if (mode === 'find') setMode('normal'); });  // Enter, Esc or a click away
  input.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.key === 'Enter') { lastFind = input.value; send('find', lastFind); }
    if (e.key === 'Escape') send('find', '');
    if (e.key === 'Enter' || e.key === 'Escape') input.blur();
  });
}

// Every player of the page, also inside players' shadow roots and same-site frames.
function pauseAll(root) {
  root.querySelectorAll('*').forEach(el => {
    if (el instanceof HTMLMediaElement) el.pause();
    if (el.shadowRoot) pauseAll(el.shadowRoot);
    if (el.tagName === 'IFRAME') try { pauseAll(el.contentDocument); } catch (e) {}
  });
}

// --- commands ---
function run(cmd, n, code) {
  switch (cmd) {
    case 'scroll-down': return scroll(STEP * n, 0, code);
    case 'scroll-up': return scroll(-STEP * n, 0, code);
    case 'scroll-left': return scroll(0, -STEP * n, code);
    case 'scroll-right': return scroll(0, STEP * n, code);
    case 'half-down': return scroll(innerHeight / 2 * n, 0);
    case 'half-up': return scroll(-innerHeight / 2 * n, 0);
    case 'top': return scrollTo(0);
    case 'bottom': return scrollTo(scroller('y', 1).scrollHeight);
    case 'hint': case 'hint-tab': case 'hint-yank': case 'hint-mpv': return showHints(cmd);
    case 'find': return startFind();
    case 'find-next': case 'find-prev': return lastFind && send(cmd, lastFind);
    case 'insert': return setMode('insert');
    case 'focus-input': {
      const el = [...document.querySelectorAll('input, textarea, [contenteditable=""], [contenteditable=true]')]
        .find(e => editable(e) && visible(e));
      if (el) { engaged = el; el.focus(); }
      return;
    }
    case 'yank-url': return send('yank', location.href);
    case 'mpv':  // the page's own player stops: mpv takes over
      pauseAll(document);
      return send('mpv', location.href);
    case 'help': return help(!ui().getElementById('help'));
    default: for (let i = 0; i < (cmd.startsWith('tab-') && !/close|duplicate/.test(cmd) ? n : 1); i++) send(cmd);
  }
}

// A field counts as « typing » only when you chose it: a click, Tab, a hint or gi. A page that
// focuses its search box on load does not steal j/k (qutebrowser does the same).
let engaged = null, tabbed = false;
window.addEventListener('mousedown', e => { engaged = e.composedPath()[0]; }, true);
window.addEventListener('focusin', e => { if (tabbed) engaged = e.composedPath()[0]; tabbed = false; }, true);
function typing() {
  const a = deepActive();
  if (!editable(a) || !engaged) return false;
  return engaged === a || (engaged.nodeType === 1 && (a.contains(engaged) || engaged.contains(a)));
}

const prefixes = new Set(Object.keys(KEYS).flatMap(k => [...k].map((_, i) => k.slice(0, i)).filter(Boolean)));
const keyName = e => e.key;  // a, G, $, Escape, Backspace...

const eaten = new Set();  // keys whose keydown we took: their keyup is ours too
// held keys end when the page loses the keyboard: their keyup goes elsewhere
window.addEventListener('blur', () => { held = null; });
document.addEventListener('visibilitychange', () => { held = null; });
window.addEventListener('keyup', e => {
  if (!e.isTrusted) return;  // keys the page made up are not the user's
  if (held === e.code) held = null;  // stop gliding
  if (eaten.delete(e.code)) { e.preventDefault(); e.stopImmediatePropagation(); }
}, true);
window.addEventListener('keydown', e => {
  if (!e.isTrusted) return;  // a page faking 'x' must not close the tab you are on
  if (e.isComposing || e.altKey || e.metaKey || e.ctrlKey) return;  // browser shortcuts pass
  const key = keyName(e);
  const stop = () => { e.preventDefault(); e.stopImmediatePropagation(); eaten.add(e.code); };
  if (mode === 'find') return;
  if (mode === 'hints') { stop(); return hintKey(key); }
  if (mode === 'insert') {
    if (key === 'Escape') { stop(); const a = deepActive(); if (a && a.blur) a.blur(); setMode('normal'); }
    return;
  }
  if (typing()) {  // typing in a field: Esc leaves it, the rest is the page's
    if (key === 'Escape') { stop(); engaged = null; deepActive().blur(); }
    return;
  }
  if (key === 'Tab') { tabbed = true; return; }
  if (e.repeat && held === e.code) { stop(); return; }  // held j/k: the glide runs on its own
  if (key === 'Escape') { pending = ''; count = ''; badge(''); help(false); if (lastFind) send('find', ''); return; }
  if (/^[1-9]$/.test(key) || (count && key === '0' && !pending)) { count += key; stop(); badge(count); return; }
  if (key.length !== 1) return;
  const seq = pending + key;
  clearTimeout(timer);
  if (KEYS[seq]) {
    stop();
    const n = Math.max(parseInt(count || '1', 10), 1);
    pending = ''; count = ''; badge('');
    run(KEYS[seq], n, e.code);
  } else if (prefixes.has(seq)) {
    stop();
    pending = seq; badge(count + seq);
    timer = setTimeout(() => { pending = ''; count = ''; badge(''); }, 1200);
  } else {
    pending = ''; count = ''; badge('');
  }
}, true);
window.addEventListener('scroll', () => { if (hints) clearHints(); }, true);
})();
