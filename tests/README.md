# The tests

| Folder | What it tests | How to run it |
| --- | --- | --- |
| `tests/*.py` | the catalogue, the library, files, media controls | `make test` |
| `tests/ui` | the player and the queue, in Node | `make test` |
| `tests/gui` | the real window, over recorded pages, with stand-ins for YouTube's player, an account at YouTube Music, the message service, a friend who listens along, a phone, and TVs | `xvfb-run -a dbus-run-session -- python3 -m pytest tests/gui` |
| `tests/gnome` | the program on a real GNOME desktop without a monitor | `dbus-run-session -- python3 -m pytest tests/gnome` |
| `tests/network` | music on real servers (a NAS, a cloud, a server with SFTP), what happens when one of them hangs, and TVs that announce themselves in a real network | in a container |
| `tests/updating` | installing a new version over an older one that is in use, and updates from a place online | in a container |

`tests/gnome` tries the installed program with `MUSIFY=/usr/bin/musify`.

None of the first four use the internet. `tests/fixtures` has the recorded pages of the catalogue.

On Fedora they need: `python3-pytest nodejs xorg-x11-server-Xvfb xdotool playerctl pipewire-pulseaudio pulseaudio-utils wireplumber`, and
`gnome-shell gnome-settings-daemon nautilus` for `tests/gnome`.

## In a container

The last two install servers and packages and change settings all over the system, so they run in a container that is thrown away
afterwards. `tests/container.sh` runs any of the groups that way, in a Fedora that has nothing but what it installs: `quick`,
`windows`, `gnome`, `network` or `updating`. GitHub does the same with every change, in every Fedora that people use.

```bash
podman run --rm --init --privileged --shm-size 1g -v .:/source:ro,Z -w /source -e THROWAWAY=yes registry.fedoraproject.org/fedora:45 bash tests/container.sh network
```

`updating` begins with the package that was online before this version. With `-e OLDER=/source/dist/musify-1.8.0-1.noarch.rpm` it
begins with that one.
