// The player's account on the Multiplayer tab: their CrossCrease ID (icehouse/account.py). It is there once the server says that accounts are
// on and the launcher has the server's certificate.
function accountPart({ state, esc, set, call, say, draw }) {
  const o = () => state().online;
  const only = () => o().account || (o().accounts && o().news.accounts.needed);          // no plain player name to type then
  const LABEL = { name: ['Player name', 16], invite: ['Invite code', 64] }, typed = {};
  const TIP = 'Add a password or Discord to your CrossCrease ID in the CrossCrease launcher. If you lose the ID, you lose this account too';
  let busy = false, asked = [];             // what the server wanted to know at the last try
  function row(off) {
    const btn = (what, name) => `<button class="btn s" data-acc="${what}"${off || busy ? ' disabled' : ''}>${name}</button>`;
    if (o().account) return set('Account', `You are signed in with your CrossCrease ID. ${TIP}`, `<div class="row"><b>${esc(o().name)}</b>${btn('out', 'Sign out')}</div>`);
    if (!o().accounts) return '';
    const why = o().news.accounts.needed ? 'This server needs one to play online' : 'Play under your CrossCrease name';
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
  return { row, only };
}
