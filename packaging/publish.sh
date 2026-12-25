#!/bin/bash
# SPDX-License-Identifier: MIT
# Puts a new version online: the signed package into the folder "updates" of the repository, where dnf looks for it, and onto its page
# of releases. GitHub runs this after the tests (.github/workflows/musify.yml), in a Fedora that is thrown away afterwards. What is
# online already stays as it is, so it can run as often as it likes.
set -euo pipefail

give_up() {
  echo "::error::$1"  # GitHub shows it on the first page of the run
  exit 1
}

leave_it() {
  echo "There is a newer change already. Its own run puts the version online."
  exit 0
}

dnf -y install git-core gh > /dev/null
here=$(mktemp -d)
gh auth setup-git
git clone --quiet --depth 1 --branch main "https://github.com/$GITHUB_REPOSITORY" "$here"
cd "$here"
[ "$(git rev-parse HEAD)" = "$GITHUB_SHA" ] || leave_it

version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' musify/__init__.py)
package=updates/musify-$version-1.noarch.rpm

if [ ! -e "$package" ]; then
  [ "$SIGNING_KEY" ] || give_up "Musify $version can't go online yet: GitHub needs the key that signs it, as the secret SIGNING_KEY. That is added at https://github.com/$GITHUB_REPOSITORY/settings/secrets/actions/new"
  dnf -y install make rpm-build rpm-sign createrepo_c gnupg2 > /dev/null
  mapfile -t needed < <(rpmspec -q --buildrequires packaging/musify.spec)
  dnf -y install "${needed[@]}" > /dev/null
  GNUPGHOME=$(mktemp -d)
  export GNUPGHOME
  gpg --batch --quiet --import <<< "$SIGNING_KEY" || give_up "The secret SIGNING_KEY isn't a whole key. It begins with -----BEGIN PGP PRIVATE KEY BLOCK----- and ends with -----END PGP PRIVATE KEY BLOCK-----"
  key=$(gpg --show-keys --with-colons packaging/RPM-GPG-KEY-musify | sed -n '/^fpr/{s/[^0-9A-F]//g;p;q}')
  gpg --batch --list-secret-keys "$key" > /dev/null 2>&1 || give_up "The secret SIGNING_KEY is another key than the one that people have, packaging/RPM-GPG-KEY-musify"
  make repo "UPDATES=https://raw.githubusercontent.com/$GITHUB_REPOSITORY/HEAD/updates"

  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
  git add updates
  git commit --quiet -m "Musify $version is online"
  git push --quiet origin HEAD:main || { [ "$(git ls-remote origin refs/heads/main | cut -f 1)" = "$GITHUB_SHA" ] || leave_it; exit 1; }
fi

if ! gh release view "v$version" > /dev/null 2>&1; then
  dnf -y install appstream > /dev/null
  # Of all versions it knows, the newest, with every item on one line, because GitHub keeps the ends of lines
  appstreamcli metainfo-to-news --format markdown data/app.musify.Musify.metainfo.xml - |
    awk '/^Version / {seen++} seen > 1 || /^(Version |---|Released:|$)/ {next} /^   / {sub(/^ +/, " "); printf "%s", $0; next} {printf "%s%s", end, $0; end = "\n"} END {print ""}' > /tmp/news.md
  gh release create "v$version" "$package" --target "$(git rev-parse HEAD)" --title "Musify $version" --notes-file /tmp/news.md
fi
echo "Musify $version is online."
