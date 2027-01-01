// The player's account on the Multiplayer tab: their CrossCrease ID (icehouse/account.py). It is there once the server says that accounts are
// on and the launcher has the server's certificate.
function accountPart({ state, esc, set, call, say, draw, tab, box, closeBox }) {
  const o = () => state().online;
  const only = () => o().account || (o().accounts && o().news.accounts.needed);          // no plain player name to type then
  const LABEL = { name: ['Player name', 16], invite: ['Invite code', 64] }, typed = {};
  const TIP = 'Add a password or Discord to your CrossCrease ID afterwards. If you lose the ID, you lose this account too';
  let safe = null, looked = 0, looking = false, waiting = false;      // what CrossCrease says: { password, discord }
  let busy = false, asked = [];             // what the server wanted to know at the last try
  // A player who loses the PC and has neither a password nor Discord can't get the ID back. We suggest it, as CrossCrease asked; nobody has to.
  const BOTH = '<button class="btn main" data-safe="discord">Connect Discord</button><button class="btn" data-safe="password">Set a password</button>';
  async function poll() {                   // from app.js, every second; it asks once, and again a minute after no answer
    if (waiting && !document.querySelector('#modal [data-safe="stop"]')) call('account_discord_stop');       // the box was closed
    if (!o().account) { safe = null; looked = 0; return; }
    if (safe || looking || state().running || document.hidden || !['play', 'multi'].includes(tab()) || Date.now() - looked < 60000) return;
    looking = true; looked = Date.now();
    let r; try { r = await window.pywebview.api.account_safety(); } catch { r = { error: 1 }; } finally { looking = false; }
    if (r.error || !o().account) return;
    safe = r; draw(true);
    if (!safe.password && !safe.discord && !o().safety_asked && document.querySelector('#modal').hidden) {
      box('Keep your account', "<p>Your CrossCrease ID is only on this PC. If you lose the PC, you lose the ID and your Ice House account with it.</p><p>Connect Discord or set a password, and you can sign in on another PC. CrossCrease keeps it, the Ice House server never sees it. You can also do this later, on the Multiplayer tab.</p>", BOTH);
      call('set_pref', 'safety_asked', true);
    }
  }
  function safety(off) {
    if (!safe) return '';
    const have = [safe.discord && `Discord (${esc(safe.discord)})`, safe.password && 'a password'].filter(Boolean);
    const btn = (what, name) => `<button class="btn s" data-safe="${what}"${off || waiting ? ' disabled' : ''}>${name}</button>`;
    return set('Get back in on another PC', have.length ? `Your CrossCrease ID has ${have.join(' and ')}. To change or remove it, use the CrossCrease launcher` : '<b class="warn">No password or Discord yet.</b> If you lose this PC, you lose your account',
      `<div class="row">${safe.discord ? '' : btn('discord', 'Connect Discord')}${safe.password ? '' : btn('password', 'Set a password')}</div>`);
  }
  const passwordBox = () => box('Set a password', '<p>For your CrossCrease ID, 8 to 128 characters. It goes straight to CrossCrease and is not saved on this PC. Nobody can send it to you again, so write it down.</p><div class="pw"><input id="ccpw" type="password" maxlength="128" autocomplete="new-password" placeholder="Password" aria-label="Password"><input id="ccpw2" type="password" maxlength="128" autocomplete="new-password" placeholder="Again" aria-label="Password again"></div><p id="ccpwno" class="pp err" role="alert"></p>', '<button class="btn main" data-safe="save">Set password</button>');
  const askPassword = () => { passwordBox(); document.querySelector('#ccpw').focus(); };
  async function connect() {
    if (waiting) return;
    waiting = true; draw(true);
    box('Connect Discord', '<p>Your browser opens Discord. Allow CrossCrease there, then come back here. CrossCrease only gets your Discord name and number.</p>', '<button class="btn" data-safe="stop">Cancel</button>', false);
    let r; try { r = await call('account_discord'); } finally { waiting = false; if (document.querySelector('#modal [data-safe="stop"]')) closeBox(); draw(true); }
    if (r.discord) { safe = { ...(safe || { password: false }), discord: r.discord }; draw(true); say(`Discord is connected: ${r.discord}`); }
  }
  async function save(button) {
    const one = document.querySelector('#ccpw'), two = document.querySelector('#ccpw2'), no = document.querySelector('#ccpwno');
    no.textContent = one.value.length < 8 ? 'Use at least 8 characters.' : one.value !== two.value ? 'The two are not the same.' : '';
    if (no.textContent) return;
    button.disabled = true;
    const r = await window.pywebview.api.account_password(one.value).catch(() => ({ error: 'ICEHOUSE did not answer.' }));
    if (r.error) { no.textContent = r.error; button.disabled = false; return; }
    one.value = two.value = ''; closeBox(); safe = { ...(safe || { discord: '' }), password: true }; draw(true); say('Your CrossCrease ID has a password now');
  }
  addEventListener('click', (e) => {
    const t = e.target.closest('[data-safe]'), what = t?.dataset.safe; if (!t || t.disabled) return;
    if (what === 'password') askPassword(); else if (what === 'discord') connect(); else if (what === 'save') save(t); else call('account_discord_stop');
  });
  addEventListener('keydown', (e) => { if (e.key === 'Enter' && ['ccpw', 'ccpw2'].includes(e.target.id)) document.querySelector('[data-safe="save"]')?.click(); });
  function row(off) {
    const btn = (what, name) => `<button class="btn s" data-acc="${what}"${off || busy ? ' disabled' : ''}>${name}</button>`;
    if (o().account) return set('Account', 'You are signed in with your CrossCrease ID', `<div class="row"><b>${esc(o().name)}</b>${btn('out', 'Sign out')}</div>`) + safety(off);
    if (!o().accounts) return '';
    const why = (o().news.accounts.needed ? 'This server needs one to play online. ' : '') + 'You play under your CrossCrease name, and it stays';
    const fields = asked.map((k) => `<input type="text" data-accin="${k}" maxlength="${LABEL[k][1]}" placeholder="${LABEL[k][0]}" aria-label="${LABEL[k][0]}" value="${esc(typed[k] || '')}"${off || busy ? ' disabled' : ''}>`).join('');
    return state().friends.id ? set('Account', `${why}. You do this once, then Play signs you in. ${TIP}`, `<div class="row">${fields}${btn('in', busy ? 'Signing in...' : 'Sign in with CrossCrease')}</div>`)
      : set('Account', `${why}. Join with a name in the CrossCrease launcher, then come back here`, `<div class="row"><button class="btn s" data-link="crosscrease">Get the CrossCrease launcher</button><button class="btn s" data-link="crosscreasenet">About</button></div>`);
  }
  addEventListener('input', (e) => { const k = e.target.dataset?.accin; if (k) typed[k] = e.target.value; });
  addEventListener('click', async (e) => {
    const t = e.target.closest('[data-acc]'); if (!t || t.disabled || busy) return;
    if (t.dataset.acc === 'out') { const r = await call('account_sign_out'); if (!r.error) say('You are signed out'); return; }
    busy = true; draw(true);
    let r;
    try { r = await call('account_sign_in', typed.name || '', typed.invite || ''); if (r.ask && !asked.includes(r.ask)) asked.push(r.ask); } finally { busy = false; draw(true); }
    if (r.error) return;
    asked = []; delete typed.name; delete typed.invite;
    say(`You are signed in as ${o().name}`);
  });
  return { row, only, poll };
}
