# SPDX-License-Identifier: MIT
#
# make test       the tests that need no window (tests/README.md tells about the others)
# make rpm        dist/musify-….noarch.rpm
# make install    what the package does, in the folder DESTDIR
#
# For new versions that come by themselves:
#
# make key                      once: makes the key that signs them. It stays in your own keyring, and only its public half,
#                               packaging/RPM-GPG-KEY-musify, goes along with the package.
# make repo UPDATES=https://…   puts this version into "updates", the folder that is online at that address. The four versions before
#                               it stay there, and updates/musify.rpm is always the newest.

VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' musify/__init__.py)
APP := app.musify.Musify
SHARE := $(DESTDIR)/usr/share
PARTS := LICENSE LICENSES Makefile README.md data packaging tests musify
KEY := packaging/RPM-GPG-KEY-musify
REPO = sed 's,@UPDATES@,$(UPDATES),' packaging/musify.repo

test:
	dbus-run-session -- python3 -m pytest -q -p no:cacheprovider tests --ignore=tests/gui --ignore=tests/gnome --ignore=tests/network --ignore=tests/updating
	node --test tests/ui/*.test.mjs

dist/musify-$(VERSION).tar.xz: $(shell find $(PARTS) -type f -not -path '*/__pycache__/*')
	mkdir -p dist
	tar --transform 's,^,musify-$(VERSION)/,' --exclude __pycache__ --sort name --owner 0 --group 0 -cJf $@ $(PARTS)

rpm: dist/musify-$(VERSION).tar.xz
	rpmbuild -ba packaging/musify.spec --define "_sourcedir $(CURDIR)/dist" --define "_rpmdir $(CURDIR)/dist" --define "_srcrpmdir $(CURDIR)/dist" \
	  --define "_builddir $(CURDIR)/dist/build" --define "_build_name_fmt %{name}-%{version}-%{release}.%{arch}.rpm" $(if $(UPDATES),--define "updates $(UPDATES)")
	rm -r dist/build

key:
	@test ! -e $(KEY) || { echo "There is a key already: $(KEY)"; exit 1; }
	gpg --batch --passphrase "" --quick-generate-key "Musify updates" rsa4096 sign never
	gpg --armor --output $(KEY) --export "=Musify updates"

# Somebody may have read the last list of packages a minute ago, so its files stay. Those of older lists go.
repo: address rpm
	mkdir -p updates/repodata
	cp dist/musify-$(VERSION)-*.noarch.rpm updates
	rpmsign --define "_gpg_name $$(gpg --show-keys --with-colons $(KEY) | sed -n '/^fpr/{s/[^0-9A-F]//g;p;q}')" --addsign updates/musify-$(VERSION)-*.noarch.rpm
	cp updates/musify-$(VERSION)-*.noarch.rpm updates/musify.rpm
	cd updates && ls -v musify-*.rpm | head -n -5 | xargs -r rm
	cd updates/repodata && ls | grep -vF "$$(sed -n 's,.*href="repodata/\(.*\)"/>,\1,p' repomd.xml 2>/dev/null; echo repomd.xml)" | xargs -r rm
	createrepo_c --quiet --retain-old-md 1 --excludes musify.rpm updates
	$(REPO) > updates/musify.repo

address:
	@test "$(UPDATES)" || { echo "Where will it be? make repo UPDATES=https://…"; exit 1; }

install:
	install -Dpm755 packaging/musify $(DESTDIR)/usr/bin/musify
	cd musify && find . -type f -not -path '*/__pycache__/*' -exec install -Dpm644 {} $(SHARE)/musify/musify/{} \;
	install -Dpm644 data/$(APP).desktop -t $(SHARE)/applications
	install -Dpm644 data/$(APP).metainfo.xml -t $(SHARE)/metainfo
	cd data && find icons -type f -exec install -Dpm644 {} $(SHARE)/{} \;
ifdef UPDATES
	install -Dpm644 $(KEY) -t $(DESTDIR)/etc/pki/rpm-gpg
	install -d $(DESTDIR)/etc/yum.repos.d
	$(REPO) > $(DESTDIR)/etc/yum.repos.d/musify.repo
endif

.PHONY: test rpm key repo address install
