#!/bin/bash
# SPDX-License-Identifier: MIT
# Runs the tests here with real servers: a NAS (Samba), a cloud (WebDAV) and a server (SFTP), and with a second NAS and two TVs that
# announce themselves in a small network of its own. This installs packages, makes users and changes settings all over the system, so
# it is for a container that is thrown away afterwards, and it only runs with THROWAWAY=yes. ../README.md has the whole command.
# shellcheck disable=SC2086
[ "$THROWAWAY" = yes ] || { echo "This is only for a container that is thrown away afterwards."; exit 1; }
set -e
cd "$(dirname "$(realpath "$0")")/../.."

needed="python3-pytest python3-gobject python3-mutagen gstreamer1-plugins-base gstreamer1-plugins-good gvfs gvfs-fuse gvfs-smb
        samba httpd httpd-tools openssh-server openssh-clients avahi avahi-tools nss-mdns gssdp dbus-daemon iproute procps-ng util-linux"
rpm -q $needed >/dev/null || dnf -y install $needed

echo "127.0.0.1 nas cloud server" >> /etc/hosts
id ann >/dev/null 2>&1 || useradd -m ann
id someone >/dev/null 2>&1 || useradd -m someone
echo "ann:secret" | chpasswd

# ---- what they share

mkdir -p /srv/music/Band /srv/copies
for song in One Two; do cp tests/fixtures/beep.flac "/srv/music/Band/Band - $song.flac"; done
gst-launch-1.0 -q videotestsrc num-buffers=1 ! video/x-raw,width=300,height=300 ! pngenc ! filesink location=/srv/music/Band/cover.png
gst-launch-1.0 -q audiotestsrc num-buffers=5168 wave=pink-noise ! audio/x-raw,rate=44100,channels=2 ! flacenc ! filesink location=/srv/music/Long.flac
chmod 777 /srv/copies

# ---- the NAS

cat > /etc/samba/smb.conf <<'C'
[global]
  workgroup = HOME
  map to guest = Bad User
  smb ports = 445
  interfaces = 127.0.0.1
  bind interfaces only = yes
  load printers = no
[music]
  path = /srv/music
  guest ok = yes
[private]
  path = /srv/music
  valid users = ann
[copies]
  path = /srv/copies
  guest ok = yes
  read only = no
C
printf 'secret\nsecret\n' | smbpasswd -a -s ann
smbd -D

# ---- the cloud

mkdir -p /run/httpd /var/lib/dav
chown apache:apache /var/lib/dav
rm -f /etc/httpd/conf.d/ssl.conf /run/httpd/httpd.pid
sed -i 's/^Listen .*/Listen 127.0.0.1:8081/' /etc/httpd/conf/httpd.conf
htpasswd -bc /etc/httpd/ann ann secret
cat > /etc/httpd/conf.d/dav.conf <<'C'
ServerName localhost
DavLockDB /var/lib/dav/lock
Alias /dav /srv/music
Alias /copies /srv/copies
Alias /locked /srv/music
<Directory /srv>
  Require all granted
</Directory>
<LocationMatch "^/(dav|copies|locked)">
  Dav On
</LocationMatch>
<Location /locked>
  AuthType Basic
  AuthName "Music"
  AuthUserFile /etc/httpd/ann
  Require valid-user
</Location>
C
httpd -k start

# ---- the server, which knows the key of whoever runs the tests

ssh-keygen -A
mkdir -p /run/sshd ~someone/.ssh ~ann/.ssh
ssh-keygen -q -t ed25519 -N "" -f ~someone/.ssh/id_ed25519 <<< y >/dev/null
cp ~someone/.ssh/id_ed25519.pub ~ann/.ssh/authorized_keys
chown -R someone:someone ~someone/.ssh
chown -R ann:ann ~ann/.ssh
chmod 700 ~someone/.ssh ~ann/.ssh
/usr/sbin/sshd -p 2222 -o ListenAddress=127.0.0.1 -o PasswordAuthentication=yes

# ---- another NAS, called "attic", with a network cable to this computer. It has TVs, too

ip netns add attic
ip link add home0 type veth peer name attic0
ip link set attic0 netns attic
ip addr add 10.9.0.1/24 dev home0
ip link set home0 up
ip route add 224.0.0.0/4 dev home0
ip netns exec attic bash -c "ip link set lo up; ip addr add 10.9.0.2/24 dev attic0; ip link set attic0 up; ip route add 224.0.0.0/4 dev attic0"
mkdir -p /tmp/attic/{lock,state,cache,rpc} /run/avahi-daemon /run/dbus
sed 's/interfaces = .*/interfaces = 10.9.0.2/; s/^\[global\]/[global]\n  pid directory = \/tmp\/attic\n  lock directory = \/tmp\/attic\/lock\n  state directory = \/tmp\/attic\/state\n  cache directory = \/tmp\/attic\/cache\n  ncalrpc dir = \/tmp\/attic\/rpc/' /etc/samba/smb.conf > /tmp/attic/smb.conf
printf '[server]\nhost-name=attic\nuse-ipv6=no\nenable-dbus=no\n' > /tmp/attic/avahi.conf
cat > /tmp/attic/files.service <<'C'
<?xml version="1.0" standalone='no'?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<service-group><name>Attic NAS</name>
<service><type>_smb._tcp</type><port>445</port></service>
<service><type>_sftp-ssh._tcp</type><port>2222</port></service>
</service-group>
C
cat > /tmp/attic/tv.service <<'C'
<?xml version="1.0" standalone='no'?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<service-group><name>Chromecast-0ca50000000000000000000000000001</name>
<service><type>_googlecast._tcp</type><port>8009</port>
<txt-record>id=0ca50000000000000000000000000001</txt-record><txt-record>md=Chromecast</txt-record>
<txt-record>fn=Attic, too</txt-record><txt-record>ca=4101</txt-record></service>
</service-group>
C
ip netns exec attic unshare -m bash -c "
  mount -t tmpfs none /run/avahi-daemon; mount -t tmpfs none /etc/avahi/services; cp /tmp/attic/*.service /etc/avahi/services/
  python3 tests/network/tv.py &
  smbd -D -s /tmp/attic/smb.conf; avahi-daemon -D -f /tmp/attic/avahi.conf --no-drop-root --no-rlimits"
rm -f /run/dbus/pid /run/dbus/system_bus_socket
dbus-daemon --system --fork
sed -i 's/^rlimit-nproc.*//; s/^#*host-name=.*/host-name=home/; s/^#*allow-interfaces=.*/allow-interfaces=home0/' /etc/avahi/avahi-daemon.conf
avahi-daemon -D --no-drop-root --no-rlimits

# ---- a test can say "STOP httpd" and "CONT httpd"

rm -f /tmp/orders /tmp/done
mkfifo -m 666 /tmp/orders /tmp/done
while read -r signal names < /tmp/orders; do
  for name in $names; do pkill "-$signal" "$name" || true; done
  echo "$signal" > /tmp/done
done &

chmod 666 /dev/fuse
mkdir -m 700 /tmp/runtime
chown someone:someone /tmp/runtime
runuser -u someone -- env XDG_RUNTIME_DIR=/tmp/runtime PYTHONDONTWRITEBYTECODE=1 dbus-run-session -- \
  python3 -m pytest -p no:cacheprovider tests/network "$@"
