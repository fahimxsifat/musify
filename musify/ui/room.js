// SPDX-License-Identifier: MIT
// Room for what opens over the page: inside the window, and never on YouTube's player.

const MARGIN = 8; // pixels that stay free around it

// Where something of this size goes when it is wanted at (x, y): there, or as near as it can be.
// Where nothing is high enough for it, it gets the roomiest place and the `height` it can have there.
function roomFor({ x, y, width, height }, view, player) {
  const all = { left: MARGIN, top: MARGIN, right: view.width - MARGIN, bottom: view.height - MARGIN };
  const places = !player ? [all] : [
    { ...all, right: player.left - MARGIN }, { ...all, left: player.right + MARGIN },
    { ...all, bottom: player.top - MARGIN }, { ...all, top: player.bottom + MARGIN },
  ];
  const spots = places.filter((place) => place.right - place.left >= width).map((place) => ({
    x: Math.max(place.left, Math.min(x, place.right - width)),
    y: Math.max(place.top, Math.min(y, place.bottom - height)),
    height: Math.min(height, place.bottom - place.top),
  }));
  const away = (spot) => Math.hypot(spot.x - x, spot.y - y);
  return spots.sort((a, b) => b.height - a.height || away(a) - away(b))[0] || { x: all.left, y: all.top, height };
}
