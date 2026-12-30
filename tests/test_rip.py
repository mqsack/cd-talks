"""Rips a made-up CD through the real code, with a fake drive. Run: py tests/test_rip.py"""
import json, subprocess, sys, tempfile, threading
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rip
from mutagen.mp3 import MP3

# the worked example in the MusicBrainz disc ID documentation
t = rip.Toc(1, 6, [x - 150 for x in (150, 15363, 32314, 46592, 63414, 80489)], [0] * 6, 95462 - 150)
assert t.disc_id() == "49HHV7Eb8UKF3aQiNmu1GR8vKTY-", t.disc_id()

def raw_toc(points):  # (control, sector), last one is the lead-out
    out = bytes([0, 0, 1, len(points) - 1])
    for i, (c, s) in enumerate(points):
        s += 150
        out += bytes([0, 16 | c, i + 1, 0, 0, s // 75 // 60, s // 75 % 60, s % 75])
    return out
e = rip.parse_toc(raw_toc([(0, 0), (0, 20000), (4, 60000), (0, 70000)]))
assert [x[1:3] for x in e.audio] == [(0, 20000), (20000, 48600)]

class Fake:
    ejected = 0
    def __init__(self, bad=()): self.bad, self.discs = set(bad), [rip.parse_toc(raw_toc([(0, 0), (0, 750), (0, 1510)]))] * 2
    def toc(self):
        if self.ejected >= len(self.discs): raise KeyboardInterrupt
        return self.discs[self.ejected]
    def read(self, s, n):
        if self.bad & set(range(s, s + n)): raise OSError("scratch")
        x = np.arange(s * 588, (s + n) * 588)
        return np.repeat((9000 * np.sin(x * 2 * np.pi * 440 / 44100)).astype("<i2"), 2).tobytes()
    def eject(self): self.ejected += 1

with tempfile.TemporaryDirectory() as d:
    rip.ROOT = Path(d) / "site"; rip.ROOT.mkdir(); rip.AUDIO, rip.TEMP = rip.ROOT / "audio", rip.ROOT / "ripping"
    rip.lookup = lambda _: None
    rip.time.sleep = lambda _: None
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", d + "/remote"], check=True)
    rip.git("init", "-q", "-b", "main"); rip.git("config", "user.name", "t"); rip.git("config", "user.email", "t@t")
    rip.git("remote", "add", "origin", d + "/remote")
    drive = Fake(bad=[100]); rip.run(drive)
    assert drive.ejected == 2 and len(rip.albums()) == 1, "second disc is a repeat"
    a, f = rip.albums()[0]
    assert a["damaged"] == {"1": 1} and not a["named"] and [x["seconds"] for x in a["tracks"]] == [10, 10]
    m = MP3(f / "01.mp3"); assert abs(m.info.length - 10) < .2 and m.info.channels == 1 and m.info.bitrate == 48000
    stick = Path(d) / "stick"; stick.mkdir()
    assert rip.copy_to(stick) == 2 and rip.copy_to(stick) == 0, "second copy has nothing to do"
    new = rip.rename(f, 'Peace: day 1/2 & "more"?'); assert new.name == "Peace day 12  more", new.name
    assert MP3(new / "02.mp3")["TALB"].text == ['Peace: day 1/2 & "more"?']
    rip.copy_to(stick)
    assert [x.name for x in (stick / "CD Talks").iterdir()] == [new.name], "renamed on the stick, not doubled"
    assert MP3(stick / "CD Talks" / new.name / "01.mp3")["TALB"].text == MP3(new / "01.mp3")["TALB"].text
    assert rip.publish("Name talks")
    files = subprocess.run(["git", "-C", d + "/remote", "ls-tree", "-r", "--name-only", "main"], capture_output=True, text=True).stdout
    assert files.count(".mp3") == 2 and "library.json" in files and "ripping" not in files, files
    assert json.loads((rip.ROOT / "library.json").read_text("utf-8"))["albums"][0]["folder"] == new.name
print("ALL OK")
