# SPDX-License-Identifier: MIT
#
# One package for every Fedora: nothing in it depends on a version of Python, so an upgrade of Fedora leaves it working.
# With --define "updates https://…" it also brings the address where newer versions come from.

%global app app.musify.Musify

Name:           musify
Version:        1.9.1
Release:        1
Summary:        Music player for YouTube Music and your own files

License:        MIT AND CC0-1.0 AND ISC AND MPL-2.0
URL:            https://github.com/fahimxsifat/musify
Source0:        %{name}-%{version}.tar.xz
BuildArch:      noarch

BuildRequires:  appstream
BuildRequires:  desktop-file-utils
BuildRequires:  make

Requires:       python3 >= 3.13
Requires:       python3-cairo
Requires:       python3-gobject
Requires:       python3-langdetect
Requires:       python3-mutagen
Requires:       python3-pyicu
Requires:       python3-pyyaml
Requires:       python3-requests
Requires:       gtk4 >= 4.20
Requires:       libadwaita >= 1.8
Requires:       webkitgtk6.0 >= 2.50
# WebKit brings the first two along only as a suggestion, and YouTube's player needs them. pulsesink is in "good", appsrc in "base".
Requires:       gstreamer1-plugins-bad-free
Requires:       gstreamer1-plugins-good
Requires:       gstreamer1-plugins-base
# These carry out the sound settings.
Requires:       pipewire-utils
Requires:       util-linux
Requires:       glib-networking
Requires:       hicolor-icon-theme
Requires:       adwaita-sans-fonts
Recommends:     gstreamer1-plugin-libav
Recommends:     gstreamer1-plugin-openh264
Recommends:     pipewire-pulseaudio
%if 0%{?updates:1}
# Since this version, dnf takes the key of the updates without a question (auto_import_local_keys).
Requires:       (libdnf5 >= 5.4.7 if libdnf5)
%endif
# These open music folders on the network. The desktop editions have them.
Recommends:     gvfs-fuse
Recommends:     gvfs-smb
# Reads Japanese lyrics, to write them in Latin letters.
Recommends:     mecab-ipadic

# Its name up to version 1.0.0.
Obsoletes:      trilby < 1.1
Provides:       trilby = %{version}-%{release}

%description
Musify is a music player for the desktop. It searches and plays the music of
YouTube Music with YouTube's own player, and the music files on this computer.
Playlists, liked songs, lyrics that follow the song, an equalizer, stations,
media keys and notifications are all there, and no account is needed.

%prep
%autosetup

%build

%install
%make_install %{?updates:UPDATES=%{updates}}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app}.desktop
appstreamcli validate --no-net %{buildroot}%{_metainfodir}/%{app}.metainfo.xml

%files
%license LICENSE LICENSES/Bergamot.txt LICENSES/Lucide.txt LICENSES/MusicBrainz.txt
%doc README.md
%{_bindir}/musify
%{_datadir}/musify/
%{_datadir}/applications/%{app}.desktop
%{_datadir}/icons/hicolor/*/apps/%{app}*.svg
%{_metainfodir}/%{app}.metainfo.xml
%if 0%{?updates:1}
%config(noreplace) %{_sysconfdir}/yum.repos.d/musify.repo
%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-musify
%endif

%changelog
* Fri Dec 25 2026 The Musify authors <musify@localhost> - 1.9.1-1
- New versions come by themselves, together with the updates of Fedora
- The About window leads to Musify's home on GitHub, where problems can be reported

* Fri Dec 25 2026 The Musify authors <musify@localhost> - 1.9.0-1
- Moods on the start page: sleep, focus, workout and others give the whole page music for them
- Several songs in the queue can be chosen, and moved, removed or saved together, also with
  the keyboard
- Pages, lyrics and covers that didn't arrive come by themselves when the internet
  connection is back
- Without a connection, the search still finds what is on this computer and in the library
- High contrast and fewer animations are as set in GNOME, and large text has room in the
  smallest window
- The search keeps its kinds on one line, and the top result shows more of its title
- Pressing Enter in the search while the answer is on its way no longer loses it
- Shift+Tab leads out of lists and stays inside questions

* Fri Dec 25 2026 The Musify authors <musify@localhost> - 1.8.0-1
- Musify speaks 20 more languages: that of the desktop, or another one from the preferences.
  In Persian and Hebrew everything is laid out from right to left
- YouTube Music's own names and lists, its player and its captions come in that language as well
- Titles in every script have good letters, and long words in headlines stay whole
- The tiles of the start page play from their covers and show all of their names,
  and small windows have room for every title and button
- Songs without an artist show nothing there, in place of "Unknown artist"
- Liked songs and playlists follow when the tags of a file change
- A song from another computer that answered very quickly is no longer played twice

* Thu Dec 24 2026 The Musify authors <musify@localhost> - 1.7.0-1
- Play on a TV: its YouTube app plays the music, and Musify is the remote control
- Music folders on the network, such as a NAS, a server or a cloud
- Captions for videos
- Listening together notices by itself when the connection is gone, and comes back

* Thu Dec 24 2026 The Musify authors <musify@localhost> - 1.6.0-1
- Your account at YouTube Music, if you connect it: likes, playlists, albums, artists and
  podcasts are the same here as on your other devices
- Listening together works with songs in the queue that YouTube no longer has

* Thu Dec 24 2026 The Musify authors <musify@localhost> - 1.5.0-1
- Listen together: friends hear the same song at the same moment, each in their own Musify
- A remote on your phone: scan a code, and the phone shows what plays, controls it, and
  finds music
- Musify takes far less memory after hours of use, and can no longer end by itself while
  it clears up

* Thu Dec 24 2026 The Musify authors <musify@localhost> - 1.4.0-1
- Podcasts: follow shows, go on where you stopped, and save episodes for later
- A page about every song, and a button to switch between a song and its video
- A start page that can be arranged
- The library as covers, and lists that can be sorted and remember their order
- What played before can be looked up in the queue
- Balance, and a choice of how loud every song shall be
- Names in the large view lead to their pages again

* Thu Dec 24 2026 The Musify authors <musify@localhost> - 1.3.0-1
- A replay: what you played most, when you listen, and your genres, as a story and as a
  picture to share
- Playlists, albums and songs from Spotify by their link
- Last.fm, ListenBrainz and Discord can be told what you listen to, if you connect them
- Backups that make themselves, and hold what you played as well

* Wed Dec 23 2026 The Musify authors <musify@localhost> - 1.2.0-1
- Lyrics light up word by word, come from more places, and can be shown in Latin letters
  or in another language, which is translated on this computer
- A new tab for the sound: equalizer, stereo, vocals, the same loudness for every song,
  speed, fading between songs, and where the music plays
- Music files follow each other without a gap, no longer get stuck at the start, and
  come along when headphones are plugged in
- While a playlist is brought in, the rest of Musify can be used
- Questions no longer open behind the large view

* Wed Dec 23 2026 The Musify authors <musify@localhost> - 1.1.0-1
- A new name and a new icon: Trilby is now Musify. Its library moves over at the first start
- Musify now fits every window, from a small one in the corner to the whole screen
- The large view takes on the colours of the song that plays
- Full screen, the songs played most, music pinned to the top of the library, lyrics
  that can be shifted, and a queue that can be saved as a playlist
- The screen may go dark while music plays, except in the large view
- Nothing is lost when Musify is closed right after a change

* Wed Dec 23 2026 The Musify authors <musify@localhost> - 1.0.0-1
- The first release
