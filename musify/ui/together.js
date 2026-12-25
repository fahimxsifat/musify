// SPDX-License-Identifier: MIT
// The window for listening together: a party is started or joined there, and it shows who is in it.

const invitation = (code) => bare(tr('Listen along with me in Musify! Choose “Listen together” in its menu, and enter {code}', { code }));

// What the listener should know about the party, if there is anything.
function partyNews() {
  const { role, lead, leader, online, apart } = party;
  if (!online) return tr('No connection to the others. Musify keeps trying.');
  if (role === 'host') return player.track ? null : tr('Play something, and everybody hears it.');
  if (lead.file) return tr('{name} is playing a file that only they have. The next song is for everybody again.', { name: leader.name });
  if (!lead.track) return tr("{name} hasn't started any music yet.", { name: leader.name });
  return apart ? tr('You paused only for yourself. Press play to hear what the others hear.') : null;
}

function personLine(person, i) {
  const me = person.id === party.me.id;
  const about = i === 0 ? me ? tr('You lead') : tr('Leads') : me ? tr('You') : '';
  return h('li', h('i.initial', { aria: { hidden: true } }, Array.from(person.name)[0].toUpperCase()), h('span.name', { dir: 'auto' }, person.name), h('span.quiet-text', about),
    party.role === 'host' && !me && iconButton(tr('Remove {name} from the party', { name: person.name }), 'x', () => party.remove(person.id), { size: 16 }));
}

// ---- its three faces. Each gives its parts, what to do when something has changed, and what the keyboard is on at first.

function partyDoor() {
  const { settings } = store;
  const name = h('input', {
    value: settings.partyName || HANDED.name, dir: 'auto', maxLength: 40, spellcheck: false, autocomplete: 'off', aria: { label: tr('Your name') },
    onkeydown: (event) => { if (event.key === 'Enter' && code.value.trim()) { event.preventDefault(); join(); } },
  });
  const code = h('input', { dir: 'auto', placeholder: tr('Code or invitation'), maxLength: 500, spellcheck: false, autocomplete: 'off', aria: { label: tr('Code or invitation') }, oninput: () => say('') });
  const wrong = h('p.wrong', { role: 'alert', hidden: true });
  const say = (text) => { wrong.textContent = text; wrong.hidden = !text; placeQuestion(); };
  const myName = () => { store.set('partyName', name.value.trim()); return name.value; };
  // A party is heard here, not on a TV.
  const begin = () => { casting.leave(); party.start(myName(), { server: settings.partyServer || null }); };
  const join = () => {
    const found = codeIn(code.value);
    if (found) { casting.leave(); party.join(found, myName()); } else { say(tr('There is no code in that. One looks like K7PM-2QXD.')); code.focus(); }
  };
  const start = h('button.strong.wide', { type: 'submit' }, tr('Start a party'));
  return {
    parts: [
      h('p', tr('You and your friends hear the same songs at the same moment, each in their own Musify.')),
      h('form', { onsubmit: (event) => { event.preventDefault(); begin(); } }, h('label', h('span', tr('Your name')), name), start),
      h('div.or', tr('or join one')),
      h('form.join', { onsubmit: (event) => { event.preventDefault(); join(); } }, code, h('button.pill', { type: 'submit' }, tr('Join'))),
      wrong,
    ],
    first: () => (name.value ? start : name), say,
  };
}

function partySearch() {
  const cancel = h('button.quiet', { type: 'button', onclick: () => party.leave() }, tr('Cancel'));
  return { parts: [h('p.searching', tr('Looking for the party {code}…', { code: party.code.split('@')[0] })), h('div.answers', cancel)], first: () => cancel };
}

function partyRoom(close) {
  const hosting = party.role === 'host';
  const [letters, service] = party.code.split('@');
  const people = h('ul.people', { aria: { live: 'polite' } });
  const news = h('p.party-news', { role: 'status' });
  const who = hosting ? switchLine(tr('Everybody can choose the music'), (on) => party.setOpen(on)) : h('p');
  const invite = h('button.pill', { type: 'button', onclick: () => { desk.copy(invitation(party.code)); toast(tr('Invitation copied')); } }, tr('Copy invitation'));
  const done = h('button.strong', { type: 'button', onclick: () => close() }, tr('Done'));
  let shown = null;
  const refresh = () => {
    const key = JSON.stringify(party.people);
    if (key !== shown) {
      const held = people.contains(document.activeElement);
      refill(people, party.people.map(personLine));
      if (held) done.focus();
    }
    shown = key;
    news.textContent = partyNews() || '';
    news.hidden = !news.textContent;
    if (hosting) who.show(party.lead.open); else who.textContent = party.lead.open ? tr('Everybody can choose the music.') : tr('Only {name} chooses the music.', { name: party.leader.name });
  };
  return {
    parts: [
      h('div.invitation', h('div.party-code', letters, service && h('small', { dir: 'auto' }, `@${service}`)), invite),
      news, people, who,
      h('p.quiet-text', tr('{service} passes on what your computers tell each other. It is encrypted, so nobody else can read it.', { service: party.service })),
      h('div.answers', h('button.quiet', { type: 'button', onclick: () => { close(); party.leave(); } }, hosting ? tr('End the party') : tr('Leave the party')), done),
    ],
    refresh, first: () => (hosting && party.people.length === 1 ? invite : done),
  };
}

let partyWindow = null; // {say} while it is open

function listenTogether() {
  const watch = new AbortController();
  openDialog(tr('Listen together'), (dialog, close) => {
    const kindNow = () => ({ host: 'room', guest: 'room', joining: 'search' })[party.role] || 'door';
    const place = h('div');
    const door = partyDoor(); // it keeps what was typed
    let kind = null;
    let face = door;
    const refresh = () => {
      const now = kindNow();
      if (now === 'room' && !party.lead) return; // in a moment
      if (now !== kind) {
        kind = now;
        face = kind === 'door' ? door : kind === 'search' ? partySearch() : partyRoom(close);
        refill(place, face.parts);
        if (dialog.isConnected) face.first().focus();
      }
      face.refresh?.();
      placeQuestion();
    };
    for (const news of ['party', 'player']) store.addEventListener(news, refresh, { signal: watch.signal });
    refresh();
    put(dialog, [h('h2', tr('Listen together')), place]);
    partyWindow = door;
    return face.first();
  }).then(() => { watch.abort(); partyWindow = null; });
}

// Why there is no party belongs next to the code, where it can be corrected.
function tellAboutParty(text, about) {
  if (partyWindow && !party.role) partyWindow.say(text);
  else if (!partyWindow || about !== 'people') toast(text);
}

// ---- in the bar, while others may listen along

function partyButton() {
  const many = h('b', { aria: { hidden: true } });
  const button = iconButton(tr('Listen together'), 'users', listenTogether, { aria: { haspopup: 'dialog' } });
  button.classList.add('party');
  button.append(many);
  const refresh = () => {
    const { people, role, me, online } = party;
    button.hidden = !party.lead;
    if (button.hidden) return;
    const others = people.filter((person) => person.id !== me.id);
    let says = role === 'host' ? tr('Nobody is listening along yet') : tr('Listening together');
    if (others.length) says = tr('Listening together with {name}', { name: others[0].name });
    if (others.length > 1) says = plural(others.length, 'Listening together with {n} other', 'Listening together with {n} others');
    redraw(button, online ? says : tr('Listening together: no connection'), 'users');
    button.classList.toggle('offline', !online);
    many.textContent = number(people.length);
  };
  store.addEventListener('party', refresh);
  refresh();
  return button;
}
