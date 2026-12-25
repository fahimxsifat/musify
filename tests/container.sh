#!/bin/bash
# SPDX-License-Identifier: MIT
# Runs one group of the tests in a fresh Fedora: quick, windows, gnome, network or updating. "windows 2/4" is the second quarter of
# those with windows, for several computers that share the work. This installs packages and makes a user, so it is for a container that
# is thrown away afterwards, and it only runs with THROWAWAY=yes. README.md has the whole command.
# shellcheck disable=SC2016,SC2086
[ "$THROWAWAY" = yes ] || { echo "This is only for a container that is thrown away afterwards."; exit 1; }
set -e
cd "$(dirname "$(realpath "$0")")/.."
export LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
group=$1 share=${2:-1/1}

install() {
  dnf -y install "$@" > /tmp/dnf.txt 2>&1 || { tail -40 /tmp/dnf.txt; exit 1; }
}

as_tester() {
  runuser -u tester -- env HOME=/home/tester "$@"
}

twice() {  # some tests depend on the clock, and a busy computer can be too slow for one. So what failed is tried once more
  local cache=$1; shift
  "$@" -o cache_dir="$cache" && return
  echo "---- once more what failed"
  "$@" -o cache_dir="$cache" --last-failed --last-failed-no-failures none
}

on_a_screen() {  # <number of the screen> <command…>, in a session with sound
  as_tester bash -c '
    export DISPLAY=:$0 XDG_RUNTIME_DIR=/tmp/screen$0 GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1
    mkdir -p -m 700 $XDG_RUNTIME_DIR
    Xvfb $DISPLAY -screen 0 1440x900x24 > /dev/null 2>&1 & screen=$!
    until [ -S /tmp/.X11-unix/X$0 ]; do sleep 0.1; done
    dbus-run-session -- bash -c "
      pipewire > /dev/null 2>&1 &
      until [ -S \$XDG_RUNTIME_DIR/pipewire-0 ]; do sleep 0.1; done
      wireplumber > /dev/null 2>&1 & pipewire-pulse > /dev/null 2>&1 &
      until pactl list short sinks 2> /dev/null | grep -q .; do sleep 0.1; done
      \"\$@\"; result=\$?; kill \$(jobs -p); exit \$result" _ "$@"
    result=$?; kill $screen; exit $result' "$@"
}

# Everything that Musify's own package names, and what builds it
install rpm-build
mapfile -t needed < <(for kind in requires recommends buildrequires; do rpmspec -q --$kind packaging/musify.spec; done)
install "${needed[@]}" dbus-daemon python3-pytest
player="pipewire-pulseaudio pulseaudio-utils wireplumber playerctl"  # what the tests hear and steer the music with
useradd -m tester
# WebKit locks up its web pages with this. Ubuntu, which GitHub's computers have, takes it from programs it doesn't know.
sysctl -qw kernel.apparmor_restrict_unprivileged_userns=0 2> /dev/null || true

case $group in
quick)
  install nodejs
  make test
  ;;
windows)
  install xorg-x11-server-Xvfb xdotool $player google-noto-sans-cjk-fonts
  as_tester python3 -m pytest -q -p no:cacheprovider --collect-only tests/gui | grep :: | awk -v part="${share%/*}" -v of="${share#*/}" 'NR % of == part % of' > /tmp/tests
  screens=$(($(nproc) / 2)) running=()
  split -n "r/$screens" -d /tmp/tests /tmp/tests.
  for list in /tmp/tests.*; do
    twice "/tmp/cache${list##*.}" on_a_screen "$((10#${list##*.} + 1))" python3 -W ignore -m pytest -q --tb=short "@$list" > "$list.txt" 2>&1 &
    running+=($!)
  done
  for one in "${running[@]}"; do wait "$one" || failed=yes; done
  cat /tmp/tests.*.txt
  [ ! "$failed" ]
  ;;
gnome)
  install gnome-shell gnome-settings-daemon nautilus xdg-desktop-portal-gnome $player python3-dbusmock
  mkdir -p /run/dbus
  dbus-daemon --system --fork
  python3 -m dbusmock --system --template logind > /dev/null 2>&1 &  # GNOME asks it who is there
  until busctl --system call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.DBus.Mock AddSession ssusb c1 seat0 "$(id -u tester)" tester true 2> /dev/null
  do sleep 0.2; done
  twice /tmp/cache as_tester dbus-run-session -- python3 -W ignore -m pytest -q --tb=short tests/gnome
  ;;
network)
  bash tests/network/run.sh -q
  ;;
updating)  # from the package before this version, if it is online
  install rpm-sign createrepo_c dbus-tools polkit dnf5daemon-server gstreamer1 xorg-x11-server-Xvfb $player
  version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' musify/__init__.py)
  export OLDER=${OLDER-$(find "$PWD/updates" -name 'musify-*.rpm' ! -name "musify-$version-*" 2> /dev/null | sort -V | tail -1)}
  echo "from ${OLDER:-the same version}"
  python3 -m pytest -x -q -p no:cacheprovider tests/updating
  ;;
*)
  echo "Which tests? quick, windows, gnome, network or updating"; exit 1
  ;;
esac
