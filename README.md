# Musify

A music player for Fedora. It plays the music of YouTube Music and the music files on your computer, in one library. You don't need
an account, but can connect the one you have.

![The start page of Musify, with a song that plays](docs/home.png)

## Installing

Open a terminal and type:

```bash
sudo dnf install https://github.com/fahimxsifat/musify/raw/HEAD/updates/musify.rpm
```

Musify is then in your app menu, and new versions come by themselves, together with those of Fedora. It needs Fedora 44 or newer;
everything else it uses is installed along with it.

The same command installs it over an older version. Everything you have stays. That is also true for Trilby, which was the name of
this app up to version 1.0.0: Musify takes its place, and its library moves over at the first start.

To remove it: `sudo dnf remove musify`. Your library stays in `~/.local/share/musify` until you delete that folder.

On Fedora Silverblue and Kinoite, type these one after another, and restart the computer:

```bash
sudo curl -sSLo /etc/pki/rpm-gpg/RPM-GPG-KEY-musify https://github.com/fahimxsifat/musify/raw/HEAD/packaging/RPM-GPG-KEY-musify
sudo curl -sSLo /etc/yum.repos.d/musify.repo https://github.com/fahimxsifat/musify/raw/HEAD/updates/musify.repo
rpm-ostree install musify
```

## What it does

| Lyrics that follow the song | The large view |
| --- | --- |
| ![A playlist, with the lyrics of the song next to it](docs/lyrics.png) | ![The large view, in the colours of the cover](docs/large.png) |

- **Search** for songs, albums, artists, playlists, videos and podcasts. Links to YouTube and YouTube Music can be pasted into the
  search box.
- **Your library**: liked songs, your own playlists (drag songs to sort them), saved albums, artists and podcasts you follow, as a
  list or as covers, in the order you like. What matters most can be pinned to the top.
- **Your YouTube Music account, if you want**: what you like, save and follow is the same here as on your phone. Your playlists
  stand in your library, where you can change them, make new ones, and copy them to this computer or the other way round. The start
  page is made for you, and your history of all devices is there.
- **Podcasts**: every episode goes on where you stopped. Jump back and ahead, choose a speed of their own, and save episodes for
  later.
- **About a song**: how often it was played, its most played moment, who made it, what goes with it, and comments. While it plays,
  you can switch between the song and its video, and show captions in the language you like.
- **A start page of your own**: hide, show and move each part of it, or choose a mood such as sleep, focus or workout, and the whole
  page has music for it.
- **Play on and on**: a queue you can rearrange, one song or several at once, and save as a playlist, stations, and similar songs
  when the list ends.
- **Lyrics** that light up word by word; click a line to go there. They can be shown in Latin letters or in your language, shifted
  when they come too early or late, exchanged for others, and shared as a picture.
- **Sound**: an equalizer, balance, wider stereo or mono, vocals that can be turned down to sing along, the same loudness for every
  song, speed, songs that fade into each other, and a choice of where the music plays. Music files follow each other without a gap.
- **Listening together**: start a party, give your friends its code, and everybody hears the same song at the same moment, each in
  their own Musify. Everybody can choose the music, or only you.
- **On your TV**: its YouTube app plays the music, and Musify is the remote control. TVs in your network are found by themselves,
  others are linked with a code.
- **Your phone as a remote**: scan a code with it, and it shows what plays, pauses, skips, turns the volume, and finds music to
  play or to put into the queue. It needs no app, only its browser.
- **Your replay**: what you played most, when you listen, and your genres, in the last weeks, in a year, or ever. It is also told as
  a story, and as a picture to share.
- **A large view** for the picture and the lyrics, and full screen.
- **Your own files**: everything in your Music folder and in other folders you add, on this computer, on a NAS or in a cloud.
- **Playlists from Spotify**: paste the link of a public playlist, an album or a song into the search box. Playlists of other apps
  come from CSV and M3U files.
- **Last.fm, ListenBrainz and Discord**, if you connect them: the first two keep a list of the songs you have heard, and Discord
  shows your friends what is playing.
- **At home on the desktop**: media keys, the media controls in the top bar, notifications, and music that plays on after the window
  is closed. (Preferences has a switch for that.)
- **In your language**: Chinese (simplified and traditional), English, French, German, Hebrew, Hindi, Indonesian, Italian, Japanese,
  Korean, Persian, Polish, Portuguese, Russian, Spanish, Swedish, Thai, Turkish and Vietnamese. Musify speaks the language of your
  desktop, or the one you choose in the preferences, and asks YouTube Music for names and lists in it. Persian and Hebrew go from
  right to left.
- Light and dark, six colours, larger text, and a sleep timer. High contrast, large text and fewer animations are as you set them
  in GNOME.

### Keys

| Key | |
| --- | --- |
| Space | Play or pause |
| Ctrl + → / ← | Next or previous song |
| Shift + → / ← | 10 seconds on or back |
| Ctrl + ↑ / ↓ | Louder or quieter |
| Ctrl + F or / | Search |
| L | Like the song that plays |
| V | Switch between the song and its video |
| C | Captions of a video |
| Q, Y, E, N | Queue, lyrics, sound, large view |
| P | Play on a TV |
| T | Listen together |
| F11 | Full screen |

The menu has the whole list under "Keyboard shortcuts".

## Good to know

- Songs from YouTube Music are played by YouTube's own player, which is why its picture is visible, and why there can be adverts.
  Musify doesn't download these songs and doesn't get around anything.
- Musify reads the catalogue from the pages YouTube Music itself uses. YouTube can change these. Searching and browsing may
  then stop working until Musify is updated; your library and your own files keep working.
- To connect YouTube Music, open Preferences → Accounts. If you are signed in to YouTube in Firefox (LibreWolf and Zen work too),
  one click is enough: Musify then uses the part of that sign-in that belongs to youtube.com, and nothing else. It never sees your
  password. Google offers no official way for this, so it may stop working one day. Your library here would stay.
- What is only here is never sent to your account by itself; one click adds it. When you disconnect, you choose whether what came
  from the account stays. Playlists that live in your account aren't part of a backup.
- Without an internet connection your own files play, and the search finds them, your playlists and what you have saved. Pages,
  lyrics and covers that didn't arrive come by themselves when the connection is back.
- Lyrics are translated on your computer. For each language, Musify once downloads 15 to 40 MB from Mozilla, and asks first.
- While a sound setting is in use, GNOME's sound settings show "Musify sound effects". It changes the sound on its way to your
  loudspeakers, like an equalizer of the whole system would, but only that of Musify. YouTube's player stays as it is.
- Songs from YouTube can fade out and in, but not overlap: its rules allow one player at a time. Music files do overlap.
- When you listen together, no music goes from one to the other: every Musify plays it by itself. So your own files play only for
  you. What the computers tell each other is encrypted, and [ntfy.sh](https://ntfy.sh) passes it on, a free service for messages.
  Preferences can use another one like it.
- A TV is found if it is in the same network and phones can cast YouTube to it, which is so with most TVs, and with Chromecast. If
  yours isn't found, link it once: open YouTube on the TV, choose Settings → Add a device, and enter the code it shows in Musify.
  YouTube may show its adverts on the TV, too. Your own files play only on this computer.
- Music on a NAS, a server or in a cloud is added with "Add a folder on the network": Windows shares (SMB), WebDAV and SFTP. Your
  desktop opens the folder, and can keep its password. The songs stay where they are. Only their covers are kept on this computer,
  at most 300 MB, so that your library is always there at once.
- The remote for phones is off until you switch it on in the menu, under "Phone remote…". It works in your own network at home, for
  everybody there who has its code. "New code" locks out the phones that had the old one. If a phone can't reach the computer, the
  firewall may be in the way (not on Fedora Workstation). `sudo firewall-cmd --permanent --add-port=6874/tcp` and then
  `sudo firewall-cmd --reload` let phones in.
- The computer stays awake while music plays. The screen may go dark, except in the large view and in full screen.
- Your library, history and settings are in the folder `~/.local/share/musify`, on your computer only. Preferences can save
  a backup, or make one every day by itself, in a folder you choose.
- Last.fm wants a key from every app, and Discord an ID. Both are free, and Preferences → Accounts shows where to make them.
- For the genres in your replay, Musify asks [MusicBrainz](https://musicbrainz.org) about the artists you play most. Preferences
  can switch that off.
- If something reads oddly in your language: the texts are in `musify/languages`, in one file for each language, with the English
  text and what Musify says instead. No native speaker has gone over them yet, so corrections are welcome.
- If the window stays empty, start Musify with a right click on its icon and "Start With Simpler Graphics".

Musify is not made or endorsed by YouTube, Google or Spotify.

## Updates

They come with the updates of Fedora, in GNOME Software or Discover and with `dnf upgrade`. A version that was installed from a file
before 1.9.1 doesn't know yet where to look: the command above brings it up to date, and from then on it does.

When a new version needs the library in another form, it first puts a copy next to it, for example `library.db.version-1`.
An older version leaves a library alone that a newer one has changed, and says so.

## For developers

Python with GTK 4, libadwaita and WebKitGTK. The interface in `musify/ui` is plain JavaScript without a build step.

| | |
| --- | --- |
| `python3 -m musify` | runs it from this folder |
| `make test` | the quick tests |
| `make rpm` | builds the package, in `dist` |

Every text of the interface stands in the code in English, inside `tr(…)` or `plural(…)`, and in `musify/languages` in all other
languages. `make test` says which ones are missing.

[tests/README.md](tests/README.md) tells about the tests that open real windows and install real packages.

### A new version

GitHub tries every change on the Fedoras that people use. A change that is pushed to `main` with a new version number goes online
after that: as a signed package in the folder `updates`, where dnf looks for it, and on the page of
[releases](https://github.com/fahimxsifat/musify/releases). The number is in `musify/__init__.py`, `packaging/musify.spec` and
`data/app.musify.Musify.metainfo.xml`, and the last two say what is new. `make test` tells if one was forgotten.

The package is signed with a key that only the owner of this repository has. GitHub knows it as the secret `SIGNING_KEY`. Whoever
wants to bring out their own Musify makes their own key with `make key`, after removing the public half of this one,
`packaging/RPM-GPG-KEY-musify`, and gives GitHub the secret half: `gpg --armor --export-secret-keys "=Musify updates"`. Keep a copy
of it, because without it no computer accepts the next version. `make repo UPDATES=https://…` does the same without GitHub.

## Licence

MIT. The icons are from [Lucide](https://lucide.dev), under the ISC licence. Lyrics are translated by the engine of the
[Bergamot project](https://github.com/browsermt/bergamot-translator) in `musify/translator`, under the Mozilla Public License 2.0.
The list of genres is that of [MusicBrainz](https://musicbrainz.org/genres), in the public domain (CC0). Which genres an artist has
comes from MusicBrainz too, under [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/).
