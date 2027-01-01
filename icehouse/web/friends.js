// The Friends tab: CrossCreaseNet's friends and chat. api.friends(op, fields) goes from this PC straight to CrossCrease (icehouse/crosscrease.py).
// app.js gives what the page needs: state() is api.state()'s answer, tab() the tab that is on.
function friendsPage({ state, tab, esc, set, tg, card, box, closeBox, say, draw }) {
  const GAMES = { 'nhl24-icehouse': 'NHL 24 (Ice House)' };
  const DOING = { online: 'in the menus', versus: 'in Online Versus', searching: 'looking for a match', match: 'in a match', chel: 'in World of CHEL' };
  let data = null, wrong = '', peer = null, lines = [], cursor = 0, text = '', nonce = '', query = '', found = null, blocked = null, everyone = null, more = [], pages = 0, asked = 0, looking = false, busy = false, again = false, at = 0, slow = 0, told = false;
  const on = () => !!state()?.friends.on;
  const game = (id) => GAMES[id] || (/^nhl\d+$/.test(id || '') ? `NHL ${id.slice(3)}` : id || '');
  const ago = (s) => { const m = Math.max(1, Math.floor((Date.now() / 1000 - s) / 60)); return m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / 1440)} d`; };
  const doing = (p) => p.status === 'offline' ? (p.lastSeen ? `Offline, last seen ${ago(p.lastSeen)} ago` : 'Offline') : p.status === 'launcher' ? 'In the launcher' : `${game(p.game)}, ${DOING[p.status] || 'online'}`;
  const all = () => data ? [...data.friends, ...data.others, ...data.incoming, ...data.outgoing, ...(found || []), ...(everyone?.online || []), ...more] : [];
  const news = () => data ? data.incoming.length + [...data.friends, ...data.others].reduce((n, p) => n + (p.unread || 0), 0) : 0;
  const mine = (id) => data?.friends.some((p) => p.id === id);

  async function ask(op, fields = {}) {
    let r;
    try { r = await window.pywebview.api.friends(op, fields); } catch { r = { error: 'ICEHOUSE did not answer.' }; }
    return r || {};
  }
  async function poll(now) {                                 // every second from app.js; it only asks when it is time
    if (!on() || !state().friends.id) { data = null; everyone = null; more = []; pages = 0; return; }
    tell();
    const here = tab() === 'friends' && !document.hidden && !state().running;
    if (here && !found && Date.now() - asked >= 30000) players();
    const every = Math.max(slow, here ? (peer ? 3000 : 5000) : 60000);
    if (busy) { again = again || !!now; return; }
    if (!now && !again && Date.now() - at < every) return;
    busy = true; again = false; at = Date.now();
    const who = peer, after = cursor, r = await ask('state', who ? { peer: who.id, after } : {});
    busy = false;
    if (r.error) { wrong = r.error; slow = 30000; } else {
      wrong = ''; slow = 0; data = r;
      if (who && who.id === peer?.id && after === cursor) {   // not the chat that was open before
        const last = lines.length ? lines[lines.length - 1].id : 0;
        lines = [...lines, ...r.messages.filter((m) => m.id > last)].slice(-300); cursor = r.cursor;
      }
      if (peer) peer = all().find((p) => p.id === peer.id) || peer;
    }
    if (tab() === 'friends') show(); else draw(true);
  }
  // Once, before anyone sees the player online. Closed without an answer: nobody does, and the next start asks again.
  function tell() {
    if (told || !state().friends.tell || state().running || document.hidden || !document.querySelector('#modal').hidden) return;
    told = true;
    box('You will show as online', "<p>While ICEHOUSE is open, everyone on CrossCreaseNet can see that you are online, not only your friends. That is so in the menus and in offline games too, so that others can ask you to play.</p><p>You can change this at any time with Show me online on the Friends tab.</p>",
      '<button class="btn main" data-fr="seen">OK, show me online</button><button class="btn" data-fr="unseen">Appear offline</button>', false);
  }
  async function shown(on) {
    closeBox();
    const r = await window.pywebview.api.set_pref('cc_online', on).catch(() => ({ error: 'ICEHOUSE did not answer.' }));
    if (r?.error) say(r.error, true); else say(on ? 'You show as online on CrossCreaseNet' : 'You appear offline on CrossCreaseNet');
    draw(true);
  }
  // Everyone else on CrossCreaseNet: who is online now, and the others by name, 50 more each time the player asks for them.
  async function players(next) {
    if (looking) return;
    looking = true; asked = Date.now();
    const r = await ask('players', { offset: next ? pages * 50 : 0 });
    looking = false;
    if (r.error) { if (next) say(r.error, true); return; }
    everyone = r;
    if (next || !pages) { const have = new Set(more.map((p) => p.id)); more = [...more, ...r.players.filter((p) => !have.has(p.id))]; pages++; }
    if (tab() === 'friends') show();
  }
  function show() {                                          // keep the newest message in sight, unless the player reads older ones
    const c = document.querySelector('.chat'), low = !c || c.scrollHeight - c.scrollTop - c.clientHeight < 40;
    draw(true);
    const d = document.querySelector('.chat'); if (d && low) d.scrollTop = d.scrollHeight;
  }
  async function act(op, fields, done) {
    const r = await ask(op, fields);
    if (r.error) say(r.error, true); else if (done) say(done);
    if (!r.error && op !== 'send') {                         // the lists of everyone say it too, without asking for them again
      const is = { request: r.friends ? 'friend' : 'sent', cancel_request: 'none', respond: fields.accept ? 'friend' : 'none', remove: 'none' }[op];
      for (const p of [...(everyone?.online || []), ...more]) if (is && p.id === fields.peer) p.relation = is;
      if (op === 'block' && everyone) { everyone.online = everyone.online.filter((p) => p.id !== fields.peer); more = more.filter((p) => p.id !== fields.peer); }
    }
    if (!r.error && found && op !== 'search') found = (await ask('search', { query })).players || found;
    await poll(true); show();
    return !r.error;
  }
  async function send() {
    const t = text.trim(); if (!t || !peer) return;
    nonce = nonce || crypto.randomUUID();                    // the same one until it arrived: never stored twice
    const to = peer.id, r = await ask('send', { peer: to, text: t, nonce });
    if (r.error) { say(r.error, true); return; }
    nonce = ''; if (peer?.id === to) text = '';
    at = 0; await poll(true); show();
  }
  function open(id) {
    if (peer?.id === id) return;
    peer = all().find((p) => p.id === id) || null; lines = []; cursor = 0; text = ''; nonce = ''; blocked = null; at = 0;
    show(); poll(true); document.querySelector('#chattext')?.focus();
  }
  const row = (p, more = '') => `<div class="who${peer?.id === p.id ? ' on' : ''}"><button class="wn" data-friend="${esc(p.id)}"><i class="dot${p.status === 'offline' ? '' : ' up'}"></i><span><b>${esc(p.name)}</b><small>${esc(doing(p))}</small></span>${p.unread ? `<i class="tag">${p.unread}</i>` : ''}</button>${more}</div>`;
  const b = (what, id, name, cls = 'btn s') => `<button class="${cls}" data-fr="${what}" data-id="${esc(id)}">${name}</button>`;
  const part = (title, list, buttons) => list.length ? `<div class="lab">${title}</div>${list.map((p) => row(p, buttons?.(p))).join('')}` : '';
  const relation = (p) => p.relation === 'friend' ? '' : p.relation === 'sent' ? b('cancel', p.id, 'Take back') : p.relation === 'received' ? b('yes', p.id, 'Accept') : b('add', p.id, 'Add');
  function others() {                                        // friends and requests have their own place above
    if (!everyone) return '';
    const above = new Set([...data.friends, ...data.incoming, ...data.outgoing].map((p) => p.id)), rest = (l) => l.filter((p) => !above.has(p.id));
    const now = rest(everyone.online), up = new Set(now.map((p) => p.id)), off = rest(more).filter((p) => !up.has(p.id)).map((p) => ({ status: 'offline', ...p }));
    const left = everyone.total - pages * 50;
    return part(`Online now, ${everyone.onlineCount} other${everyone.onlineCount === 1 ? '' : 's'}`, now, relation) + `<div class="lab">All players, ${everyone.registered} registered</div>${off.map((p) => row(p, relation(p))).join('')}`
      + (left > 0 ? `<div class="foot"><button class="btn s" data-fr="more"${looking ? ' disabled' : ''}>Show ${Math.min(left, 50)} more</button></div>` : '');
  }

  function page() {
    if (!state().friends.id) return `<div class="page"><section class="card soon"><h2>Friends</h2><p>CrossCreaseNet is one friends list for several NHL games. You need a CrossCrease ID on this PC. Make one, or sign in, with the CrossCrease launcher. ICEHOUSE then finds it by itself.</p><button class="btn main" data-link="crosscrease">Get the CrossCrease launcher</button></section></div>`;
    const up = data?.friends.filter((p) => p.status !== 'offline') || [], off = data?.friends.filter((p) => p.status === 'offline') || [];
    const list = !data ? `<p class="pp">${wrong ? '' : 'Getting your friends...'}</p>` : found ? part('Found', found, relation) || '<p class="pp">Nobody has that name.</p>'
      : part('Friend requests', data.incoming, (p) => b('yes', p.id, 'Accept') + b('no', p.id, 'Decline')) + part('Online', up) + part('Offline', off) + part('Other chats', data.others) + part('Waiting for an answer', data.outgoing, (p) => b('cancel', p.id, 'Take back'))
        || '<p class="pp">No friends yet. Search for a player by name, or add one from the list.</p>';
    const left = card('Friends', esc(data?.self?.name || ''), `${set('Show me online', state().friends.shown ? 'On: everyone on CrossCreaseNet, not only friends, sees you online while ICEHOUSE is open' : 'Off: you appear offline. When on, everyone on CrossCreaseNet sees you, not only friends', tg('data-pref="cc_online"', state().friends.shown, 'Show me online'))}${wrong ? `<div class="notice bad" role="status"><span>${esc(wrong)}</span></div>` : ''}<div class="row find"><input id="friendname" type="text" maxlength="32" placeholder="Find a player" aria-label="Find a player" value="${esc(query)}"><button class="btn s" data-fr="find">Search</button>${found ? '<button class="btn s" data-fr="clear">Clear</button>' : ''}</div><div class="scroll">${list}${data && !found ? others() : ''}</div>`);
    const can = peer && (data?.peer !== peer.id || data.peerCanSend !== false);
    const chat = blocked ? card('Chat', '', `<p class="pp">You blocked ${esc(blocked.name)}.</p><div class="foot">${b('unblock', blocked.id, 'Unblock')}</div>`) : !peer ? card('Chat', '', '<p class="pp">Choose a player to chat with. Messages go straight from your PC to CrossCrease, which deletes them after 7 days. The Ice House server never gets them.</p>')
      : card(esc(peer.name), esc(doing(peer)), `<div class="scroll chat" role="log" aria-label="Messages">${lines.map((m) => `<p class="${m.mine ? 'me' : ''}"><span>${esc(m.text)}</span><small>${new Date(m.time * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}</small></p>`).join('') || '<p class="none">No messages yet.</p>'}</div>
        <div class="foot"><input id="chattext" type="text" maxlength="240" placeholder="${can ? 'Write a message' : 'This player only takes messages from friends'}" aria-label="Message" value="${esc(text)}"${can ? '' : ' disabled'}><button class="btn" data-fr="send"${can ? '' : ' disabled'}>Send</button></div>
        <div class="foot">${can && state().friends.shown && peer.status !== 'offline' ? b('play', peer.id, 'Ask to play') : ''}${mine(peer.id) ? b('remove', peer.id, 'Remove friend') : [...(data?.outgoing || []), ...(data?.incoming || [])].some((p) => p.id === peer.id) ? '' : b('add', peer.id, 'Add friend')}${b('block', peer.id, 'Block')}</div>`);
    return `<div class="page p-friends">${left}${chat}</div>`;
  }
  const find = async () => {
    query = query.trim(); if (!query) { found = null; return draw(true); }
    const r = await ask('search', { query });
    if (r.error) say(r.error, true); else found = r.players;
    draw(true);
  };
  addEventListener('input', (e) => { if (e.target.id === 'friendname') query = e.target.value; if (e.target.id === 'chattext') { text = e.target.value; nonce = ''; } });
  addEventListener('keydown', (e) => { if (e.key !== 'Enter' || e.isComposing) return; if (e.target.id === 'friendname') find(); if (e.target.id === 'chattext') send(); });
  addEventListener('click', async (e) => {
    const t = e.target.closest('button'); if (!t || t.disabled) return;
    const { friend, fr, id } = t.dataset, name = all().find((p) => p.id === id)?.name || blocked?.name || 'This player';
    if (friend) return open(friend);
    if (!fr) return;
    if (fr === 'find') return find();
    if (fr === 'clear') { found = null; query = ''; return draw(true); }
    if (fr === 'more') return players(true);
    if (fr === 'send') return send();
    if (fr === 'seen' || fr === 'unseen') return shown(fr === 'seen');
    if (fr === 'play') { text = 'Want to play NHL 24 Online Versus on Ice House?'; nonce = ''; return send(); }
    if (fr === 'add') return act('request', { peer: id }, `${name} gets your friend request`);
    if (fr === 'cancel') return act('cancel_request', { peer: id }, 'The request is taken back');
    if (fr === 'yes' || fr === 'no') return act('respond', { peer: id, accept: fr === 'yes' }, fr === 'yes' ? `${name} is your friend now` : 'The request is declined');
    if (fr === 'remove') return box('Remove this friend?', `<p>${esc(name)} is no longer on your friends list, in any game.</p>`, b('remove-yes', id, 'Remove friend', 'btn main'));
    if (fr === 'block') return box('Block this player?', `<p>${esc(name)} can't write to you or invite you any more, in any game. You can unblock them here until you open another chat.</p>`, b('block-yes', id, 'Block', 'btn main'));
    if (fr === 'remove-yes') { closeBox(); return act('remove', { peer: id }, `${name} is removed`); }
    if (fr === 'block-yes') { closeBox(); if (await act('block', { peer: id }, `${name} is blocked`)) { blocked = { id, name }; peer = null; lines = []; cursor = 0; draw(true); } return; }
    if (fr === 'unblock' && await act('unblock', { peer: id }, `${name} is unblocked`)) { blocked = null; draw(true); }
  });
  return { on, page, poll, news };
}
