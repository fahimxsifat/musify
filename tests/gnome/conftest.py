"""One desktop for all of these tests, and a new library for each."""

import shutil
import wave

import pytest

from tests.gnome.desktop import Desktop, Musify

if not shutil.which("gnome-shell"):
    collect_ignore_glob = ["*"]


@pytest.fixture(scope="session")
def desktop(tmp_path_factory):
    made = Desktop(tmp_path_factory.mktemp("gnome"))
    yield made
    made.close()


@pytest.fixture
def musify(desktop):
    made = Musify(desktop)
    yield made
    desktop.tidy()
    if desktop.window():
        made.quit()
    for folder in (".local/share/musify", ".cache/musify"):
        shutil.rmtree(desktop.home / folder, ignore_errors=True)


@pytest.fixture
def song(desktop):
    """Makes music files of any length."""
    def make(name, seconds=60):
        file = desktop.home / "Music" / f"{name}.wav"
        with wave.open(str(file), "wb") as sound:
            sound.setnchannels(1)
            sound.setsampwidth(2)
            sound.setframerate(8000)
            sound.writeframes(bytes(range(0, 200, 2)) * (160 * seconds))
        return file
    yield make
    for file in (desktop.home / "Music").iterdir():
        file.unlink()
