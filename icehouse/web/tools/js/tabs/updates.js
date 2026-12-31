// Updates: today's NHL rosters and lines into the game (every roster file, backed up).
import { html, cls } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Empty, Tag, Toggle } from '../ui.js';
import { Settings, State } from './common.js';
import { Code } from '../rail.js';

export const tip = 'Check for updates looks at NHL.com and the AHL. Nothing is written until you press Update my game.';

const KIND_TONE = { Trade: 'accent', 'Called up': 'info', 'Sent down': 'info', Number: 'game', Left: 'caution', 'Not in game': 'bad' };

function RosterUpdate({ r }) {
  return html`<${Card} title="Rosters and lines" className=${cls("up-roster", r.rows.length > 0 && "grow")} aside=${r.last}>
    <div class="card-body">
      <${State} s=${r.state}/>
      ${r.checked && html`<div class="up-counts">${r.counts.map((c) => html`<div key=${c.label}><b>${c.value}</b><span>${c.label}</span></div>`)}</div>`}
    </div>
    ${r.rows.length > 0 && html`<div class="card-body scroll up-list">
      ${html`<div class="list">${r.rows.map((x) => html`<div key=${x.id} class=${cls('up-row', x.off && 'off')}>
            <${Tag} tone=${KIND_TONE[x.kind]}>${x.kind}<//>
            <span class="up-name"><b>${x.name}</b><span class="faint">${x.detail}</span></span>
            <span class="up-teams">${x.from && html`<${Code} team=${x.from} small/>`}${x.to && html`<span class="up-arrow">›</span><${Code} team=${x.to} small/>`}</span>
          </div>`)}</div>`}
    </div>`}
    <div class="card-foot">
      <${Button} kind="primary" disabled=${!r.can_apply} onClick=${() => call('update_apply')} title=${r.apply_why || ''}>${r.apply_text}<//>
      <${Button} disabled=${!r.can_check} onClick=${() => call('update_check')}>Check for updates<//>
      <span class="sp"></span>
      <${Settings} items=${r.settings.filter((x) => x.key !== 'up_auto')}/>
    </div>
  <//>`;
}

export default function Updates() {
  const s = useSlice('updates'), mine = useSlice('mine'), save = useSlice('save');
  if (!s) return null;
  return html`<div class="lc-stack up-only"><${RosterUpdate} r=${s.roster}/>
    <${Card} title="Your edits stay" className="up-keep"><div class="card-body small-note">
      ${mine && html`<${Toggle} on=${mine.on} onChange=${(on) => call('mine_keep', on)}>Put my own edits back after an update<//>`}
      <p>${mine && mine.items.length ? `${mine.items.length} of your edits are kept. When an update or new ratings overwrite one, it goes back in the same go.` : 'Trades, numbers, ratings and lines you save yourself are kept, and go back by themselves when an update overwrites them.'}
        ${' '}Put back the game's roster (Roster or Lines) takes everything off again.</p>
      ${mine && mine.missing > 0 && html`<${Button} small disabled=${save && (save.busy || save.edits_count > 0)} onClick=${() => call('mine_put_back')}>Put ${mine.missing} missing ${mine.missing === 1 ? 'edit' : 'edits'} back now<//>`}
    </div><//>
    <${Card} title="X-Factors" className="up-keep"><div class="card-body small-note">
      ${mine && html`<${Toggle} on=${!!mine.xoff} disabled=${!!(save && save.busy)} onChange=${(on) => call('xfactors', on)}>X-Factors off for every player<//>`}
      <p>Offline too. Saved rosters, and Franchise and Be a Pro saves you already started, keep their own. It stays the last step after every update, and one click brings X-Factors back. While it is on, the game starts offline, unless the server gives every player the same roster.</p>
    </div><//>
  </div>`;
}
