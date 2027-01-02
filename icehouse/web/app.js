// The page draws what api.state() says and sends clicks to icehouse/api.py. It keeps no facts of its own.
{
const $ = (s) => document.querySelector(s);
const TABS = [['play', 'Play'], ['roster', 'Roster'], ['lines', 'Lines'], ['ratings', 'Ratings'], ['mods', 'Mods'], ['gfx', 'Graphics'], ['ctl', 'Controls'], ['multi', 'Multiplayer'], ['friends', 'Friends'], ['updates', 'About']];
const tabs = () => TABS.filter(([id]) => id !== 'friends' || F.on());        // Friends is there once the server says that CrossCreaseNet is open
let S = null, tab = 'play', menu = 0, shown = '', note = null, noteTimer = 0;
const esc = (x) => String(x ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ---- background: dot grids, plus marks, broken dashes and hatching, as on NHL 24's boot and versus screens
{
  let d = '<defs><pattern id="dots" width="12" height="12" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.1" fill="#fff"/></pattern><linearGradient id="ice" x1="0" x2="1"><stop offset="0" stop-color="#1FE3DF" stop-opacity="0"/><stop offset="1" stop-color="#1FE3DF" stop-opacity=".5"/></linearGradient></defs>';
  d += '<rect x="24" y="96" width="250" height="330" fill="url(#dots)" opacity=".13"/><rect x="1330" y="60" width="230" height="250" fill="url(#dots)" opacity=".12"/>';
  d += '<path d="M500 900 L1600 640 V900Z" fill="url(#ice)" opacity=".55"/><path d="M760 838 L1600 640" stroke="#C9FFFD" stroke-width="3" opacity=".4"/>';
  [[1010, 742, 230], [1180, 716, 420], [1090, 770, 150], [1300, 792, 300], [860, 806, 260], [1420, 752, 180], [0, 690, 190], [60, 716, 90], [0, 742, 270]].forEach(([x, y, w], i) => { d += `<rect x="${x}" y="${y}" width="${w}" height="${i % 2 ? 9 : 18}" fill="${i > 5 ? '#6B4BFF' : '#1FE3DF'}" opacity="${i % 3 ? .22 : .34}"/>`; });
  for (let i = 0; i < 10; i++) d += `<path d="M${1200 + (i % 5) * 36} ${54 + (i > 4) * 36}h8m-4-4v8" stroke="#fff" opacity=".4"/>`;
  for (let i = 0; i < 15; i++) d += `<path d="M${450 + i * 11} 48l9 12" stroke="#fff" stroke-width="2" opacity=".26"/>`;
  $('#deco').innerHTML = d;
}

// ---- keys: the engine's names for them (icehouse/controls.py)
const BUTTONS = [["cross", "Cross"], ["circle", "Circle"], ["square", "Square"], ["triangle", "Triangle"], ["l1", "L1"], ["r1", "R1"], ["l2", "L2"], ["r2", "R2"], ["l3", "L3"], ["r3", "R3"], ["options", "Options"], ["touchpad_center", "Touchpad"], ["axis_left_y_minus", "Left stick up"], ["axis_right_y_minus", "Right stick up"], ["axis_left_y_plus", "Left stick down"], ["axis_right_y_plus", "Right stick down"], ["axis_left_x_minus", "Left stick left"], ["axis_right_x_minus", "Right stick left"], ["axis_left_x_plus", "Left stick right"], ["axis_right_x_plus", "Right stick right"], ["pad_up", "D-pad up"], ["pad_down", "D-pad down"], ["pad_left", "D-pad left"], ["pad_right", "D-pad right"]];
const NAMED = { Enter: 'enter', Backspace: 'backspace', ' ': 'space', Tab: 'tab', CapsLock: 'capslock', ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', Delete: 'delete', Insert: 'insert', Home: 'home', End: 'end', PageUp: 'pgup', PageDown: 'pgdown',
  '`': 'grave', '-': 'minus', '=': 'equals', '[': 'lbracket', ']': 'rbracket', '\\': 'backslash', ';': 'semicolon', "'": 'apostrophe', ',': 'comma', '.': 'period', '/': 'slash' };
const BY_CODE = { ShiftLeft: 'lshift', ShiftRight: 'rshift', ControlLeft: 'lctrl', ControlRight: 'rctrl', AltLeft: 'lalt', AltRight: 'ralt', NumpadDecimal: 'kpperiod', NumpadDivide: 'kpslash', NumpadMultiply: 'kpasterisk', NumpadSubtract: 'kpminus', NumpadAdd: 'kpplus', NumpadEnter: 'kpenter' };
const SHOWN = { pgup: 'Page Up', pgdown: 'Page Down', capslock: 'Caps Lock', lshift: 'Left Shift', rshift: 'Right Shift', lctrl: 'Left Ctrl', rctrl: 'Right Ctrl', lalt: 'Left Alt', ralt: 'Right Alt', grave: '`', minus: '-', equals: '=', lbracket: '[', rbracket: ']', backslash: '\\', semicolon: ';', apostrophe: "'", comma: ',', period: '.', slash: '/', leftbutton: 'Left click', rightbutton: 'Right click', middlebutton: 'Middle click' };
const keyName = (k) => k.split(',').map((x) => SHOWN[x] || (/^kp/.test(x) ? 'Num ' + ({ kpperiod: '.', kpslash: '/', kpasterisk: '*', kpminus: '-', kpplus: '+', kpenter: 'Enter' }[x] || x.slice(2)) : x[0].toUpperCase() + x.slice(1))).join(' + ');
const engineKey = (e) => BY_CODE[e.code] || (/^Numpad\d$/.test(e.code) ? 'kp' + e.code.slice(6) : NAMED[e.key] || (/^([a-z0-9]|F\d+)$/i.test(e.key) ? e.key.toLowerCase() : null));
let waitKey = null, padName = '';
addEventListener('keydown', async (e) => {
  if (!waitKey) return;
  e.preventDefault(); e.stopImmediatePropagation();
  const button = waitKey, key = engineKey(e); waitKey = null;
  if (e.key === 'Escape') return draw(true);
  if (!key) { say('The game engine doesn\'t know this key. Pick another one.', true); return draw(true); }
  const r = await call('set_key', button, key); if (!r.error) say(`${BUTTONS.find((b) => b[0] === button)[1]} is on ${keyName(key)}`);
}, true);
addEventListener('blur', () => { if (waitKey) { waitKey = null; draw(true); } });
{ // L1 and R1 change the tab while the launcher is in front
  let down = [false, false];
  setInterval(() => {
    const pads = [...navigator.getGamepads()].filter((p) => p && p.connected && p.mapping === 'standard'), name = pads.length ? pads[0].id.replace(/\s*\(.*$/, '') : '';
    if (name !== padName) { padName = name; if (S) draw(true); }
    const now = [4, 5].map((b) => pads.some((p) => p.buttons[b]?.pressed)), hit = now.map((v, i) => v && !down[i]); down = now;
    if (!S || S.running || waitKey || !document.hasFocus() || !$('#modal').hidden || !(hit[0] || hit[1])) return;
    const list = tabs(), at = list.findIndex((t) => t[0] === tab); tab = list[(at + (hit[1] ? 1 : -1) + list.length) % list.length][0]; draw(true);
  }, 60);
}

// ---- words
const gb = (b) => `${(b / 1024 ** 3).toFixed(1)} GB`;
const size = (b) => b >= 1024 ** 3 ? gb(b) : `${Math.round(b / 1024 ** 2)} MB`;
const span = (s) => s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`;
const clock = (s) => `${s >= 3600 ? Math.floor(s / 3600) + ':' : ''}${String(Math.floor(s % 3600 / 60)).padStart(s >= 3600 ? 2 : 1, '0')}:${String(s % 60).padStart(2, '0')}`;
const when = (name) => {                                    // "2026-12-24 09.41.05 before restore.zip"
  const m = /^(\d+)-(\d+)-(\d+) (\d+)\.(\d+)\.(\d+)(.*)\.zip$/.exec(name); if (!m) return name;
  const d = new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5]), today = new Date().toDateString() === d.toDateString();
  return `${today ? 'Today' : d.toLocaleDateString('en', { month: 'long', day: 'numeric' })}, ${m[4]}:${m[5]}${m[7]}`;
};
const share = (j) => j.total ? Math.min(100, Math.floor(100 * j.done / j.total)) : null;

// ---- parts
const upscaleHint = (s, n) => s.upscale === 'dlss' ? 'NVIDIA scales the picture up; it costs some frame rate' : n.here ? "The game's 1080p picture, scaled up to a larger window" : `DLSS downloads NVIDIA's files the first time (${n.mb} MB)`;
const nvidiaFiles = (n, dis) => set('NVIDIA files', n.here ? 'In place, for DLSS and frame generation' : `${n.mb} MB from Puck Peak's server, or choose your own zip or DLL`,
  `<div class="row">${n.here ? '' : `<button class="btn s" data-nvidia="ours"${dis ? ' disabled' : ''}>Download</button>`}<button class="btn s" data-nvidia="pick"${dis ? ' disabled' : ''}>Choose my files</button></div>`);
const framesHint = (s, n) => n.scheduling === false ? 'Needs hardware-accelerated GPU scheduling: turn it on in Windows, Display, Graphics' : s.frames && S.pc.hz && s.cap * (s.frames + 1) > S.pc.hz + 5 ? `More than your ${S.pc.hz} Hz screen can show${s.cap * s.frames >= S.pc.hz ? ': less looks the same' : ''}`
  : s.frames ? 'Smoother, with a little more input delay. The FPS counter shows only the game\'s own frames' : 'NVIDIA adds frames between those of the game';
const dlss5 = (s, n, dis) => {
  const d = n.dlss5, j = S.job, file = !d.source ? `${d.mb} MB from Puck Peak's server, or choose your own nvngx_dlssnr.dll` : d.source === 'own' ? 'Your own file' : 'Our file, downloaded and checked';
  const swap = d.source === 'own' ? ['ours', 'Use ours'] : d.own ? ['own', 'Use my file'] : d.source ? null : ['ours', 'Download'];
  return set('DLSS 5 <i class="tag">Experimental</i>', !d.can ? 'Update the game engine on the About tab first' : s.dlss5 ? "NVIDIA's AI redraws the finished picture, menus and score too. Heavy on the graphics card"
    : d.source ? "NVIDIA's AI redraws the finished picture. Heavy on the graphics card" : `Turning it on downloads its file first (${d.mb} MB)`, tg('data-switch="dlss5"', s.dlss5, 'DLSS 5', dis || !d.can))
    + (d.can ? set('DLSS 5 file', file, `<div class="row">${swap ? `<button class="btn s" data-dlss5="${swap[0]}"${dis ? ' disabled' : ''}>${swap[1]}</button>` : ''}<button class="btn s" data-dlss5="pick"${dis ? ' disabled' : ''}>Choose my file</button></div>`) : '');
};
const seg = (name, opts, on, dis) => `<div class="seg" role="group">${opts.map(([v, t]) => `<button data-set="${name}" data-value="${v}" aria-pressed="${v === on}" class="${v === on ? 'on' : ''}"${dis ? ' disabled' : ''}>${t}</button>`).join('')}</div>`;
const set = (b, small, ctl) => `<div class="set"><div><b>${b}</b>${small ? `<small>${small}</small>` : ''}</div>${ctl}</div>`;
const tg = (attr, on, name, dis) => `<button class="tg${on ? ' on' : ''}" role="switch" aria-label="${name}" aria-checked="${!!on}" ${attr}${dis ? ' disabled' : ''}></button>`;
const pref = (name, b, small) => set(b, small, tg(`data-pref="${name}"`, S[name], b));
const held = () => S.running || !!S.job || S.tools.busy;
const lock = () => held() || !S.engine.installed;
const sw = (name, b, small) => !S.engine.settings || S.engine.lacks.includes(name) ? '' : set(b, small, tg(`data-switch="${name}"`, S.engine.settings[name], b, lock()));
const card = (t, r, body, cls = '') => `<section class="card ${cls}"><div class="head"><h2>${t}</h2>${r ? `<span class="r">${r}</span>` : ''}</div>${body}</section>`;
const kv = (a, b) => `<div class="kv"><span>${a}</span><b>${b}</b></div>`;
const act = (name, text, cls = 'btn', dis = false, value = '') => `<button class="${cls}" data-act="${name}" data-value="${esc(value)}"${dis ? ' disabled' : ''}>${text}</button>`;
const mark = (ok) => ok ? ' <span class="ok">✓</span>' : ' <span class="warn">!</span>';

const LANGS = [['en', 'English'], ['fr', 'Français'], ['de', 'Deutsch'], ['sv', 'Svenska'], ['fi', 'Suomi'], ['cs', 'Čeština'], ['ru', 'Русский']];
const DISPLAY = [['window', 'Window'], ['borderless', 'Borderless'], ['fullscreen', 'Full screen']];
const CAPS = [60, 90, 120, 144];
const SIZES = [['720p', '720p'], ['1080p', '1080p'], ['1440p', '1440p'], ['4K', '4K']];
const ready = () => S.game && S.game.ready;

const pcRows = () => (S.pc.gpu ? kv('Graphics card', esc(S.pc.gpu)) : '') + (S.pc.vram ? kv('Video memory', `${S.pc.vram} GB`) : '')
  + (S.pc.ram ? kv('Memory', `${S.pc.ram} GB${mark(S.pc.ram >= 15)}`) : '');

// What the person who runs the server says: is online play open now, and their message. Only where Play signs in by itself.
const onlineClosed = () => S.online.one && S.online.up && S.online.news?.open === false;
const news = () => {
  const o = S.online, n = o.news;
  if (!n || !o.one || o.off || !o.up || S.running) return '';
  return `<div class="notice${n.open ? ' good' : ''}"><span>${n.open ? 'Online play is open' : 'Online play is closed for now'}${n.text ? `: ${esc(n.text)}` : ''}</span></div>`;
};

const CHEL = [['ones_now', 'Unlock all arenas and players in Ones Now', 'You play Ones Now on this PC, so this needs no server'],
  ['chel_tutorials', 'Skip the World of CHEL tutorials', 'A profile you make with this on can stay marked as done'],
  ['hut_cpu', 'HUT Rivals and Champions against the computer', 'For tests with a server on this PC only. Two-player Rivals does not work while it is on']];
function chel() {
  const c = S.chel, list = CHEL.filter(([n]) => n in c.on);
  if (!list.length) return '';
  const out = list.filter(([n]) => c.out.includes(n)).map(([, b]) => b);
  return card(c.on.hut_cpu === undefined ? 'Ones Now and World of CHEL' : 'Ones Now, World of CHEL and HUT', 'Not tested yet', list.map(([n, b, small]) => set(b, small, tg(`data-pref="${n}"`, c.on[n], b, held() || !c.fits))).join('')
    + `<p class="pp${out.length ? ' err' : ''}">${!c.fits ? 'The engine you chose can\'t use these.' : out.length ? `Left out of the last start, because the engine or your mod changes the same place: ${out.join(', ')}.` : 'Works from the next time you start NHL 24. They should not affect Versus or Shootout, but nobody has tried that yet.'}</p>`);
}
const A = accountPart({ state: () => S, esc, set, call: (...a) => call(...a), say: (...a) => say(...a), draw: (x) => draw(x), tab: () => tab, box: (...a) => box(...a), closeBox: () => closeBox() });
const F = friendsPage({ state: () => S, tab: () => tab, esc, set, tg, card, say: (...a) => say(...a), draw: (x) => draw(x), box: (...a) => box(...a), closeBox: () => closeBox() });
const side = (name, team, ours) => `<b>${esc(name || (ours ? 'Hidden player' : team || 'A player'))}</b>${team && (name || ours) ? `<small>${esc(team)}</small>` : ''}`;
const RINK = '<svg class="rink" viewBox="0 0 100 42" aria-hidden="true"><rect x="1" y="1" width="98" height="40" rx="13"/><path d="M50 1v40" class="red"/><path d="M36 1v40M64 1v40" class="blue"/><path d="M9 4v34M91 4v34" class="red thin"/><circle cx="50" cy="21" r="6" class="blue thin"/></svg>';
const COUNTS = [['online', 'Online now'], ['players', 'Players'], ['games', 'Games'], ['goals', 'Goals']];
function onlineNow() {                      // the four numbers of our server; nothing at all when it has no live page
  const o = S.online, c = o.counts; if (!o.news?.live || !o.up || !c) return '';      // an older server has no numbers: then there is nothing to show
  return card('Currently online', 'On the Ice House server', `<div class="counts">${COUNTS.map(([k, label]) => `<div><b>${c[k].toLocaleString()}</b><small>${label}</small></div>`).join('')}</div>`);
}
function live() {                           // the matches that are played on the server now; score and clock only when it knows them
  const all = S.online.live; if (!all) return '';
  const when = (m) => [m.game, m.mode, m.period ? [m.period, m.clock].filter(Boolean).join(' ') : m.seconds < 60 ? 'just started' : `${Math.floor(m.seconds / 60)} min`].filter(Boolean).map(esc).join(' &middot; ');
  const one = (m) => { const ours = m.game === 'NHL 24'; return `<div class="lm"><div>${side(m.home, m.home_team, ours)}</div><div class="ls"><div class="ice">${RINK}<b>${m.score ? `${m.score[0]} : ${m.score[1]}` : 'vs'}</b></div><small><span class="lv">Live</span> ${when(m)}</small></div><div>${side(m.away, m.away_team, ours)}</div></div>`; };
  return card('Live matches', all.some((m) => m.game !== 'NHL 24') ? 'With matches from CrossCrease' : '', all.length ? all.map(one).join('') : '<p class="pp">No matches right now.</p>');
}
// The roster and the rules that the server gives everybody online. Nothing of it changes the player's own game.
function served() {
  const r = S.online.roster, o = r?.one; if (!o || !S.online.up) return '';
  const day = new Date(o.made + 'T12:00').toLocaleDateString([], { dateStyle: 'long' }), yes = (on, a, b) => on ? a : b;
  const body = set(`Ice House roster of ${esc(day)}`, 'Online the game takes this roster from the server by itself. Your own roster is back when you start the game again.', o.list ? `<button class="btn s" data-changes>Show the changes</button>` : '')
    + kv('For', esc(r.mod || 'NHL 24 without a mod')) + kv('Teams and lines', yes(o.lines, 'Updated', 'As in the game')) + kv('Ratings', yes(o.ratings, 'Weekly ratings', 'As in the game'))
    + kv('X-Factors', yes(o.xfactors, 'On', 'Off for everyone')) + (o.sticks ? kv('Sticks and skates', 'Real setups') : '');
  const rules = r.rules ? `<details class="rules"${rulesOpen ? ' open' : ''}><summary>Match rules</summary>${r.rules.list.map(([a, b]) => kv(esc(a), esc(b))).join('')}${r.rules.choose ? '<p class="pp">What both players pick in the game counts instead.</p>' : ''}</details>` : '';
  const take = o.list ? (r.taken ? set('Offline too', `The ratings of ${esc(new Date(r.taken + 'T12:00').toLocaleDateString([], { dateStyle: 'long' }))} are in your game. Put back the game's roster, on the Roster tab, takes them out.`, '')
    : set('Offline too', 'Puts these ratings into your own game. For teams and lines, press Update my game on the About tab afterwards.', `<button class="btn s" data-take${held() ? ' disabled' : ''}>Use offline too</button>`)) : '';
  return card('Online roster', 'The same for every player with your version', body + take + rules, 'served');
}
let seek = 0, rulesOpen = false;
addEventListener('toggle', (e) => { if (e.target.matches?.('.rules')) rulesOpen = e.target.open; }, true);
async function changes(find = '', most = 40) {
  const n = ++seek, r = await call('online_changes', find, most); if (r.error || n !== seek) return;
  if (!$('#chlist')) box('Changes in the online roster', '<p>Compared with the roster that comes with your version of the game.</p><div class="chfind"><input type="text" id="chfind" maxlength="40" placeholder="Player or team" aria-label="Find a player or team"></div><div class="scroll" id="chlist" tabindex="0"></div>', '');
  if (!$('#chlist')) return;
  $('#chlist').innerHTML = (r.players.map((p) => `<div class="set"><div><b>${esc(p.name)}</b> <span class="hint">${esc(p.team)}</span><small>${p.items.map(([w, a, b]) => `${esc(w)} ${a === '' ? '' : `${esc(a)} &rarr; `}<b>${esc(b) || 'none'}</b>`).join(' &middot; ')}</small></div></div>`).join('') || '<p class="pp">No player with that name was changed.</p>')
    + (r.total > r.players.length ? `<button class="btn s" data-changes="${r.players.length + 40}">Show more (${r.total - r.players.length} left)</button>` : '');
}
function setup() {
  const j = S.job, p = j ? share(j) : null;
  let body;
  if (j) {
    body = `<h1>Setting up</h1><div class="wide"><b>${esc(j.text)}</b><span class="hint">${j.total ? `${size(j.done)} of ${size(j.total)}` : ''}</span></div>
      <div class="meter${p === null ? ' unknown' : ''}" role="progressbar" aria-valuenow="${p ?? ''}"><i style="width:${p ?? 30}%"></i></div>
      <p class="hint">You can leave this running. The game is ready to play when it is done.</p>${act('cancel', 'Cancel')}`;
  } else if (S.waiting) {
    body = `<h1>One PKG is missing</h1><p>The base game is installed, but update 1.60 was not in your folder. Put its PKG for ${esc(S.game.id)} (${esc(S.game.region)}) into this folder and ICEHOUSE goes on by itself:</p>
      <div class="wide"><div class="path">${esc(S.pkgs)}</div>${act('install', 'Look again')}${act('choose_pkgs', 'Other folder')}</div>`;
  } else {
    body = `<h1>Set up NHL 24</h1><p>Choose the folder with your NHL 24 PKGs: the base game and the 1.60 update. ICEHOUSE does the rest: it gets the game engine, installs both and tells you when you can play.</p>
      ${act('choose_pkgs', 'Choose PKG folder', 'btn main')}<p class="hint">You need your own copy of the game and about 45 GB of free space. Your PKGs are only read, never changed.</p>`;
  }
  return `<div class="page p-play"><section class="card">${S.problem ? `<div class="notice bad"><span>${esc(S.problem)}</span>${S.pkgs && !S.waiting ? act('install', 'Try again', 'btn s push') : ''}</div>` : ''}
    <div class="pick">${body}</div>${j ? '' : `<div class="foot">${act('choose_archive', 'I have a zip, 7z or rar', 'link')}${act('choose_game', 'I have an unpacked game folder', 'link')}</div>`}</section>
    <div class="col">${card('This PC', '', `<div style="padding:0 20px 14px">${pcRows()}${kv('Free space', `${S.pc.free} GB${mark(S.pc.free >= 45 || j || S.game)}`)}</div>`)}
    ${card('Good to know', '', '<p class="pp">The first picture takes about half a minute. The first minutes stutter while shaders compile, then it gets smooth.</p><p class="pp">The game engine is nhl24pc by HajDEO. It comes with ICEHOUSE; newer versions are on the About tab.</p>')}</div></div>`;
}

function play() {
  if (!ready()) return setup();
  const e = S.engine, s = e.settings, r = S.last_run, crash = !S.running && r && (r.code !== 0 || r.driver), dis = held();
  const items = [['Your game', 'Graphics', !s ? 'Set in the engine itself.' : `${SIZES.some((x) => x[0] === s.size) ? s.size : esc(s.size)}, ${DISPLAY.find((x) => x[0] === s.display)[1].toLowerCase()}, ${s.upscale === 'dlss' ? 'DLSS' : `FSR ${s.fsr ? 'on' : 'off'}`}${s.frames ? `, ${s.frames + 1}x frame generation` : ''}.`, 'data-go="gfx"'],
    ['', 'Restore a save', S.backups.length ? `${S.backups.length} backups. The newest: ${esc(when(S.backups[0]))}.` : 'No backups yet. Play makes one each time.', 'data-act="restore"'],
    ['', 'Engine and updates', S.own_update ? `ICEHOUSE ${esc(S.own_update)} is out.` : S.engine_update ? `nhl24pc v${esc(S.newest)} is out.` : 'The game engine and this launcher.', 'data-go="updates"'],
    ['ICEHOUSE tools', 'Rosters and lines', S.tools.unsaved ? `${S.tools.unsaved} edits are not in the game yet.` : S.found.rosters ? `${S.found.rosters} roster changes found. They are on the About tab.` : 'Trades, numbers, ratings, X-Factors and every line.', 'data-go="roster"'], ['', 'Real ratings', S.found.ratings ? `New week: ${S.found.ratings} players changed. Not in your game yet.` : 'Player ratings from this week\'s real NHL games.', 'data-go="ratings"']];
  const up = S.auto_rosters && S.found.rosters, rate = S.auto_ratings && S.found.ratings;
  const look = [up && `${up} roster changes found`, rate && `new ratings for ${rate} players`].filter(Boolean).join(' and ').replace(/^n/, 'N');
  const list = S.engines.filter((x) => x.installed || x.id === e.id);
  const notice = S.problem ? `<div class="notice bad"><span>${esc(S.problem)}</span></div>`
    : S.own_update && !S.running && !S.job ? `<div class="notice"><span>ICEHOUSE ${esc(S.own_update)} is out.</span>${act('update_launcher', 'Update', 'btn s push')}</div>`
    : crash ? `<div class="notice"><span>${r.driver ? `The graphics driver had an error while NHL 24 ran (${span(r.seconds)}).` : `NHL 24 closed with an error after ${span(r.seconds)}.`}</span>${S.runs[0]?.log ? act('log', 'View log', 'btn s push', false, S.runs[0].log) : ''}</div>`
    : S.custom_roster && !S.running && !S.job ? `<div class="notice"><span>A custom roster in your saves hides roster edits.</span><button class="btn s push" data-custom>What to do</button></div>`
    : S.job ? `<div class="notice"><span>${esc(S.job.text)}${share(S.job) === null ? '' : `, ${share(S.job)}%`}</span>${S.job.fixed ? '' : act('cancel', 'Cancel', 'btn s push')}</div>`
    : look && !S.running ? `<div class="notice"><span>${look}. Nothing is in your game yet.</span><button class="btn s push" data-go="${up ? 'updates' : 'ratings'}">Look</button></div>` : '';
  return `<div class="page p-play"><section class="card">${notice}${news()}<div class="hero"><div><h1>NHL 24</h1><div class="menu" style="margin-top:14px">${items.map((m, i) => `${m[0] ? `<div class="lab">${m[0]}</div>` : ''}<button class="mi${i === menu ? ' on' : ''}" data-menu="${i}" ${m[3]}><b>${m[1]}</b><small>${m[2]}</small></button>`).join('')}</div></div>
    <div><div class="blk"><div class="lab">Engine</div><select id="engine" aria-label="Engine"${dis ? ' disabled' : ''}>${list.map((x) => `<option value="${esc(x.id)}"${x.id === e.id ? ' selected' : ''}>${esc(x.name)}${x.installed ? '' : ', not found'}</option>`).join('')}${S.main_installed ? '' : '<option value="+get">Get nhl24pc by HajDEO</option>'}<option value="+add">Add an engine...</option></select>
      <p class="hint" style="margin-top:6px">Each engine keeps its own saves and settings.${e.own ? ` ${act('forget_engine', 'Take off the list', 'link', dis)}` : ''}</p>${e.shared ? `<p class="hint warn" style="margin-top:6px">This one saves to the shared shadPS4 folder.</p>` : ''}</div>
    <div class="blk"><div class="lab">Game folder</div>${S.games.length > 1 ? `<select id="copy" aria-label="Game folder"${dis ? ' disabled' : ''}>${S.games.map((g) => `<option value="${esc(g.dir)}"${g.on ? ' selected' : ''}>${esc(g.dir)}${g.found ? '' : ', not found'}</option>`).join('')}<option value="+add">Add a folder...</option></select>${S.games.find((g) => g.on)?.ours ? '' : `<p class="hint" style="margin-top:6px">${act('forget_game', 'Take off the list', 'link', dis)}</p>`}`
      : `<div class="row"><div class="path" title="${esc(S.game_dir)}">${esc(S.game_dir)}</div>${act('choose_game', 'Change', 'btn', dis)}</div>`}</div>
    <div class="blk" style="margin:0"><div class="lab">Installed</div>${kv('Game', `${esc(S.game.id)} (${esc(S.game.region)})`)}${kv('Base game', esc(S.game.base))}${S.game.update ? kv('Update', esc(S.game.update) + mark(true)) : ''}</div></div></div>
    <div class="strip"><div><div class="lab">Save backups</div><div class="big">${S.backups.length}</div><p class="hint">${S.backups.length ? esc(when(S.backups[0])) + '. ' : ''}${act('backup_now', 'Back up now', 'link', dis)}</p></div>
    <div><div class="lab">Last run</div><div class="big">${r ? span(r.seconds) : 'None'}</div><p class="hint">${!r ? 'Not played yet' : crash ? `<span class="warn">${r.driver ? 'Graphics driver error' : 'Closed with an error'}</span>` : 'No errors'}${r ? `. ${act('runs', 'All runs', 'link')}` : ''}</p></div>
    <div><div class="lab">Played</div><div class="big">${span(S.played)}</div><p class="hint">From this launcher</p></div></div></section>
    <div class="col"><section class="card" style="flex:1"><div class="head"><h2>Settings</h2><button class="btn s push" data-go="gfx">All graphics</button></div><div class="scroll">
    ${s ? set('Display mode', '', seg('display', DISPLAY, s.display, lock())) : ''}${pref('backup', 'Back up saves before Play', 'The newest 10 are kept')}${pref('hide', 'Hide the launcher while I play', 'It comes back when the game closes')}${sw('one_player', 'All controllers are player 1', 'Swap pads without a new profile')}
    ${pref('auto_rosters', 'Check rosters when I open this', 'Looks at NHL.com. You decide what goes in')}${pref('auto_ratings', 'New ratings every Monday', 'Worked out on start. You put them in')}
    ${set('Game priority', 'For a busy PC', seg('priority', [['normal', 'Normal'], ['higher', 'Higher'], ['high', 'High']], S.priority))}
    ${!s ? '' : set('Game language', '', `<select id="language" aria-label="Game language"${lock() ? ' disabled' : ''}>${LANGS.filter(([v]) => v === s.language || v === 'en' || v === 'fr' || S.game.region !== 'US').map(([v, t]) => `<option value="${v}"${v === s.language ? ' selected' : ''}>${t}</option>`).join('')}</select>`)}</div></section></div></div>`;
}

const soon = (title, text) => `<div class="page"><section class="card soon"><h2>${title}</h2><p>${text}</p><p>This part is not in version ${esc(S.version)} yet. It will be in a later one.</p></section></div>`;
// ICEHOUSE's own tabs run in a frame beside this page (tools/). Until they are ready, this card stands in its place.
const TOOLS = ['roster', 'lines', 'ratings', 'updates'];
const open = () => S.tools.state === 'ready';
const framed = () => open() && !!$('#tools')?.contentWindow?.show;        // the frame is loaded and can draw a tab
function closed(title) {
  const t = S.tools, [text, button, wait] = S.running ? ['NHL 24 is running. Close it to change rosters, lines or ratings.', '']
    : t.need === 'game' ? ['Set up the game first: these tools read and change its roster files.', '<button class="btn main" data-go="play">Go to Play</button>']
    : t.need === 'name' ? [`Your game is in ${esc(S.game_dir)}. ICEHOUSE's tools need that folder to be called "game". Rename it, then choose it again.`, act('choose_game', 'Choose the game folder', 'btn main')]
    : t.need === 'exe' ? ['This copy of ICEHOUSE came without the roster tools.', '']
    : t.need === 'oodle' ? ["NHL 24's roster files are packed with Oodle, a library we may not give out. Your own ICEHOUSE roster launcher has it (oo2core_9_win64.dll). Choose the folder of that launcher once.", act('choose_oodle', 'Choose ICEHOUSE folder', 'btn main')]
    : t.state === 'failed' ? [`ICEHOUSE's tools stopped: ${esc(t.text)}`, act('tools_open', 'Start them again', 'btn main')]
    : S.job ? ['Something is still being installed. The tools open when it is done.', ''] : ["Starting ICEHOUSE's tools. This takes a few seconds.", '', true];
  return `<section class="card soon"><h2>${title}</h2>${wait ? `<div class="wait"><span class="spin"></span><p>${text}</p></div>` : `<p>${text}</p>`}${button}</section>`;
}
let opening = false, toolStatus = null;
async function tools() {                                    // start them when one of their tabs is on, show the frame when they run
  const want = TOOLS.includes(tab), on = want && framed(), work = $('#work');
  if (want && S.tools.state === 'off' && !S.tools.need && !held() && !opening) { opening = true; call('tools_open').finally(() => { opening = false; }); }
  if (open() && !$('#tools')) {                             // loaded ahead: the first click on a tab finds it there
    const f = document.createElement('iframe'); f.id = 'tools'; f.title = 'ICEHOUSE roster tools'; f.src = 'tools/index.html'; f.onload = () => draw(true); work.append(f); }
  const f = $('#tools'), change = f?.contentWindow?.show && (f.dataset.tab || 'false') !== String(on && tab);
  if (change && on) f.contentWindow.show(tab);              // drawn before it is seen: no empty frame in between
  work.className = 'work' + (on ? (tab === 'updates' ? ' split' : ' tools') : '');
  if (change) { f.dataset.tab = on && tab; if (on) f.focus(); else f.contentWindow.show(null); }
}
addEventListener('message', (e) => {
  if (e.source !== $('#tools')?.contentWindow || !e.data) return;
  if (e.data.icehouse === 'say') say(e.data.text, e.data.bad);
  if (e.data.icehouse === 'status') { toolStatus = e.data.status || { text: '' }; if (S) top(); }
});
const discords = () => [['puckpeak', 'gg.puckpeak.com', 'Puck Peak'], ['icehouse', 'discord.gg/CjRw5SpDd2', 'Ice House']].map(([id, at, name]) => `<button data-link="${id}" title="${at}"><svg aria-hidden="true"><use href="#discord"/></svg>${name} Discord</button>`).join('');
const shaderCard = () => {
  const c = S.shader_cache; if (!c) return '';
  const dis = lock(), n = (x) => x.toLocaleString(), last = c.last;
  const rows = c.pipelines ? kv('In the cache', `${n(c.pipelines)} pipelines, ${n(c.shaders)} shaders, ${esc(c.text)}`) + kv('Last filled', esc(new Date(c.newest * 1000).toLocaleString())) : '<p class="pp">Nothing is saved yet. The cache fills while you play, and the next start loads it.</p>';
  const lastRows = last ? kv('Last start loaded', last.loaded == null ? 'nothing' : `${n(last.loaded)} pipelines`) + kv('Compiled while playing', `${n(last.compiled_pipelines)} pipelines, ${n(last.compiled_shaders)} shaders`) : '';
  const prep = S.shader_prepared, done = prep ? (prep.empty ? 'Nothing to prepare: the cache was empty or made for another card.' : `Done: ${n(prep.built)} of ${n(prep.total)} pipelines built in ${prep.seconds.toFixed(0)} s.`) : '';
  const why = c.why ? `<p class="pp warn">${esc(c.why)}</p>` : '', kept = c.backup_bytes ? `<p class="pp">The old cache is kept until the new one has worked once.</p>` : '';
  return card('Shaders', S.running ? 'Close NHL 24 to change these' : '', `<div style="padding:0 20px 14px">${rows}${lastRows}${why}${kept}</div>` + set('Prepare shaders', !c.can_prepare ? "Your engine can't do this yet. It comes with a later engine. Until then the game builds its shaders when it starts" : `Builds every saved shader now, with a progress bar, so the game starts without doing it. The game does not open. Not tried in the game yet.${done ? ' ' + esc(done) : ''}`, act('shader_prepare', 'Prepare', 'btn main', dis || !c.pipelines || !c.can_prepare)) + set('Clear and rebuild', 'For a broken cache or after a graphics driver update. Your saves and settings stay. The game rebuilds the cache while you play, so the next matches can stutter more', act('shader_clear', 'Clear and rebuild', 'btn s', dis || !c.pipelines)));
};
const P = {
  play,
  roster: () => `<div class="page">${closed('Roster')}</div>`, lines: () => `<div class="page">${closed('Lines')}</div>`, ratings: () => `<div class="page">${closed('Ratings')}</div>`,
  ctl() {
    const e = S.engine, k = S.keys, dis = lock();
    if (!e.installed) return soon('Controls', 'Set up the game first: the keys belong to the game engine.');
    if (!k) return `<div class="page"><section class="card soon"><h2>Controls</h2><p>${esc(e.name)} has no key file that ICEHOUSE may change. It makes one in a user folder beside its exe on its first start; until then, change the keys in the engine itself.</p></section></div>`;
    const dead = (side, name) => set(name, 'Higher ignores small stick movement', `<div class="row"><input type="range" data-dead="${side}" min="1" max="60" value="${k.dead[side]}" style="--f:${(k.dead[side] - 1) / .59}%" aria-label="${name}"${dis ? ' disabled' : ''}><b style="width:30px;text-align:right">${k.dead[side]}</b></div>`);
    return `<div class="page p-ctl"><section class="card"><div class="head"><h2>Keyboard</h2><span class="r">${S.running ? 'Close NHL 24 to change these' : 'Click a button, then press a key'}</span></div><div class="scroll"><div class="keys">${BUTTONS.map(([id, n]) => `<button class="key${id === waitKey ? ' on' : ''}" data-key="${id}"${dis ? ' disabled' : ''}><span>${n}</span><kbd>${id === waitKey ? 'Press a key' : k.keys[id].map(keyName).join(' or ') || 'None'}</kbd></button>`).join('')}</div></div><div class="foot"><span class="hint">A key that is taken changes places. Escape stops.</span>${act('reset_keys', 'Back to defaults', 'btn push', dis)}</div></section>
      <div class="col">${card('Controller', padName ? '<b class="ok">Connected</b>' : '', `<p class="pp">${padName ? esc(padName) + '. ' : 'Connect a controller and press a button. '}DualSense, DualShock 4 and Xbox controllers work as they are. In this launcher, L1 and R1 change the tab.</p>${sw('one_player', 'All controllers are player 1', 'Swap pads without a new profile')}${sw('motion', 'Motion controls', 'Sends the controller\'s movement to the game')}${dead('left', 'Left stick dead zone')}${dead('right', 'Right stick dead zone')}`)}</div></div>`;
  },
  gfx() {
    const e = S.engine, s = e.settings, dis = lock();
    if (e.installed && !s) return `<div class="page"><section class="card soon"><h2>Graphics</h2><p>${esc(e.name)} has no settings file of its own yet, so ICEHOUSE leaves its settings alone. Change them in the engine itself.</p><p>If it keeps a user folder beside its exe, they appear here after its first start.</p></section></div>`;
    if (!e.installed) return soon('Graphics', 'Set up the game first: these settings belong to the game engine.');
    return `<div class="page p-gfx"><section class="card"><div class="head"><h2>Graphics</h2><span class="r">${S.running ? 'Close NHL 24 to change these' : 'Used the next time you press Play'}</span></div><div class="scroll"><div class="grp" style="padding-top:4px">Display</div>${set('Display mode', '', seg('display', DISPLAY, s.display, dis))}${set('Window size', s.display !== 'window' ? 'For a window. Full screen fills your whole screen' : SIZES.some((x) => x[0] === s.size) ? 'The picture is scaled up to this size' : `Now ${esc(s.size)}`, seg('size', SIZES, s.size, dis))}${set('VSync', 'No tearing; can add a little input delay', tg('data-switch="vsync"', s.vsync, 'VSync', dis))}${s.hdr ? sw('hdr', 'HDR', 'Not tested with NHL 24 yet') : ''}
      <div class="grp">Picture</div>${e.nvidia && e.nvidia.dlss ? set('Upscaling', upscaleHint(s, e.nvidia), seg('upscale', [['off', 'Off'], ['fsr', 'FSR'], ['dlss', 'DLSS']], s.upscale, dis)) : sw('fsr', 'FSR upscaling', "The game's 1080p picture, scaled up to a larger window")}${e.nvidia && e.nvidia.frames ? set('Frame generation', framesHint(s, e.nvidia), seg('frames', [[0, 'Off'], [1, '2x'], [2, '3x'], [3, '4x']].slice(0, e.nvidia.frames + 1), s.frames, dis)) : ''}${e.nvidia && e.nvidia.dlss ? nvidiaFiles(e.nvidia, dis) + dlss5(s, e.nvidia, dis) : ''}${set('Sharpening', s.fsr ? 'Shows in a window larger than 1080p' : 'Needs FSR', `<div class="row"><input type="range" id="sharpen" min="0" max="100" step="5" value="${s.sharpen}" style="--f:${s.sharpen}%" aria-label="Sharpening"${dis || !s.fsr ? ' disabled' : ''}><b style="width:42px;text-align:right">${s.sharpen}%</b></div>`)}${sw('smooth', 'Smooth menus', 'Menus and cutscenes above 30 fps')}${set('Frame rate limit', 'Tried at 120: the game keeps its normal speed', seg('cap', CAPS.includes(s.cap) ? CAPS.map((n) => [n, String(n)]) : [...CAPS, s.cap].sort((a, b) => a - b).map((n) => [n, String(n)]), s.cap, dis))}${sw('fps', 'Show the frame rate', 'In the corner while you play')}${sw('pro', 'PS4 Pro mode', 'The sharper picture of a PS4 Pro. Heavier on the graphics card')}${s.pro ? set('PS4 Pro picture', 'The size the game draws in', `<div class="seg" role="group">${['1080p', '1440p', '4K'].map((n) => `<button data-prosize="${n}" aria-pressed="${n === S.pro_size}" class="${n === S.pro_size ? 'on' : ''}"${dis ? ' disabled' : ''}>${n}</button>`).join('')}</div>`) : ''}${sw('shaders', 'Keep shaders between runs', 'Less stutter after the first game')}</div></section>
      <div class="col">${card('This PC', '', `<div style="padding:0 20px 14px">${pcRows()}${kv('Screen', `${Math.round(screen.width * devicePixelRatio / 2) * 2} × ${Math.round(screen.height * devicePixelRatio / 2) * 2}`)}${kv('Engine', esc(e.name))}</div>`)}
      ${card('Recommended for your card', '', set('Settings that suit your card', 'Window size, upscaler and sharpening by your card and its memory. An estimate, not tried on every card. Frame cap, PS4 Pro mode and game memory stay as they are, and you can change everything after.', act('gfx_recommend', 'Show', 'btn s', dis)))}
      ${shaderCard()}
      ${e.lacks.includes('stable') ? '' : card('If something is wrong', '', pref('stable', 'Stable mode', 'Waits for the graphics card; a little slower, fewer rare crashes') + (e.lacks.includes('diag') ? '' : pref('diag', 'More details in the log', 'For a report. Turn it off again: it slows the game')))}</div></div>`;
  },
  multi() {
    const o = S.online, dis = held();
    if (!o.installed && !o.one) return `<div class="page"><section class="card soon multi"><i class="tag">Not installed</i><h2>Multiplayer</h2><p>This launcher came without the files for online play.</p><div class="links">${discords()}</div></section></div>`;
    const name = A.row(dis) + (A.only() ? '' : set('Player name', 'You only do this once. 3 to 16 letters, digits or _. Every player needs a different one.', `<div class="row"><input id="oname" type="text" maxlength="16" value="${esc(typed ?? o.name)}" aria-label="Player name"${dis ? ' disabled' : ''}><button class="btn s" data-onlinename${dis ? ' disabled' : ''}>Save</button></div>`));
    const server = set('Server', o.server ? 'Checked while this tab is open' : 'An update of this launcher adds it', `<b class="${o.up === false ? 'warn' : ''}">${!o.server ? 'Not open yet' : o.up ? (o.news?.open === false ? 'Closed for now' : 'Online') : o.up === false ? 'Not answering' : 'Checking...'}</b>`);
    const edited = o.edited && o.news?.own_rosters ? '<p class="pp">You have roster edits. Online, the game takes the server\'s roster, and your own is back when the game starts again.</p>' : o.edited ? `<p class="pp err">Your game has roster edits. Every player online needs the same roster: the game starts offline until you put back the game's roster on the Roster tab.</p>` : '';
    const how = '<p class="pp"><b>In the game:</b> open Online, then Versus or Shootout, and pick the same options as the other player. The first time, EA\'s user agreement appears once.</p>';
    const state = o.now ? (o.now.on ? 'NHL 24 is running and connects by itself' : `NHL 24 is running offline${o.now.why ? `: ${esc(o.now.why)}` : ''}`) : S.running ? 'NHL 24 is running' : null;
    const foot = o.one ? `<div class="foot"><span class="hint">${state ?? (!o.name ? (A.only() ? 'Sign in with CrossCrease, then press Play online' : 'Save your player name, then press Play online') : o.off ? 'Online play is turned off' : o.mod ? (o.news?.mods?.length ? `The game starts offline: ${esc(o.mod)}. See the Mods tab` : 'Your game has a mod package in it: it starts offline until you remove it on the Mods tab') : o.edited && !o.news?.own_rosters ? 'The game starts offline because of your roster edits' : o.up === false ? 'The server is not answering: the game would start offline' : onlineClosed() ? 'Online play is closed for now: the game would start offline' : S.mod?.in ? `Press Play online, the game signs in by itself. You meet players who also have ${esc(S.mod.in.name)} ${esc(S.mod.in.version)}${S.mod.gameplay ? (S.gameplay ? ' with its gameplay changes' : ' without its gameplay changes') : ''}` : 'Press Play online, the game signs in by itself')}</span></div>`
      : `<div class="foot"><span class="hint">${state ?? (!o.server ? 'The server is not open yet. An update of ICEHOUSE switches online play on' : S.engine.id !== S.main_id ? 'The game starts offline with this engine. Choose nhl24pc on the Play tab to play online' : 'The game starts offline: online play needs the newest nhl24pc. See the About tab')}</span></div>`;
    const more = chel();
    return `<div class="page p-multi${more ? ' two' : ''}"><div class="col">${card('Online play', S.running ? 'Close NHL 24 to change these' : '', news() + name + server + (o.one ? set('Always start offline', 'For when you never want to sign in. For one time, press Play offline at the top', tg('data-pref="online_off"', o.off, 'Always start offline', dis)) : '') + (o.news?.live ? set('Hide my name in live matches', 'Everyone with the launcher sees your name here while you play online, unless you hide it: then they see "Hidden player". It counts from the next time you press Play', tg('data-pref="hide_name"', o.hide_name, 'Hide my name in live matches', dis)) : '') + edited + how + foot)}${onlineNow()}${live()}${served()}${more ? `</div><div class="col">${more}` : ''}${o.one ? card('Ready to test?', '', set('Check before you press Play', 'Looks at your game files, engine, player name and the server. Two players only meet when their game files are the same. Nothing is sent.', act('ready_check', 'Check', 'btn main', S.running))) : ''}${card('Something went wrong?', '', set('Make a report', 'Close the game first. A zip with the logs, settings, graphics driver and game file codes. Your player name is in its file name; your Windows name, folders, sign-in and the server\'s address are left out. The launcher shows the file: send it to the person who runs the server. Nothing is sent by itself.', act('make_report', 'Make a report', 'btn s', S.running)))}</div></div>`;
  },
  friends: () => F.page(),
  mods() {
    if (!S.mod) return `<div class="page"><section class="card soon"><h2>Mods</h2><p>${ready() ? 'Mods only go into a game folder that is called game.' : 'Set up NHL 24 on the Play tab first. Then you can put a mod in your game here.'}</p></section></div>`;
    const dis = held(), m = S.mod, now = m.in, g = S.mod_get, o = m.online, j = S.job?.kind.startsWith('mod') ? S.job : null, out = j?.kind === 'mod_out';
    const n = m.new && !m.new.same ? m.new : null, next = o || n, one = next || now || m.new, broken = now && !now.whole, upd = now && !broken && next, inGame = now && !broken && !next && !g && !j;
    const waits = g && !g.total, paused = o && !g && !j && o.here > 0, pct = (x) => share(x) ?? 0, bytes = g?.total || g?.size || next?.size;
    const step = (i, title, text, cls = '', bar = null) => `<div class="step ${cls}"><span class="n" aria-hidden="true">${cls === 'done' ? '✓' : i}</span><div><h2>${title}</h2><p class="hint">${text}</p>${bar === null ? '' : `<div class="meter" role="progressbar" aria-label="${title}" aria-valuenow="${bar}"><i style="width:${bar}%"></i></div>`}</div></div>`;
    const checks = j && !out && !/^(Putting|Taking)/.test(j.text);
    const steps = out ? step(1, 'Putting your files back', `${esc(j.text)}. Please leave the launcher open.`, 'now', pct(j))
      : inGame ? step(1, 'Downloaded', 'The download was deleted afterwards to save space.', 'done') + step(2, 'Checked', 'Every file is right.', 'done') + step(3, 'In your game', 'Press Play NHL 24 to use it.', 'done')
      : (g && !waits ? step(1, 'Downloading', `${size(g.done)} of ${size(g.total)}. ${g.full ? 'Many players are downloading. It goes on by itself when there is room.' : 'You can play meanwhile.'}`, 'now', pct(g)) : paused ? step(1, 'Paused', `${size(o.here)} of ${size(o.size)}. It goes on from here.`, 'now', Math.floor(100 * o.here / o.size))
        : waits || j || (n && !o) ? step(1, waits || j ? 'Downloaded' : 'On this PC', `${bytes ? `${size(bytes)}. ` : ''}${waits || j ? 'Every part is checked.' : 'No download needed.'}`, 'done') : step(1, 'Download', 'You can play meanwhile. After a lost connection it goes on where it stopped.'))
        + (checks ? step(2, 'Checking', esc(j.text), 'now', pct(j)) : j ? step(2, 'Game checked', 'The mod fits your game.', 'done') : step(2, 'Check your game', 'Nothing is changed if the mod does not fit.'))
        + (j && !checks ? step(3, 'Putting it in', `${esc(j.text)}. Your original files are kept.`, 'now', pct(j)) : waits ? step(3, 'Waiting', S.running ? 'It goes in when you close NHL 24.' : 'It goes in as soon as nothing else is going on.', 'now') : step(3, 'Put it in', 'Your original files are kept, so you can remove the mod.'));
    const wrong = S.mod_get_problem || (!S.job && S.problem);
    const notice = wrong ? `<div class="notice bad" role="status">${esc(wrong)}</div>` : broken && !j ? '<div class="notice bad" role="status">The mod only went in halfway. Remove it to put your files back.</div>'
      : waits && S.running ? `<div class="notice" role="status">${esc(next?.name || 'The mod')} is ready. Close NHL 24 and it goes in by itself.</div>` : upd && !g && !j ? `<div class="notice" role="status">${esc(next.name)} ${esc(next.version)} is out. You have ${esc(now.version)}.</div>` : '';
    const badge = inGame ? '<b class="ok">✓ In your game</b>' : g && !waits ? `<b>${pct(g)}%</b>` : upd && !j ? '<b class="warn">Update available</b>' : '';
    const get = o ? 'data-modget' : 'data-act="mod_install"', del = now && !g && !j ? act('mod_remove', 'Remove mod', broken ? 'btn main' : 'btn', dis) : '';
    const buttons = j ? (j.fixed ? '' : act('cancel', 'Cancel')) : g ? (waits ? '' : act('mod_get_stop', 'Pause')) + act('mod_get_drop', 'Cancel') : broken ? del
      : paused ? act('mod_get', 'Go on', 'btn main', dis) + act('mod_get_drop', 'Cancel') + del : (next && !m.no ? `<button class="btn main" ${get}${dis ? ' disabled' : ''}>${upd ? 'Update' : o ? 'Download and install' : 'Put it in'}</button>` : now ? '' : act('mod_check', 'Check again', 'btn', dis)) + del;
    const hint = j ? (j.fixed ? 'This can\'t be stopped halfway, so your game stays whole.' : '') : waits ? 'You don\'t have to do anything.' : g ? '' : upd ? 'The old version comes out first.' : next && !paused ? 'Optional. Your game works without it.' : !one ? 'No mod is online right now.' : '';
    const no = m.no && !j && !g ? `<div class="notice bad" role="status">${esc(m.no)}</div>` : '';
    const ice = !one || /^center ice/i.test(one.name), what = ice ? [['Rosters and ratings', 'New rosters, ratings from real stats'], ['Faces and gear', 'Headshots, goalie gear, masks and tape'], ['Uniforms and scorebug', 'New uniforms and a new score display'], ['Gameplay', 'Tuned gameplay values']] : [['Files of your game', one.files ? `${one.files} files, checked one by one` : 'Checked one by one']];
    return `<div class="page p-mods"><section class="card">${no || notice}<div class="mod-top"><div><h1>${esc(one?.name || 'Center Ice')}</h1><p>${ice ? 'The big NHL 24 mod by ICEHOUSE.' : 'A mod package.'}${one ? ` Version ${esc(one.version)}` : ''}</p></div>${badge}</div>
      <div class="mod-in"><div><div class="lab">What it changes</div>${what.map(([b, t]) => `<div class="what"><b>${b}</b><small>${esc(t)}</small></div>`).join('')}</div><div>${steps}</div></div><div class="foot">${buttons}<span class="hint">${hint}</span></div></section>
      <div class="col">${card('Details', '', (o || g ? kv('Download', bytes ? size(bytes) : '') : '') + (next?.need ? kv('Free space needed', gb(next.need + (o ? o.size - o.here : 0))) : '') + kv('Works with', 'NHL 24, update 1.60') + kv('Your game', `${S.game.region === 'EU' ? 'European' : 'US'} edition${m.fitted ? ', the mod is fitted to it' : ''}`) + (o || g ? kv('Comes from', 'New Jersey, USA') : '') + kv('Your original files', now ? 'Kept on this PC' : 'Kept when it goes in'))}
      ${card('Options', '', (m.gameplay ? pref('gameplay', 'Gameplay changes', "The mod's gameplay values. Off plays like the original game") : '') + pref('ask_mods', 'Tell me about new versions', 'Nothing downloads without your click') + set('Mod from a file', 'A .cimspkg you already have, or a zip of one', act('mod_choose', 'Choose file', 'btn s', dis)))}</div></div>`;
  },
  updates() {
    const dis = held();
    const eng = !S.main_installed ? ['Not installed', act('get_engine', 'Install', 'btn s', dis)]
      : S.engine_update ? [`v${esc(S.newest)} is out${S.main_version ? `, you have v${esc(S.main_version)}` : ''}`, act('get_engine', 'Update', 'btn main', dis)]
      : [`${S.main_version ? `v${esc(S.main_version)}, ` : ''}${S.newest ? 'up to date' : 'could not check'}`, act('check_engine', 'Check again', 'btn s', dis)];
    return `<div class="page p-updates"><div class="col">${card('Programs', '', set('nhl24pc by HajDEO', eng[0], eng[1]) + set('ICEHOUSE launcher', S.own_update ? `${esc(S.own_update)} is out, you have ${esc(S.version)}` : `Version ${esc(S.version)}`, S.own_update ? act('update_launcher', 'Update', 'btn main', dis) : '') + set('Something wrong?', 'A zip with your logs and settings. Your name and folders are taken out.', act('make_report', 'Make a report', 'btn s')) + (S.job && !S.job.kind.startsWith('mod') ? `<p class="pp">${esc(S.job.text)}${share(S.job) === null ? '' : `, ${share(S.job)}%`}</p>` : S.problem ? `<p class="pp err">${esc(S.problem)}</p>` : '<p class="pp">An update keeps your saves, settings and keys.</p>'))}
      ${card('About', '', `<div class="links">${discords()}</div>` + '<p class="pp">Rosters, lines and ratings by ICEHOUSE. Launcher by Puck Peak. Multiplayer by B5nny. The game engine is nhl24pc by HajDEO, built on shadPS4 (GPL-2.0). ICEHOUSE starts it as a separate program. <button class="link" data-act="open" data-value="licences">Licences and source</button></p><p class="pp">Not affiliated with EA SPORTS or the NHL. You need your own copy of NHL 24.</p>')}</div>${framed() ? '<div></div>' : closed('Roster updates')}</div>`;
  },
};

// ---- drawing: only what changed on the page is touched. Making it all again blinked: what is under the pointer lost its light
function patch(box, html) {
  const t = document.createElement('template'); t.innerHTML = html; same(box, t.content);
}
function same(a, b) {
  let x = a.firstChild;
  for (let y = b.firstChild, next; y; y = next) {
    next = y.nextSibling;
    if (!x) { a.append(y); continue; }
    const after = x.nextSibling;
    if (x.nodeName !== y.nodeName) x.replaceWith(y);
    else if (x.nodeType !== 1) { if (x.data !== y.data) x.data = y.data; }
    else {
      for (const { name } of [...x.attributes]) if (!y.hasAttribute(name)) x.removeAttribute(name);
      for (const { name, value } of y.attributes) if (x.getAttribute(name) !== value) x.setAttribute(name, value);
      const v = y.value;                                    // same() takes nodes out of y
      same(x, y);
      if (x.matches('select, input') && x.value !== v) x.value = v;
    }
    x = after;
  }
  while (x) { const after = x.nextSibling; x.remove(); x = after; }
}
// Two buttons when the game can sign in with this engine and a name is saved; otherwise there is only one way to start.
const both = () => S.online.one && S.online.name && !S.online.off;
function top() {
  const j = S.job, run = S.running, b = $('#play'), p = j ? share(j) : null, off = !ready() || !S.engine.installed || held();
  b.disabled = !!off; b.className = 'play' + (run ? ' running' : '');
  const two = $('#offline'); two.hidden = run || !!j || !both(); two.disabled = !!off;
  patch(b, run ? `Playing${S.mine ? ' ' + clock(S.elapsed) : ''}` : j ? `${S.main_installed && j.kind === 'engine' || j.kind.startsWith('mod') || j.kind === 'roster' ? 'Working' : 'Installing'}${p === null ? '' : ` ${p}%`}` : `${off ? '' : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3l15 9-15 9z"/></svg>'}${both() ? 'Play online' : S.online.one && S.online.off ? 'Play offline' : 'Play NHL 24'}`);
  patch($('#ver'), `ICEHOUSE ${esc(S.version)}`);
  patch($('#status'), note ? `<span class="${note.bad ? 'err' : 'ok'}">${esc(note.text)}</span>` : TOOLS.includes(tab) && open() && toolStatus?.text ? `<span class="${{ bad: 'err', error: 'err', caution: 'warn', warning: 'warn', good: 'ok' }[toolStatus.tone] || ''}">${esc(toolStatus.text)}</span>`
    : S.tools.busy ? 'ICEHOUSE is changing the rosters in your game'
    : run ? `<b class="ok">NHL 24 is running${S.online.now?.on ? ' and connects by itself' : S.online.one ? ' offline' : ''}.</b> ${S.online.now?.why ? `It started offline: ${esc(S.online.now.why)}.` : 'Close it to change saves, settings or the engine.'}`
    : j ? `${esc(j.text)}${j.total ? `: ${size(j.done)} of ${size(j.total)}` : ''}` : S.problem ? `<span class="err">${esc(S.problem)}</span>` : S.waiting ? 'Waiting for the 1.60 update in your PKG folder'
    : !ready() ? 'Choose the folder with your PKGs to start' : !S.engine.installed ? '<span class="warn">The engine is not installed</span>' : `<b class="ok">✓ Ready to play</b>${!S.online.one || S.online.off ? '' : S.online.name ? (onlineClosed() ? ' Starts offline: online play is closed for now' : S.online.up === false || S.online.edited || S.online.mod ? ' Starts offline: see the Multiplayer tab' : ` Signs in as ${esc(S.online.name)}`) : ' Save a player name on the Multiplayer tab to play online'}`);
}
function draw(force) {
  if (!S) return;
  if (tab === 'friends' && !F.on()) tab = 'multi';
  if (waitKey && (tab !== 'ctl' || lock())) waitKey = null;
  top(); tools();
  const { elapsed, ...rest } = S, key = JSON.stringify([tab, rest]);
  if (key === shown && !force) return;
  if (!force && document.activeElement && document.activeElement.matches('main select, main input[type=range]')) return;   // not under the player's hand
  shown = key;
  const main = $('#main'), html = P[tab]();
  patch($('#tabs'), tabs().map(([id, n]) => `<button class="tab${tab === id ? ' on' : ''}" role="tab" aria-selected="${tab === id}" data-go="${id}">${n}${id === 'friends' && F.news() ? ` (${F.news()})` : ''}</button>`).join(''));
  if (main.dataset.tab === tab) patch(main, html); else { main.innerHTML = html; main.dataset.tab = tab; }
}

// ---- the launcher
let asking = false;
async function refresh(force) {
  if (asking && !force) return;
  asking = true;
  try { S = await pywebview.api.state(); draw(force); offerBox(); } finally { asking = false; }
}
function say(text, bad) { note = { text, bad }; clearTimeout(noteTimer); noteTimer = setTimeout(() => { note = null; if (S) top(); }, bad ? 9000 : 4000); if (S) top(); }
async function call(name, ...args) {
  const r = await pywebview.api[name](...args);
  if (r && r.error) say(r.error, true); else if (!r?.ask) { note = null; }
  await refresh(true);
  return r || {};
}
const DONE = { shader_prepare: 'The shaders are prepared', shader_clear_now: 'The shader cache is put aside. The game rebuilds it on the next start', backup_now: 'Your saves are backed up', reset_keys: 'The keys are back to the defaults', check_engine: 'Checked', mod_check: 'Checked', restore: 'The save is back', copy_saves: 'The saves are copied', set_rosters_aside: 'The game uses its own roster again. Your custom one is in the newest backup.' };
async function doAct(name, value) {
  if (name === 'restore') return restoreBox();
  if (name === 'runs') return runsBox();
  if (name === 'log') return logBox(value);
  if (name === 'ready_check') return readyBox();
  if (name === 'gfx_recommend') return gfxBox();
  if (name === 'shader_clear') return shaderBox();
  if (name === 'mod_install' || name === 'mod_remove') return modBox(name);
  const r = await (name === 'open' ? call('open', value) : call(name));
  if (!r.error && DONE[name]) say(DONE[name]);
  if (r.name) say(`${r.name} is in the logs folder. Nothing was sent.`);
}
let back = null;
function box(title, body, buttons, close = true) {
  back = document.activeElement;
  $('#modal').innerHTML = `<section class="card box" role="dialog" aria-modal="true" aria-label="${title}"><div class="head"><h2>${title}</h2></div>${body}<div class="foot">${buttons}${close ? '<button class="btn push" data-close>Close</button>' : ''}</div></section>`;
  $('#modal').hidden = false; $('#modal').querySelector('button').focus();
}
function closeBox() { $('#modal').hidden = true; $('#modal').innerHTML = ''; if (back?.isConnected) back.focus(); }
function shaderBox() {
  box('Clear and rebuild the shaders?', '<p>The saved shaders are put aside, and the game builds new ones while you play. Your saves and settings are not touched. The old cache stays on disk until the new one has worked once, so you can go back by asking for help.</p><p>The first matches can stutter more than usual.</p>', '<button class="btn main" data-shaderclear>Clear and rebuild</button>');
}
function restoreBox() {
  const dis = held();
  box('Restore a save', S.backups.length ? `<p>These saves replace the ones you have now. Yours are backed up first, so you can go back.</p><div class="scroll">${S.backups.map((n) => set(esc(when(n)), '', `<button class="btn s" data-restore="${esc(n)}"${dis ? ' disabled' : ''}>Restore</button>`)).join('')}</div>`
    : '<p>There are no backups for this engine yet. ICEHOUSE makes one each time you press Play.</p>', copyButtons(S.copy_from));
}
function runsBox() {
  box('Your last runs', `<p>${span(S.played)} played from this launcher.</p><div class="scroll">${S.runs.map((r) => set(esc(new Date(r.ended * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })),
    `${span(r.seconds)}${r.engine ? `, ${esc(r.engine)}` : ''}. ${r.driver ? `<span class="warn">Graphics driver error (${esc(r.driver)})</span>` : r.code ? '<span class="warn">Closed with an error</span>' : 'No errors'}`, r.log ? act('log', 'View log', 'btn s', false, r.log) : '')).join('')}</div>`, '');
}
async function readyBox() {              // "Ready to test?": every line says what it looked at; a red one means no match with the other player
  const r = await call('ready_check'); if (r.error) return;
  const mark = { ok: '&#10003;', warn: '!', bad: '&#10007;' };
  box(r.ready ? 'Ready to test' : 'Not ready yet', `<p>${r.ready ? 'Nothing stops you from meeting the other player.' : 'Fix the red lines first, then check again.'}</p><div class="scroll">${r.items.map((i) => set(`${mark[i.level]} ${esc(i.title)}`, esc(i.text), '')).join('')}</div><p class="pp"><b>Your files:</b> ${esc(r.code)}<br>The other player's line must show the same mod, version and gameplay code.</p>`, '<button class="btn main" data-act="ready_check">Check again</button>');
}
async function gfxBox() {
  const px = (n) => Math.round(n * devicePixelRatio / 2) * 2, r = await call('graphics_recommend', px(screen.width), px(screen.height)); if (r.error) return;
  const row = (t, a, b) => set(t, '', `<b>${esc(a)}</b>${a === b ? '' : ` &rarr; <b>${esc(b)}</b>`}`);
  box('Recommended for your card', `${row('Window size', r.now.size, r.size)}${row('Upscaling', r.now.upscale, r.upscale)}${row('Sharpening', String(r.now.sharpen), String(r.sharpen))}${r.reasons.length ? `<ul>${r.reasons.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}<p class="pp">${r.same ? 'Your settings already match.' : 'Apply writes these three settings. You can change each one on this tab afterwards.'}</p>`,
    `<button class="btn main" data-gfxapply${r.same || held() ? ' disabled' : ''}>Apply</button>`);
}
addEventListener('click', async (e) => { if (!e.target.closest('[data-gfxapply]')) return; const px = (n) => Math.round(n * devicePixelRatio / 2) * 2; const r = await call('graphics_apply', px(screen.width), px(screen.height)); if (!r.error) { closeBox(); say('Graphics settings changed. They count the next time you press Play'); } });
async function logBox(name) {
  const r = await call('read_log', name); if (r.error) return;
  const part = r.cut ? '<b class="warn">This is only the end of the log, and Copy takes only this part.</b> To send a log to someone, make a report: it has much more of your last two runs. ' : '';
  box('Log of that run', `<p>${part}The newest lines are at the end. Your name and folders are taken out.</p><pre class="log" tabindex="0"></pre>`, `<button class="btn${r.cut ? '' : ' main'}" data-copylog>Copy</button>${act('make_report', 'Make a report', r.cut ? 'btn main' : 'btn', S.running)}`);
  const p = $('#modal pre'); p.textContent = r.text; p.scrollTop = p.scrollHeight;
}
const copyButtons = (from) => from.map((x) => `<button class="btn" data-copy="${esc(x.id)}"${held() ? ' disabled' : ''}>Copy from ${esc(x.name)}</button>`).join('');
let told = false;
function customBox() {
  told = true;
  box('You have a custom roster', '<p>It was made in the game (Rosters, or a change in Edit Lines). NHL 24 plays with it, so what you change here does not show in the game.</p><p>ICEHOUSE can take it out of your saves, and the game uses its own roster with your ICEHOUSE edits. A backup is made first: Restore a save brings the custom roster back.</p>', `<button class="btn main" data-aside${held() ? ' disabled' : ''}>Use the ICEHOUSE roster</button>`);
}
let lookedLive = 0;
function liveLook() {                       // the matches on the server, every five seconds while they can be seen
  if (tab !== 'multi' || !S || S.running || document.hidden || Date.now() - lookedLive < 5000) return;
  lookedLive = Date.now(); pywebview.api.live_look().then(() => refresh(true));
}
let typed = null, looked = 0;           // a player name that is not saved yet; when the server was asked
async function saveName() { const r = await call('online_name', $('#oname').value); if (!r.error) { typed = null; say('Your player name is saved'); draw(true); } }
function look() {                           // is the server there, and open? Twice a minute on its own tab, once on the Play tab
  const every = tab === 'multi' ? 30000 : tab === 'play' && S?.online.one && S.online.name && !S.online.off ? 60000 : 0;
  if (!every || !S?.online.server || S.running || document.hidden || Date.now() - looked < every) return;
  looked = Date.now(); pywebview.api.online_look().then(() => refresh(true));
}
addEventListener('input', (e) => { if (e.target.id === 'oname') typed = e.target.value; if (e.target.id === 'chfind') changes(e.target.value); });
addEventListener('click', (e) => {
  if (e.target.closest('[data-take]')) box('Use the online ratings offline too?', "<p>They go into your own game, for offline play. All five roster files are written, read back and checked, which takes a few minutes. Ratings of these players that you changed yourself are replaced. Put back the game's roster takes them out again.</p>", '<button class="btn main" data-takeyes>Put them in</button>');
  if (e.target.closest('[data-takeyes]')) { closeBox(); call('online_take'); }
});
addEventListener('click', (e) => { const t = e.target.closest('[data-changes]'); if (t) changes($('#chfind')?.value || '', +t.dataset.changes || 40); });
addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.id === 'oname') saveName(); });
async function modBox(name) {
  const r = await call(name); if (!r.ask) return;
  box(name === 'mod_install' ? 'Put this mod in your game?' : 'Remove the mod?', `<p>${esc(r.ask)}</p>`, `<button class="btn main" data-modyes="${name}">${name === 'mod_install' ? 'Put it in' : 'Remove mod'}</button>`);
}
function getBox() {
  const o = S.mod?.online; if (!o) return;
  box(S.mod.in ? `Update ${esc(o.name)}?` : `Put ${esc(o.name)} in your game?`, '<p>Your game is checked first, and every file it replaces is kept. Roster changes you made with ICEHOUSE come off, because the mod brings its own rosters.</p>', `<button class="btn main" data-modgo>${S.mod.in ? 'Update' : 'Download and install'}</button>`);
}
let offered = '';
function offerBox() {                                       // a new mod package: once, and not over another box
  const a = S.mod?.ask;
  if (!a || offered === a.id || !$('#modal').hidden) return;
  offered = a.id;
  box(esc(a.title), `<p>${esc(a.text)}</p>`, `<button class="btn main" data-offer="yes">${a.online ? 'Download and install' : S.mod.in ? 'Update now' : 'Install now'}</button><button class="btn" data-offer="later">Not now</button><button class="btn" data-offer="skip">Skip this version</button>`, false);
}
let offline = false;                                        // the button that was pressed, for the answer in the box
async function start(yes) {
  const r = await call('play', !!yes, false, offline);
  if (r.mod) return box(esc(r.mod.title), `<p>${esc(r.ask)}</p>`, `<button class="btn main" data-modfix>${esc(r.mod.fix)}</button><button class="btn" data-playyes>${esc(r.mod.anyway)}</button>`);
  if (r.ask) box('Before you play', `<p>${esc(r.ask)}</p>`, '<button class="btn main" data-playyes>Play anyway</button>');
}

addEventListener('click', async (e) => {
  if (e.target.id === 'modal') return closeBox();
  const t = e.target.closest('button'); if (!t || t.disabled || !S) return;
  const d = t.dataset;
  if (d.link) return call('open_link', d.link);
  if (t.id === 'play' || t.id === 'offline') { t.disabled = true; offline = t.id === 'offline'; return start(); }
  if ('onlinename' in d) return saveName();
  if ('close' in d) return closeBox();
  if ('playyes' in d) { closeBox(); return start(true); }
  if ('modfix' in d) {                                      // the button in the warning about a mod that doesn't match
    closeBox(); const r = await call('mod_fix');
    if (r.start) return start();
    if (r.tab) { tab = r.tab; draw(true); if (r.goes_in) say('Press Play online again when the mod is in your game'); }
    return;
  }
  if (d.offer) { closeBox(); return call('mod_answer', offered, d.offer); }
  if ('modget' in d) return getBox();
  if ('modgo' in d) { closeBox(); return call('mod_get'); }
  if (d.modyes) { closeBox(); return call(d.modyes, true); }
  if (d.restore) { closeBox(); const r = await call('restore', d.restore); if (!r.error) say(DONE.restore); return; }
  if ('custom' in d) return customBox();
  if ('aside' in d) { closeBox(); return doAct('set_rosters_aside'); }
  if (d.copy) { closeBox(); const r = await call('copy_saves', d.copy); if (!r.error) say(DONE.copy_saves); return; }
  if (d.nvidia) return call('use_nvidia', d.nvidia);
  if (d.dlss5) return call('use_dlss5', d.dlss5);
  if (d.key) { waitKey = waitKey === d.key ? null : d.key; return draw(true); }
  if (d.go) { waitKey = null; tab = d.go; draw(true); if (S.custom_roster && !told && ready() && !S.running && TOOLS.includes(tab)) customBox(); return; }
  if (d.act) return doAct(d.act, d.value);
  if ('copylog' in d) { await navigator.clipboard.writeText($('#modal pre').textContent).then(() => say('The log is copied'), () => say('Windows did not let ICEHOUSE copy it. Select the text and press Ctrl+C.', true)); return; }
  if (d.set === 'cap' || d.set === 'frames') return call('set_engine', d.set, +d.value);
  if (d.prosize) return call('set_pro_size', d.prosize);
  if (d.set === 'priority') return call('set_priority', d.value);
  if (d.set) return call('set_engine', d.set, d.value);
  if (d.switch) return call('set_engine', d.switch, !t.classList.contains('on'));
  if (d.pref) return call('set_pref', d.pref, !t.classList.contains('on'));
});
addEventListener('change', async (e) => {
  const t = e.target, v = t.value; t.blur();
  if (t.id === 'language') return call('set_engine', 'language', v);
  if (t.id === 'sharpen') return call('set_engine', 'sharpen', +v);
  if (t.dataset.dead) return call('set_dead', t.dataset.dead, +v);
  if (t.id === 'copy') { if (v !== '+add') return call('pick_game', v); await refresh(true); return call('choose_game'); }
  if (t.id !== 'engine') return;
  if (v === '+get') return call('get_engine');
  if (v !== '+add') {
    const r = await call('pick_engine', v);
    if (r.copy) box('Copy your saves?', '<p>This engine has no NHL 24 saves yet. You can copy the ones from another engine. Nothing is taken away there. Later you find this under Restore a save.</p>', copyButtons(r.copy));
    return;
  }
  await refresh(true);
  box('Add an engine', "<p>Play with another engine you have: ICEHOUSE's own build or a shadPS4 emulator. It stays where it is, and its saves and settings stay its own.</p>", '<button class="btn main" data-add="0">Choose its folder</button><button class="btn" data-add="1">Choose its exe</button>');
});
addEventListener('click', (e) => { const t = e.target.closest('[data-add]'); if (t) { closeBox(); call('add_engine', t.dataset.add === '1'); } });
addEventListener('input', (e) => { if (e.target.type === 'range') { const r = e.target, unit = r.dataset.dead ? '' : '%'; r.style.setProperty('--f', 100 * (r.value - r.min) / (r.max - r.min) + '%'); r.nextElementSibling.textContent = r.value + unit; } });
addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#modal').hidden) closeBox(); });
for (const kind of ['mouseover', 'focusin']) addEventListener(kind, (e) => { const m = e.target.closest?.('.mi'); if (m && +m.dataset.menu !== menu) { menu = +m.dataset.menu; document.querySelectorAll('.mi').forEach((x) => x.classList.toggle('on', x === m)); } });
const begin = () => { refresh(true); setInterval(() => refresh().then(() => { look(); liveLook(); F.poll(); A.poll(); }).catch(() => {}), 1000); };
if (window.pywebview?.api?.state) begin(); else addEventListener('pywebviewready', begin, { once: true });
}

addEventListener('click', async (e) => { if (!e.target.closest('[data-shaderclear]')) return; const r = await call('shader_clear'); closeBox(); if (!r.error) say(DONE.shader_clear_now); });
