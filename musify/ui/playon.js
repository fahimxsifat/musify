// SPDX-License-Identifier: MIT
// Where the music plays: on this computer or on a TV. The button for that, the little window behind it, and the question
// for the code that links a TV. How the music gets there is in casting.js.

const castButtonName = () => {
  const { on, calling, missing, name: tv } = casting;
  if (calling) return tr('Connecting to {tv}', { tv });
  if (missing && on) return tr('Looking for {tv}', { tv });
  return on ? tr('Playing on {tv}', { tv }) : tr('Play on a TV');
};

function castButton() {
  const button = iconButton('', 'cast', () => playOn(button), { aria: { haspopup: 'dialog' } });
  button.classList.add('cast');
  const refresh = () => {
    redraw(button, castButtonName(), 'cast');
    button.setAttribute('aria-pressed', casting.on);
    button.classList.toggle('busy', casting.calling || casting.missing);
  };
  store.addEventListener('casting', refresh);
  refresh();
  return button;
}

// On the cover, which is there instead of the video.
function onTvChip() {
  const name = h('span', { dir: 'auto' });
  const chip = h('button.on-tv', { type: 'button', aria: { haspopup: 'dialog' }, onclick: () => playOn(chip) }, icon('cast', 16), name);
  const refresh = () => {
    chip.hidden = !casting.on;
    if (casting.on) name.textContent = casting.name;
  };
  store.addEventListener('casting', refresh);
  refresh();
  return chip;
}

function playOn(button = [...document.querySelectorAll('#bar .cast, #bar .more')].find((one) => one.checkVisibility())) {
  const places = h('div', { role: 'radiogroup', aria: { label: tr('Play on') } });
  const hint = h('p.hint', { role: 'status' });
  const looking = h('i.spinner');
  const sheet = openSheet(tr('Play on'), button, { end: true }, h('h3', tr('Play on'), looking), h('div.outlets', places, hint), h('hr'),
    h('button.tune', { type: 'button', onclick: linkTv }, icon('plus', 18), h('span', tr('Link with a TV code…'))));
  if (!sheet) return;
  const place = ({ name, note = '', picture, chosen, run, off = false }) => h('button.tune', {
    type: 'button', role: 'radio', aria: { checked: chosen, label: name, description: note }, disabled: off, onclick: run,
  }, icon(picture, 20), h('span', h('bdi', name), note && h('small', note)));
  const refresh = () => {
    const held = document.activeElement?.closest('[data-tv]')?.dataset.tv;
    const together = !!party.role;
    refill(places,
      place({ name: tr('This computer'), picture: 'monitor', chosen: !casting.on, run: () => { menus.close(); casting.leave(); } }),
      casting.tvs.map((tv) => {
        const here = sameTv(tv, casting.tv);
        const absent = casting.isThere(tv) === false ? tv.devices.length ? tr('Not found in your network') : tr("YouTube isn't open there") : '';
        const note = !here ? absent : casting.calling ? tr('Connecting…') : casting.missing ? tr('Looking for it…') : '';
        return h('div.outlet', { data: { tv: tv.id ?? tv.devices[0] } },
          place({ name: tv.name, note, picture: 'tv', chosen: here && casting.on, off: together, run: () => { if (here && casting.on) menus.close(); else casting.connect(tv); } }),
          casting.known.some((own) => sameTv(own, tv)) && iconButton(tr('Forget {name}', { name: tv.name }), 'x', () => casting.forget(tv), { size: 16 }));
      }));
    looking.hidden = !casting.looking;
    hint.textContent = together ? tr('Not while you listen together.') : casting.problem ? explain(casting.problem) : casting.tvs.length ? ''
      : casting.looking ? tr('Looking for TVs in your network…') : tr('No TV found in your network. You can also link one with a code.');
    if (held) [...places.children].find((one) => one.dataset.tv === held)?.firstChild.focus();
    sheet.settle();
  };
  for (const news of ['casting', 'party']) store.addEventListener(news, refresh, { signal: sheet.closed });
  if (!party.role) casting.look();
  refresh();
}

function linkTv() {
  openDialog(tr('Link with a TV'), (dialog, close) => {
    const code = h('input', {
      dir: 'ltr', placeholder: '123 456 789 012', maxLength: 40, inputMode: 'numeric', spellcheck: false, autocomplete: 'off', aria: { label: tr('TV code') }, oninput: () => say(''),
    });
    const wrong = h('p.wrong', { role: 'alert', hidden: true });
    const say = (text) => { wrong.textContent = text; wrong.hidden = !text; placeQuestion(); };
    const connect = h('button.strong', { type: 'submit' }, tr('Connect'));
    let asking = false;
    const ask = async () => {
      if (asking) return;
      asking = true;
      connect.textContent = tr('Connecting…');
      try {
        const tv = await casting.link(code.value);
        if (dialog.isConnected) { close(); casting.connect(tv, true); }
      } catch (problem) {
        say(explain(problem));
        code.focus();
        code.select();
      }
      asking = false;
      connect.textContent = tr('Connect');
    };
    put(dialog, [h('form', { onsubmit: (event) => { event.preventDefault(); ask(); } },
      h('h2', tr('Link with a TV')), h('p', tr('Open YouTube on your TV and choose Settings → Add a device. The code that it shows belongs here.')),
      h('label', h('span', tr('TV code')), code), wrong,
      h('div.answers', h('button.quiet', { type: 'button', onclick: () => close() }, tr('Cancel')), connect))]);
    return code;
  });
}
