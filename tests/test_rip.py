"""Rips a made-up CD through the real code, with a fake drive. Run: py tests/test_rip.py"""
import array, json, math, shutil, subprocess, sys, tempfile, threading
from pathlib import Path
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

u = lambda *a: tuple(rip.understand(*a).values())
assert u("KSA May 2005 / Dr. Shakar 2") == ("KSA May 2005", "Dr. Shakar 2", "Dr. Shakar")
assert u("Dr. Shakar 3", "KSA May 2005") == ("KSA May 2005", "Dr. Shakar 3", "Dr. Shakar")
assert u("/ Closing 5/2005", "KSA") == ("", "Closing 5/2005", "")

Real = rip.Label
class Enter(rip.Label):  # presses Enter without typing
    def __init__(self, *a): super().__init__(*a); self.done = True
    def poll(self): pass

class Late(rip.Label):  # does nothing until the rip is over, then acts
    act = None
    def __init__(self, *a): super().__init__(*a); self.m = True
    def poll(self):
        if self.ejected and Late.act: Late.act(self)

class Fake:
    ejected = 0
    def __init__(self, bad=()): self.bad, self.discs = set(bad), [rip.parse_toc(raw_toc([(0, 0), (0, 750), (0, 1510)]))] * 2
    def toc(self):
        if self.ejected >= len(self.discs): raise KeyboardInterrupt
        return self.discs[self.ejected]
    def read(self, s, n):
        if self.bad & set(range(s, s + n)): raise OSError("scratch")
        out = array.array("h")
        for x in range(s * 588, (s + n) * 588):
            out.extend([int(9000 * math.sin(x * math.tau * 440 / 44100)), int(5000 * math.sin(x * math.tau * 300 / 44100))])
        return out.tobytes()
    here = True
    def present(self): return self.here
    def full_speed(self): pass
    def eject(self): self.ejected += 1

with tempfile.TemporaryDirectory() as d:
    rip.ROOT = Path(d) / "site"; rip.ROOT.mkdir(); rip.AUDIO, rip.TEMP = rip.ROOT / "audio", rip.ROOT / "ripping"
    rip.ORIGINALS, rip.WORK, rip.TOOLS = rip.ROOT / "originals", rip.ROOT / "cleaning", rip.ROOT / "tools"
    rip.time.sleep = lambda _: None
    for repo, name in [(rip.ROOT, "main"), (rip.AUDIO / "1", "p1"), (rip.AUDIO / "2", "p2")]:
        repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", f"{d}/{name}"], check=True)
        rip.git("init", "-q", "-b", "main", repo=repo)
        for k, v in (("user.name", "t"), ("user.email", "t@t")): rip.git("config", k, v, repo=repo)
        rip.git("remote", "add", "origin", f"{d}/{name}", repo=repo)
    (rip.ROOT / ".gitignore").write_text("audio/\nripping*/\noriginals/\ncleaning/\ntools/\n")
    library = lambda: json.loads((rip.ROOT / "library.json").read_text("utf-8"))["albums"]
    gone = Fake(bad=range(400, 1510)); gone.here = False; gone.discs = gone.discs[:1]; rip.run(gone)
    assert not rip.albums(), "a CD pulled out half way must not be saved"
    drive = Fake(bad=[100]); rip.run(drive)
    assert drive.ejected == 2 and len(rip.albums()) == 1, "second disc is a repeat"
    a, f = rip.albums()[0]
    assert a["damaged"] == {"1": 1} and not a["named"] and [x["seconds"] for x in a["tracks"]] == [10, 10]
    m = MP3(f / "01.mp3"); assert abs(m.info.length - 10) < .2 and m.info.channels == 2 and m.info.bitrate == 128000
    stick = Path(d) / "stick"; stick.mkdir()
    assert rip.copy_to(stick) == 2 and rip.copy_to(stick) == 0, "second copy has nothing to do"
    new = rip.rename(f, 'KSA May 2005 / Dr. Shakar 1'); assert new.name == "KSA May 2005 - Dr Shakar 1", new.name
    t = MP3(new / "02.mp3"); assert [str(t[k]) for k in ("TALB", "TPE1", "TIT2")] == ["KSA May 2005 - Dr. Shakar 1", "Dr. Shakar", "Dr. Shakar 1, Part 2"]
    assert rip.last_named() == ("KSA May 2005", "Dr. Shakar 2")
    rip.copy_to(stick)
    assert [x.name for x in (stick / "CD Talks").iterdir()] == [new.name], "renamed on the stick, not doubled"
    assert MP3(stick / "CD Talks" / new.name / "01.mp3")["TALB"].text == MP3(new / "01.mp3")["TALB"].text
    assert rip.publish("Name talks")
    tree = lambda n: subprocess.run(["git", "-C", f"{d}/{n}", "ls-tree", "-r", "--name-only", "main"], capture_output=True, text=True).stdout
    assert tree("p1").count(".mp3") == 2 and tree("main").split() == ["library.json"], tree("main")
    assert [(x["part"], x["folder"]) for x in library()] == [(1, new.name)]
    # part 1 is full: the next CD goes to part 2, and stays out of the list until its audio is uploaded
    rip.SITE_LIMIT_MB = .5
    drive = Fake(); drive.discs = [rip.parse_toc(raw_toc([(0, 0), (0, 900)]))]
    rip.git("remote", "set-url", "origin", d + "/nowhere", repo=rip.AUDIO / "2"); rip.Label = Enter; rip.run(drive)
    assert [a["title"] for a, _ in rip.albums()] == ["Dr. Shakar 1", "Dr. Shakar 2"] and rip.albums()[1][0]["series"] == "KSA May 2005"
    assert len(rip.albums()) == 2 and len(library()) == 1, "not uploaded, so not listed"
    rip.git("remote", "set-url", "origin", d + "/p2", repo=rip.AUDIO / "2"); assert rip.publish("Again")
    assert sorted(x["part"] for x in library()) == [1, 2] and tree("p2").count(".mp3") == 1
    authors = lambda n: set(subprocess.run(["git", "-C", f"{d}/{n}", "log", "--format=%ae", "main"], capture_output=True, text=True).stdout.split())
    real, rip.EMAIL = rip.EMAIL, "me@gmail.example"; (rip.ROOT / "x.txt").write_text("x"); assert not rip.push(rip.ROOT, "old")
    (rip.AUDIO / "1" / "x.txt").write_text("x"); assert not rip.push(rip.AUDIO / "1", "old"); rip.EMAIL = real
    assert authors("p1") == {real, "me@gmail.example"}
    files = [tree(n) for n in ("main", "p1", "p2")]; (rip.ROOT / "x.txt").write_text("edited, not committed")
    rip.hide_email()
    assert all(authors(n) == {real} for n in ("main", "p1", "p2")) and files == [tree(n) for n in ("main", "p1", "p2")]
    assert len(library()) == 2 and rip.publish("After"), "uploads still work afterwards"
    one = lambda n: rip.parse_toc(raw_toc([(0, 0), (0, n)]))
    def late(act, *discs):
        Late.act, rip.Label = act, Late
        drive = Fake(); drive.discs = list(discs); rip.run(drive); return [a["title"] for a, _ in rip.albums()], drive
    def typed(l): l.text, l.done = "Dr. Late 1", True
    got, drive = late(typed, one(800)); assert "Dr. Late 1" in got and drive.ejected == 1, "title typed after the rip"
    def nothing(l): Late.act = typed  # the next CD goes in instead; that one then gets a title
    before = len(got); got, drive = late(nothing, one(810), one(820))
    assert len(got) == before + 2 and sum(x.startswith("Untitled") for x in got) == 1 and drive.ejected == 2, got
    def ctrl_c(l): raise KeyboardInterrupt
    got, _ = late(ctrl_c, one(830), one(840)); assert len(got) == before + 3, "Ctrl+C while it asks still saves that CD"
    p3 = rip.AUDIO / "3"; subprocess.run(["git", "init", "-q", "--bare", "-b", "main", f"{d}/p3"], check=True)
    rip.git("init", "-q", "-b", "main", repo=p3); rip.git("config", "user.name", "t", repo=p3); rip.git("remote", "add", "origin", f"{d}/p3", repo=p3)
    # cleaning: a new CD is cleaned before it goes online, older ones follow, originals stay as they were
    (rip.TOOLS).mkdir(); rip.cleaner_path().write_text("x"); calls = []
    def fake(src, dst): calls.append(src); shutil.copy2(src, dst); open(dst, "ab").write(b"CLEAN")
    rip.clean_track = fake; rip.SITE_LIMIT_MB = 900
    before = {a["id"]: (f / a["tracks"][0]["file"]).read_bytes() for a, f in rip.albums()}
    Late.act = typed; rip.Label = Late; drive = Fake(); drive.discs = [one(850)]; rip.run(drive, True, True)
    assert len(calls) == 1, "ripping only cleans new CDs"
    w = threading.Thread(target=rip.background, args=((q := rip.queue.Queue()), True, True, True)); w.start(); q.put(None); w.join(120)
    assert "originals" in str(calls[0]) and "Late" in str(calls[0]), calls[0]
    assert all(a["cleaned"] == rip.CLEANER for a, _ in rip.albums()) and len(rip.albums()) == len(before) + 1
    kept = {json.loads(q.read_text("utf-8"))["id"]: q.parent for q in rip.ORIGINALS.glob("*/album.json")}
    assert all((kept[k] / "01.mp3").read_bytes()[-2000:] == v[-2000:] for k, v in before.items()), "originals kept"
    assert not any((f / "01.mp3").read_bytes().endswith(b"CLEAN") for f in kept.values()) and not rip.WORK.exists()
    assert len(library()) == len(rip.albums()) and not rip.waiting() and "originals" not in tree("main")
    n = len(calls); w = threading.Thread(target=rip.background, args=((q := rip.queue.Queue()), True, True, True)); w.start(); q.put(None); w.join(60)
    assert len(calls) == n and not w.is_alive(), "nothing is cleaned twice"
    def broken(src, dst): raise OSError("no good")
    rip.clean_track = broken; drive = Fake(); drive.discs = [one(860)]; rip.run(drive, True, True)
    bad = [a for a, _ in rip.albums() if "cleaned" not in a]; assert len(bad) == 1 and len(library()) == len(rip.albums()), "still goes online"
    # private CDs: names from the database, no cleaning, and nothing readable online
    def boom(*_): raise AssertionError("must not clean these")
    rip.clean_track = boom; rip.Label = Enter; rip.lookup = lambda _: {"title": "Yoga Nidra", "speaker": "A. Teacher", "tracks": ["Welcome"]}
    listed = len(library()); drive = Fake(); drive.discs = [one(870)] * 2; rip.run(drive, True, True, store=True)
    (a, f), = rip.private(); assert (a["series"], a["title"], a["speaker"], a["tracks"][0]["title"]) == ("Kripalu", "Yoga Nidra", "A. Teacher", "Welcome")
    assert drive.ejected == 2 and len(library()) == listed and not rip.waiting() and rip.is_locked(a), "recognised the second time"
    full = json.loads((rip.ROOT / "library.json").read_text("utf-8")); assert len(full["private"]) == 1
    part, code = a["locked_as"].split("/"); box = rip.AUDIO / part / code
    assert {x.name for x in box.iterdir()} == {"01.bin", "meta.bin"} and f"{code}/01.bin" in tree("p" + part)
    log = "".join(subprocess.run(["git", "-C", f"{d}/{n}", "log", "--format=%B", "--name-only"], capture_output=True, text=True).stdout for n in ("main", "p1", "p2", "p3"))
    everything = log.encode() + (rip.ROOT / "library.json").read_bytes() + (box / "01.bin").read_bytes() + (box / "meta.bin").read_bytes()
    assert not any(w in everything for w in (b"Kripalu", b"Nidra", b"Teacher", b"Welcome", rip.passcode().encode())), "a name leaked"
    sealed = (box / "01.bin").read_bytes(); assert rip.cipher().decrypt(sealed[:12], sealed[12:], f"{code}/01.bin:0".encode()) == (f / "01.mp3").read_bytes()
    s2 = Path(d) / "stick2"; s2.mkdir(); rip.copy_to(s2); assert (s2 / "CD Talks" / "Kripalu - Yoga Nidra" / "01.mp3").exists(), "readable on the jump drive"
    was = (box / "meta.bin").read_bytes(); rip.rename(f, "Kripalu / Deep Rest"); assert (box / "meta.bin").read_bytes() != was and rip.publish("Update names")
    assert "Deep Rest" not in (rip.ROOT / "library.json").read_text("utf-8")
    # keys: a stale Enter is dropped, an upload message does not eat the question, Enter takes the suggestion
    import types, io, contextlib
    keys = list("\r")
    kb = types.SimpleNamespace(kbhit=lambda: bool(keys), getwch=lambda: keys.pop(0)); sys.modules["msvcrt"] = kb
    l = Real("  Title: ", "Dr. X 2"); l.poll(); assert not l.done
    rip.asking = l; out = io.StringIO()
    with contextlib.redirect_stdout(out):
        t = threading.Thread(target=lambda: rip.print("  Online: Y")); t.start(); t.join()
        keys += "\r"; l.poll()
    assert l.done and "Online: Y\n  Title: " in out.getvalue() and "this one is: Dr. X 2" in out.getvalue()
print("ALL OK")
