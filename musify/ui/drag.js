// SPDX-License-Identifier: MIT
// Dragging songs onto a playlist, into the queue, or to another place in a list.

const FAR_ENOUGH = 6; // pixels, so that a click with an unsteady hand stays a click
const EDGE = 56;

// element → { over(load, event) → whether it takes them, leave(), drop(load, event) }
const landings = new WeakMap();

function landingAt(event, load) {
  let element = document.elementFromPoint(event.clientX, event.clientY);
  for (; element; element = element.parentElement) {
    const landing = landings.get(element);
    if (landing && landing.over(load, event)) return landing;
  }
  return null;
}

// Call on pointerdown. `lift()` is asked for { tracks, label, from } once the drag really begins.
function mayDrag(press, lift) {
  if (press.button !== 0 || press.pointerType === 'touch') return;
  const watching = new AbortController();
  const { signal } = watching;
  let load = null;
  let ghost = null;
  let landing = null;
  let last = press;
  let frame = 0;

  const leave = (next = null) => { if (landing && landing !== next) landing.leave(); landing = next; };
  const stop = () => {
    watching.abort();
    cancelAnimationFrame(frame);
    ghost?.remove();
    document.body.classList.remove('dragging');
    leave();
  };
  const scrollAtEdges = () => {
    const scroller = document.elementFromPoint(last.clientX, last.clientY)?.closest('.page, .scroll');
    if (scroller) {
      const box = scroller.getBoundingClientRect();
      const up = last.clientY - box.top;
      const down = box.bottom - last.clientY;
      if (up < EDGE) scroller.scrollTop -= (EDGE - up) / 4;
      else if (down < EDGE) scroller.scrollTop += (EDGE - down) / 4;
    }
    frame = requestAnimationFrame(scrollAtEdges);
  };

  addEventListener('pointermove', (event) => {
    last = event;
    if (!load) {
      if (Math.hypot(event.clientX - press.clientX, event.clientY - press.clientY) < FAR_ENOUGH) return;
      load = lift();
      if (!load) { stop(); return; }
      ghost = h('div.ghost', icon('music', 16), h('span', load.label));
      document.body.append(ghost);
      document.body.classList.add('dragging');
      frame = requestAnimationFrame(scrollAtEdges);
    }
    event.preventDefault();
    ghost.style.transform = `translate(${event.clientX + 14}px, ${event.clientY + 10}px)`;
    leave(landingAt(event, load));
    ghost.classList.toggle('welcome', !!landing);
  }, { signal });

  addEventListener('pointerup', (event) => {
    const target = load && landingAt(event, load);
    if (load) addEventListener('click', (click) => { click.stopPropagation(); click.preventDefault(); }, { capture: true, once: true, signal: AbortSignal.timeout(50) });
    const dropped = load;
    stop();
    target?.drop(dropped, event);
  }, { signal });

  addEventListener('pointercancel', stop, { signal });
  addEventListener('keydown', (event) => { if (event.key === 'Escape') { event.stopPropagation(); stop(); } }, { signal, capture: true });
}
