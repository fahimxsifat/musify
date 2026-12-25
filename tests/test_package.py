# SPDX-License-Identifier: MIT
"""What the package says about itself has to agree everywhere."""

import ast
import configparser
import pathlib
import re
import subprocess
import sys
import xml.etree.ElementTree

from musify import __version__
from musify.app import APP_ID
from musify.words import LANGUAGES

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPEC = (ROOT / "packaging" / "musify.spec").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
ABOUT = xml.etree.ElementTree.parse(ROOT / "data" / f"{APP_ID}.metainfo.xml").getroot()


def menu_entry():
    entry = configparser.ConfigParser(interpolation=None)
    entry.optionxform = str
    entry.read(ROOT / "data" / f"{APP_ID}.desktop", encoding="utf-8")
    return entry


def test_the_version_is_the_same_everywhere():
    assert re.search(r"^Version: +(\S+)", SPEC, re.M).group(1) == __version__
    assert ABOUT.find("releases/release").get("version") == __version__
    assert re.search(r"^\* .* - (\S+)-\d+$", SPEC, re.M).group(1) == __version__


def test_its_home_is_the_same_everywhere():
    home = re.search(r"^URL: +(\S+)", SPEC, re.M).group(1)
    assert {one.get("type"): one.text for one in ABOUT.iterfind("url")} == {"homepage": home, "bugtracker": f"{home}/issues", "vcs-browser": home}
    assert f"sudo dnf install {home}/raw/HEAD/updates/musify.rpm" in README
    assert f'"{home}"' in (ROOT / "musify" / "dialogs.py").read_text(encoding="utf-8")
    pictures = [one.text for one in ABOUT.iterfind("screenshots/screenshot/image")]
    assert pictures
    for address in pictures:
        assert (ROOT / address.removeprefix(home.replace("github.com", "raw.githubusercontent.com") + "/HEAD/")).is_file(), address


def test_the_software_centre_knows_the_languages():
    """It says of every app whether it speaks the language of the desktop."""
    assert {one.text: one.get("percentage") for one in ABOUT.iterfind("languages/lang")} == dict.fromkeys(LANGUAGES, "100")


def test_the_app_menu_finds_the_program_its_icon_and_its_window():
    menu = menu_entry()["Desktop Entry"]
    assert menu["Icon"] == menu["StartupWMClass"] == APP_ID == ABOUT.findtext("id")
    assert menu["Exec"].split()[0] == "musify"


def test_the_app_menu_speaks_every_language_that_musify_speaks():
    """Desktops write them with a line below, such as "zh_TW"."""
    entry, others = menu_entry(), {code.replace("-", "_") for code in LANGUAGES} - {"en"}
    for part, name in (("Desktop Entry", "GenericName"), ("Desktop Entry", "Comment"), ("Desktop Entry", "Keywords"), ("Desktop Action simpler-graphics", "Name")):
        said = {key[len(name) + 1:-1]: text for key, text in entry[part].items() if key.startswith(f"{name}[")}
        assert said.keys() == others, name
        assert entry[part][name] not in said.values()
        if name == "Keywords":
            assert [text for text in said.values() if not text.endswith(";") or ";;" in text or "youtube" not in text.casefold()] == []


def test_the_software_centre_speaks_every_language_that_musify_speaks():
    said = {summary.get("{http://www.w3.org/XML/1998/namespace}lang", "en"): summary.text for summary in ABOUT.findall("summary")}
    assert said.keys() == LANGUAGES.keys()
    assert list(said.values()).count(said["en"]) == 1
    assert [text for text in said.values() if "YouTube Music" not in text or text.endswith((".", "。", "।"))] == []


def test_the_icon_is_there_in_every_size_and_goes_along():
    icons = ROOT / "data" / "icons" / "hicolor"
    sizes = {path.parent.parent.name for path in icons.glob(f"*/apps/{APP_ID}*.svg")}
    assert sizes == {"16x16", "24x24", "32x32", "scalable", "symbolic"}
    recipe = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "cd data && find icons -type f -exec install" in recipe
    assert "%{_datadir}/icons/hicolor/*/apps/%{app}*.svg" in SPEC


def test_everything_that_belongs_to_the_program_is_installed(tmp_path):
    """The languages, the page and its pictures as well as the program itself."""
    subprocess.run(["make", "install", f"DESTDIR={tmp_path}"], cwd=ROOT, check=True, capture_output=True, timeout=60)
    folder = tmp_path / "usr" / "share" / "musify" / "musify"
    there = {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    own = [path for path in (ROOT / "musify").rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    assert there == {str(path.relative_to(ROOT / "musify")): path.read_bytes() for path in own}
    assert {f"languages/{code}.json" for code in LANGUAGES.keys() - {"en"}} == {name for name in there if name.startswith("languages/")}
    assert (tmp_path / "usr" / "bin" / "musify").stat().st_mode & 0o777 == 0o755


def test_the_package_takes_the_place_of_the_one_with_the_old_name():
    assert re.search(r"^Obsoletes: +trilby < 1.1$", SPEC, re.M)
    assert re.search(r"^Provides: +trilby = %{version}-%{release}$", SPEC, re.M)


def test_it_says_under_which_licences_its_parts_are():
    licences = re.search(r"^License: +(.+)$", SPEC, re.M).group(1)
    assert licences == ABOUT.findtext("project_license") == "MIT AND CC0-1.0 AND ISC AND MPL-2.0"
    there = {f"LICENSES/{path.name}" for path in (ROOT / "LICENSES").iterdir()}
    assert set(re.search(r"^%license (.+)$", SPEC, re.M).group(1).split()) == {"LICENSE", *there}


def test_everything_the_program_uses_comes_along():
    needed = set(re.findall(r"^Requires: +(\S+)", SPEC, re.M))
    modules = set()
    for path in (ROOT / "musify").rglob("*.py"):
        for part in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(part, ast.Import):
                modules |= {name.name.split(".")[0] for name in part.names}
            elif isinstance(part, ast.ImportFrom) and not part.level:
                modules.add(part.module.split(".")[0])
    packages = {"gi": "python3-gobject", "icu": "python3-pyicu", "yaml": "python3-pyyaml"}
    assert {packages.get(name, f"python3-{name}") for name in modules - sys.stdlib_module_names - {"musify"}} <= needed
    for program, package in (("pw-cli", "pipewire-utils"), ("pw-cat", "pipewire-utils"), ("pw-dump", "pipewire-utils"), ("setpriv", "util-linux")):
        assert any(f'"{program}"' in path.read_text(encoding="utf-8") for path in (ROOT / "musify").glob("*.py")), f"{program} isn't used any more"
        assert package in needed, program
    assert re.search(r"^Recommends: +mecab-ipadic$", SPEC, re.M), "reads Japanese"


def test_the_package_does_not_depend_on_one_version_of_python():
    """Or an upgrade of Fedora, with its new Python, would break it."""
    assert "site-packages" not in SPEC and "python3_sitelib" not in SPEC and "python(abi)" not in SPEC
    assert (ROOT / "packaging" / "musify").read_text(encoding="utf-8").startswith("#!/usr/bin/python3 -I\n")
