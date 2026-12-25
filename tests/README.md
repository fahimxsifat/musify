# The tests

| Folder | What it tests | How to run it |
| --- | --- | --- |
| `tests/*.py` | the catalogue, the library, files, media controls | `make test` |
| `tests/ui` | the player and the queue, in Node | `make test` |
| `tests/gui` | the real window, over recorded pages, with stand-ins for YouTube's player, an account at YouTube Music, the message service, a friend who listens along, a phone, and TVs | `xvfb-run -a dbus-run-session -- python3 -m pytest tests/gui` |
| `tests/gnome` | the program on a real GNOME desktop without a monitor | `dbus-run-session -- python3 -m pytest tests/gnome` |
| `tests/network` | music on real servers (a NAS, a cloud, a server with SFTP), what happens when one of them hangs, and TVs that announce themselves in a real network | below |
| `tests/updating` | installing a new version over an older one that is in use, and updates from a place online | below |

`tests/gnome` tries the installed program with `MUSIFY=/usr/bin/musify`.

None of the first four use the internet. `tests/fixtures` has the recorded pages of the catalogue.

On Fedora they need: `python3-pytest nodejs xorg-x11-server-Xvfb xdotool playerctl pipewire-pulseaudio pulseaudio-utils wireplumber`, and
`gnome-shell gnome-settings-daemon nautilus` for `tests/gnome`.

## Other computers

This test installs servers and changes settings all over the system, so it runs in a container that is thrown away afterwards.

```bash
podman run --rm --init --privileged -v .:/source:ro,Z -w /source -e THROWAWAY=yes registry.fedoraproject.org/fedora:45 bash tests/network/run.sh
```

## Updating

This test installs and removes packages, so it runs in a container that is thrown away afterwards. Try it with every Fedora that
people use, before a new version goes online. `OLDER` is the package that people have now.

```bash
podman run --rm --init --privileged -v .:/source:ro,Z -w /source -e THROWAWAY=yes -e OLDER=/source/dist/trilby-1.0.0-1.noarch.rpm registry.fedoraproject.org/fedora:45 bash -c "dnf -y install python3-pytest make rpm-build rpm-sign createrepo_c dbus-daemon dbus-tools xorg-x11-server-Xvfb playerctl pipewire-pulseaudio wireplumber && python3 -m pytest -x -p no:cacheprovider tests/updating"
```
