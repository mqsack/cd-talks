"""Rip CDs of talks to MP3, one after another, and publish them to the player.

  py rip.py           rip every disc put in the drive, until Ctrl+C
  py rip.py name      give proper titles to CDs that were ripped without one
  py rip.py usb       copy every talk to a jump drive, now and after each new CD
  py rip.py publish   rebuild library.json and push to GitHub
  py rip.py setup     create the GitHub repos and web pages (safe to run again)
Options: --drive E   --no-publish
"""
import argparse, base64, builtins, ctypes, hashlib, json, os, queue, re, shutil, subprocess, sys, threading, time, webbrowser
import urllib.request
from datetime import datetime
from pathlib import Path

KBPS = 128           # stereo, constant bit rate. About 58 MB an hour, 71 MB for a full 74-minute CD.
SITE_LIMIT_MB = 900  # GitHub Pages sites can hold 1 GB, so the audio is split over several repos
PARTS = 3            # made by setup: room for about 36 full CDs
EMAIL = "269340893+mqsack@users.noreply.github.com"  # keeps the real address out of public commits
OWNER, NAME = "mqsack", "cd-talks"  # audio repos are cd-talks-1, cd-talks-2 and so on
SECTOR = 2352        # bytes of audio in one CD sector, 75 sectors a second
CHUNK = 20           # sectors per read. Windows allows about 27.
ROOT = Path(__file__).resolve().parent
AUDIO, TEMP = ROOT / "audio", ROOT / "ripping"


asking = None  # the Label waiting for a title, if any


def print(*words, **how):
    """Uploads report from another thread. Put their messages above the title question, then show the question again."""
    label = asking
    if label and not label.done and threading.current_thread() is not threading.main_thread():
        text = " ".join(map(str, words))
        builtins.print(f"\r\x1b[K{text}\n{label.prompt}{label.text}", end="", flush=True)
    else:
        builtins.print(*words, **how)


# ---------- the disc ----------
class Toc:
    """tracks: list of (number, first sector, end sector, is_audio)"""
    def __init__(self, first, last, starts, controls, leadout):
        self.first, self.last, self.tracks = first, last, []
        ends = starts[1:] + [leadout]
        for i, (s, e) in enumerate(zip(starts, ends)):
            audio = not controls[i] & 4
            if audio and i + 1 < len(starts) and controls[i + 1] & 4:
                e -= 11400  # gap before the data session on an enhanced CD
            self.tracks.append((first + i, s, e, audio))
        self.audio = [t for t in self.tracks if t[3]]

    def disc_id(self):
        """MusicBrainz disc ID. Also how we recognise a disc we already have."""
        nums = [0] * 100
        nums[0] = self.audio[-1][2] + 150
        for n, s, _, _ in self.audio:
            nums[n] = s + 150
        text = "%02X%02X" % (self.audio[0][0], self.audio[-1][0]) + "".join("%08X" % n for n in nums)
        code = base64.b64encode(hashlib.sha1(text.encode()).digest()).decode()
        return code.translate(str.maketrans("+/=", "._-"))


class Drive:
    """A CD drive on Windows, read directly. No admin rights needed."""
    READ_TOC, RAW_READ, EJECT, SET_SPEED = 0x24000, 0x2403E, 0x2D4808, 0x24060

    def __init__(self, letter):
        from ctypes import wintypes as w
        self.letter = letter
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateFileW.restype = w.HANDLE
        self.k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        self.k.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD,
                                           ctypes.POINTER(w.DWORD), w.LPVOID]
        self.k.CloseHandle.argtypes = [w.HANDLE]
        self.h = None

    @staticmethod
    def find(kind=5):  # 5 is a CD drive, 2 a jump drive
        k = ctypes.windll.kernel32
        return [c for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
                if k.GetLogicalDrives() >> i & 1 and k.GetDriveTypeW(f"{c}:\\") == kind]

    def open(self):
        self.close()
        h = self.k.CreateFileW(rf"\\.\{self.letter}:", 0x80000000, 3, None, 3, 0, None)
        if h in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        self.h = h

    def close(self):
        if self.h is not None:
            self.k.CloseHandle(self.h)
            self.h = None

    def _io(self, code, data, size):
        out, got = ctypes.create_string_buffer(size or 1), ctypes.c_ulong()
        if not self.k.DeviceIoControl(self.h, code, data, len(data) if data else 0,
                                      out if size else None, size, ctypes.byref(got), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return out.raw[:got.value]

    def toc(self):
        """The table of contents, or None while there is no disc."""
        try:
            self.open()
            return parse_toc(self._io(self.READ_TOC, None, 804))
        except OSError:
            self.close()
            return None

    def read(self, sector, count):
        req = (sector * 2048).to_bytes(8, "little") + count.to_bytes(4, "little") + (2).to_bytes(4, "little")
        data = self._io(self.RAW_READ, req, count * SECTOR)
        if len(data) != count * SECTOR:
            raise OSError("short read")
        return data

    def full_speed(self):
        """Ask for the fastest read speed. Some drives ignore this, which is fine."""
        try:
            self._io(self.SET_SPEED, bytes(4) + b"\xff" * 4 + bytes(4), 0)
        except OSError:
            pass

    def present(self):
        try:
            self._io(self.READ_TOC, None, 804)
            return True
        except OSError:
            return False

    def eject(self):
        try:
            if self.h is None:
                self.open()
            self._io(self.EJECT, None, 0)
        except OSError:
            print("  Could not open the tray. Press the button on the drive.")
        self.close()


def parse_toc(raw):
    first, last = raw[2], raw[3]
    starts, controls = [], []
    for i in range(last - first + 2):
        d = raw[4 + i * 8: 12 + i * 8]
        starts.append((d[5] * 60 + d[6]) * 75 + d[7] - 150)
        controls.append(d[1] & 15)
    return Toc(first, last, starts[:-1], controls[:-1], starts[-1])


def read_ahead(drive, start, end):
    """Yields (audio, bad sectors), reading in its own thread so the disc never waits for the encoder."""
    pipe, quit_ = queue.Queue(200), threading.Event()  # about 9 MB

    def put(x):
        while not quit_.is_set():
            try:
                return pipe.put(x, timeout=.5)
            except queue.Full:
                pass

    def reader():
        try:
            s = start
            while s < end and not quit_.is_set():
                n = min(CHUNK, end - s)
                pcm, bad = read_careful(drive, s, n)
                if bad == n and not drive.present():
                    raise OSError("the CD came out or the drive was unplugged")
                put((pcm, bad))
                s += n
            put(None)
        except BaseException as err:
            put(err)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        while (x := pipe.get()) is not None:
            if isinstance(x, BaseException):
                raise x
            yield x
    finally:
        quit_.set()
        t.join()  # the next track must not start while this one is still reading


def read_careful(drive, sector, count):
    """Returns (audio, number of unreadable sectors). Unreadable ones become silence."""
    for pause in (0, .3):
        time.sleep(pause)
        try:
            return drive.read(sector, count), 0
        except OSError:
            pass
    out, bad = b"", 0
    for s in range(sector, sector + count):
        for tries in range(4):
            try:
                out += drive.read(s, 1)
                break
            except OSError:
                time.sleep(.1 * tries)
        else:
            out += bytes(SECTOR)
            bad += 1
        if bad >= 5 and bad == s - sector + 1:  # a dead patch: do not grind through every sector
            rest = sector + count - s - 1
            return out + bytes(SECTOR * rest), bad + rest
    return out, bad


# ---------- making the MP3s ----------
def rip_track(drive, start, end, path, tick):
    import lameenc
    enc = lameenc.Encoder()
    enc.set_bit_rate(KBPS); enc.set_in_sample_rate(44100); enc.set_channels(2); enc.set_quality(2); enc.silence()
    bad = 0
    with open(path, "wb") as f:
        for pcm, b in read_ahead(drive, start, end):
            bad += b
            f.write(enc.encode(pcm))
            tick(len(pcm) // SECTOR)
        f.write(enc.flush())
    return bad


def full_name(album):
    return " - ".join(x for x in (album.get("series"), album["title"]) if x)


def tag(path, album, number, total, title):
    from mutagen.id3 import ID3, TALB, TIT2, TPE1, TRCK
    t = ID3()
    # a car screen often shows only the track title, so it carries the talk's name
    t.add(TIT2(3, album["title"] if total == 1 else f"{album['title']}, {title}")); t.add(TALB(3, full_name(album)))
    t.add(TPE1(3, album["speaker"] or album.get("series") or "Talks")); t.add(TRCK(3, f"{number}/{total}"))
    t.save(path, v2_version=3)


# ---------- names: "KSA May 2005 / Dr. Shakar 2" is series / speaker and number ----------
def understand(typed, series=""):
    """Without a slash the series stays the same as before. "/ Title" means no series."""
    m = re.match(r"(.*?)\s/\s+(.+)", " " + typed.strip())
    title = (m[2] if m else typed).strip()
    n = re.match(r"(.+?)\s+#?\d{1,3}$", title)
    return {"series": m[1].strip() if m else series, "title": title, "speaker": n[1] if n else ""}


def last_named():
    """The most recent titled CD, from either drive: (series, suggested next title)."""
    done = [a for a, _ in albums() if a["named"]]
    if not done:
        return "", ""
    a = max(done, key=lambda a: a["added"])
    taken = {x["title"] for x in done if x.get("series") == a.get("series")}
    n = re.match(r"(.+?\s+#?)(\d{1,3})$", a["title"])
    if not n:
        return a.get("series", ""), ""
    k = int(n[2]) + 1
    while f"{n[1]}{k}" in taken:
        k += 1
    return a.get("series", ""), f"{n[1]}{k}"


# ---------- the library ----------
def part_dirs():
    """audio/1, audio/2 ... Each is its own git repo and its own web page."""
    return sorted((p for p in AUDIO.glob("*") if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name))


def megabytes(folder):
    return sum(p.stat().st_size for p in folder.rglob("*.mp3")) / 1e6


def part_with_room(mb):
    for p in part_dirs():
        if megabytes(p) + mb <= SITE_LIMIT_MB:
            return p
    new = AUDIO / str(len(part_dirs()) + 1)
    new.mkdir(parents=True)
    return new


def folder_name(title, part):
    name = re.sub(r"[^\w -]+", "", title).strip()[:70].strip() or "Talk"
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name):
        name += " talk"
    path, n = part / name, 2
    while any((p / path.name).exists() for p in part_dirs()):  # unique everywhere: the jump drive has one folder
        path, n = part / f"{name} {n}", n + 1
    return path


def albums():
    found = [(json.loads(p.read_text("utf-8")), p.parent) for p in AUDIO.glob("*/*/album.json")]
    natural = lambda s: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", s)]
    return sorted(found, key=lambda a: (not a[0].get("series"), natural(a[0].get("series", "")), natural(a[0]["title"])))


def save_album(folder, album):
    (folder / "album.json").write_text(json.dumps(album, indent=1, ensure_ascii=False), "utf-8")


def build_library():
    """Lists only talks whose audio has reached GitHub, so the player never offers a missing one."""
    online = {}
    for p in part_dirs():
        r = git("ls-tree", "-r", "--name-only", "-z", "origin/main", repo=p) if (p / ".git").exists() else None
        online[p] = set(r.stdout.split("\0")) if r and not r.returncode else set()
    out = [{**{k: a[k] for k in ("id", "title", "speaker", "tracks")}, "series": a.get("series", ""), "part": int(f.parent.name), "folder": f.name}
           for a, f in albums() if f"{f.name}/album.json" in online[f.parent]]
    (ROOT / "library.json").write_text(json.dumps({"albums": out}, indent=1, ensure_ascii=False), "utf-8")
    return out


def rename(folder, typed, series=""):
    album = json.loads((folder / "album.json").read_text("utf-8"))
    album.update(understand(typed, series), named=True)
    for i, t in enumerate(album["tracks"], 1):
        tag(folder / t["file"], album, i, len(album["tracks"]), t["title"])
    save_album(folder, album)
    new = folder_name(full_name(album), folder.parent)
    folder.rename(new)
    return new


# ---------- publishing ----------
def git(*args, repo=None):
    for _ in range(20):
        r = subprocess.run(["git", "-C", str(repo or ROOT), "-c", "core.compression=0", "-c", f"user.email={EMAIL}", *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if not (r.returncode and "index.lock" in r.stderr):
            break
        time.sleep(1)  # the window for the other drive is using git
    return r


def push(repo, message, *paths):
    """Commit and push one repo. Returns an error message, or None when it is all on GitHub."""
    if not (repo / ".git").exists() or git("remote", "get-url", "origin", repo=repo).returncode:
        return "not on GitHub yet. Run setup.bat"
    git("add", "-A", "--", *(paths or ["."]), repo=repo)
    if git("diff", "--cached", "--quiet", repo=repo).returncode:
        r = git("commit", "-m", message, repo=repo)
        if r.returncode:
            return (r.stderr or r.stdout).strip()[-300:]
    r = git("rev-list", "--count", "origin/main..HEAD", repo=repo)
    if r.returncode or r.stdout.strip() != "0":
        # Git's default buffer is 1 MB and GitHub can cut off a larger upload sent in pieces, so send it whole.
        # Same setting as the dane-music repos.
        # The second try uses the older HTTP version, which some routers and security software handle better.
        for extra in ([], ["-c", "http.version=HTTP/1.1"]):
            r = git("-c", "http.postBuffer=524288000", *extra, "push", "-u", "origin", "HEAD:main", repo=repo)
            if not r.returncode:
                return None
        (ROOT / "upload-error.txt").write_text(f"{datetime.now()} {repo}\n{r.stderr}", "utf-8")
        return r.stderr.strip()[-300:]
    return None


def publish(message):
    ok = True
    for p in part_dirs():
        if any(p.glob("*/album.json")):
            err = push(p, message)
            if err:
                ok = False
                print(f"  Upload of audio part {p.name} did not work: {err}\n"
                      "  The MP3s are safe here. It is tried again after the next CD, or run: py rip.py publish")
    build_library()
    player = [n for n in ("library.json", "index.html", "sw.js", "manifest.json", "icon.png", "art") if (ROOT / n).exists()]
    err = push(ROOT, message, *player)
    if err:
        ok = False
        print(f"  The player's list was not updated: {err}")
    if ok:
        print(f"  Online: {message}")
    return ok


def setup():
    """Create the player repo and the audio repos, each with a web page. Skips whatever is already done."""
    gh = shutil.which("gh")
    if gh and subprocess.run([gh, "auth", "status"], capture_output=True).returncode:
        subprocess.run([gh, "auth", "login"])
    todo = [(ROOT, NAME)]
    for n in range(1, max(PARTS, len(part_dirs())) + 1):
        part = AUDIO / str(n)
        part.mkdir(parents=True, exist_ok=True)
        (part / ".nojekyll").touch()
        (part / ".gitattributes").write_text("*.mp3 binary\n*.json text eol=lf\n", "utf-8")
        (part / "README.md").write_text(f"# CD talks, audio part {n}\n\nFiles for the [player](https://{OWNER}.github.io/{NAME}/).\n", "utf-8")
        todo.append((part, f"{NAME}-{n}"))
    for repo, name in todo:
        full = f"{OWNER}/{name}"
        print(f"\n{full}")
        if not (repo / ".git").exists():
            git("init", "-b", "main", repo=repo)
        if git("remote", "get-url", "origin", repo=repo).returncode:
            made = gh and not subprocess.run([gh, "repo", "create", full, "--public"]).returncode
            if not made:
                webbrowser.open(f"https://github.com/new?owner={OWNER}&name={name}&visibility=public")
                input("  In the page that opened: keep the name, choose Public, add nothing else, click Create.\n  Then press Enter here. ")
            git("remote", "add", "origin", f"https://github.com/{full}.git", repo=repo)
        err = push(repo, "Set up")
        if err:
            print("  Could not upload:", err, "\n  Fix that, then run setup.bat again.")
            return
        if gh:
            subprocess.run([gh, "api", "-X", "POST", f"repos/{full}/pages", "-f", "source[branch]=main",
                            "-f", "source[path]=/"], capture_output=True)
        if not page_is_on(name):
            for _ in range(6 if gh else 0):
                time.sleep(10)
                if page_is_on(name):
                    break
            else:
                webbrowser.open(f"https://github.com/{full}/settings/pages")
                input("  In the page that opened: under Branch choose main, then Save.\n  Then press Enter here. ")
        print("  Done.")
    publish("Update library")
    print(f"\nAll set. Her player: https://{OWNER}.github.io/{NAME}/")


def hide_email():
    """Rewrite the authors of old commits to the private address and replace them on GitHub. Files are not touched."""
    if any(ROOT.glob("ripping*")):
        return print("A ripping window is still open, or a CD is half done. Finish that and close it, then run this again.")
    if not publish("Update library"):
        return print("Not everything is uploaded yet, so nothing was changed. Try again after the uploads work.")
    for repo in [ROOT, *part_dirs()]:
        name = repo.name if repo == ROOT else f"audio part {repo.name}"
        err = push(repo, "Update project files")
        shown = lambda: set(git("log", "--format=%ae%n%ce", "HEAD", repo=repo).stdout.split())
        if err:
            print(f"  {name}: skipped, {err}")
            continue
        if shown() <= {EMAIL}:
            print(f"  {name}: already clean")
            continue
        before = git("rev-parse", "HEAD", "HEAD^{tree}", repo=repo).stdout.split()
        r = git("filter-branch", "-f", "--env-filter",
                f"GIT_AUTHOR_EMAIL='{EMAIL}'; GIT_COMMITTER_EMAIL='{EMAIL}'; export GIT_AUTHOR_EMAIL GIT_COMMITTER_EMAIL",
                "HEAD", repo=repo)
        same = git("rev-parse", "HEAD^{tree}", repo=repo).stdout.strip() == before[1]
        if not r.returncode and same and shown() <= {EMAIL}:
            r = git("push", f"--force-with-lease=main:{before[0]}", "origin", "HEAD:main", repo=repo)
            if not r.returncode:
                print(f"  {name}: cleaned")
                continue
        git("reset", "--soft", before[0], repo=repo)  # back to how it was; the files never changed
        print(f"  {name}: not changed. {r.stderr.strip()[-300:]}")
    print("Finished.")


def page_is_on(name):
    try:
        with urllib.request.urlopen(f"https://{OWNER}.github.io/{name}/README.md", timeout=10) as r:
            return r.status == 200
    except OSError:
        return False


# ---------- the jump drive ----------
USB_FOLDER = "CD Talks"


def usb_sticks():
    return [Path(f"{c}:\\") for c in Drive.find(2) if os.path.exists(f"{c}:\\")] if os.name == "nt" else []


def copy_to(stick):
    """Copies what is missing or different. Never deletes anything from the stick."""
    target, copied = stick / USB_FOLDER, 0
    target.mkdir(exist_ok=True)
    there = {}
    for p in target.glob("*/album.json"):
        try:
            there[json.loads(p.read_text("utf-8"))["id"]] = p.parent
        except (ValueError, KeyError):
            pass  # a copy that was cut short; it is copied again below
    for album, folder in albums():
        dest = target / folder.name
        old = there.get(album["id"])
        if old and old != dest and not dest.exists():
            old.rename(dest)  # it was given a proper title since the last copy
        dest.mkdir(exist_ok=True)
        info = dest / "album.json"
        same = info.exists() and info.read_bytes() == (folder / "album.json").read_bytes()
        # album.json goes last, so its presence means the talk is complete
        for f in sorted(folder.iterdir(), key=lambda f: f.name == "album.json"):
            to = dest / f.name
            if same and to.exists() and to.stat().st_size == f.stat().st_size:
                continue
            shutil.copy2(f, to)
            if to.stat().st_size != f.stat().st_size:
                raise OSError(f"{f.name} did not copy completely")
            copied += f.suffix == ".mp3"
    return copied


def backup_new():
    """After each CD: update any plugged-in stick that was set up with `usb`."""
    for stick in usb_sticks():
        if (stick / USB_FOLDER).is_dir():
            try:
                copy_to(stick)
                print(f"  Copied to the jump drive ({stick}).")
            except OSError as err:
                print(f"  Jump drive copy failed: {err}. Run Copy to jump drive.bat again later.")


def usb():
    sticks = usb_sticks()
    if not sticks:
        return print("No jump drive found. Plug one in and run this again.")
    pick = sticks[0]
    if len(sticks) > 1:
        want = input(f"Which drive letter? ({', '.join(str(s)[0] for s in sticks)}): ").strip().upper()[:1]
        pick = next((s for s in sticks if want and str(s)[0] == want), None)
        if not pick:
            return print("Nothing was copied.")
    have, need = albums(), sum(p.stat().st_size for p in AUDIO.rglob("*.mp3"))
    print(f"Copying {len(have)} talks ({need / 1e6:.0f} MB) to {pick}{USB_FOLDER}")
    try:
        n = copy_to(pick)
    except OSError as err:
        return print(f"The copy stopped: {err}. Check the space on the drive, then run this again.")
    print(f"Done. {n} new files copied, everything is on the drive. Eject it in Windows before unplugging it.")


# ---------- the loop ----------
class Label:
    """Reads a typed title without ever holding up the ripping."""
    def __init__(self, prompt="  Title: ", suggested=""):
        self.prompt, self.suggested = prompt, suggested
        self.text, self.done, self.ejected, self.quit, self.finished = "", False, False, False, 0
        try:
            import msvcrt
            self.m = msvcrt
            while msvcrt.kbhit():  # an Enter pressed earlier must not answer this question
                msvcrt.getwch()
        except ImportError:
            self.m = None

    def poll(self):
        while self.m and not self.done and self.m.kbhit():
            c = self.m.getwch()
            if c == "\x03":
                raise KeyboardInterrupt
            if c in "\0\xe0":
                self.m.getwch()  # arrow and function keys send two codes
            elif c == "\r":
                if not self.text.strip() and not self.suggested:
                    continue  # nothing to accept
                self.done = True
                print(f"\n  OK, this one is: {self.text.strip() or self.suggested}")
            elif c == "\b":
                if self.text:
                    self.text = self.text[:-1]
                    print("\b \b", end="", flush=True)
            elif c.isprintable():
                self.text += c
                print(c, end="", flush=True)


def wait_for_title(drive, toc, label, minutes=10):
    """The CD is done but has no title yet. Open the tray and keep asking until the next CD goes in."""
    print(f"\a\n  Ripped, but it still needs a title. (Next CD in = leave it untitled)\n{label.prompt}{label.text}", end="", flush=True)
    drive.eject()
    label.ejected = True
    give_up = time.monotonic() + minutes * 60
    look = 0
    while not label.done and time.monotonic() < give_up:
        label.poll()
        if time.monotonic() > look and not label.text:  # never cut off someone who is typing
            look = time.monotonic() + 2
            new = drive.toc()
            if new and new.audio and new.disc_id() != toc.disc_id():
                return
        time.sleep(.05)


def rip_disc(drive, toc, label, series="", suggested="", stop=None):
    """Rip everything to the temp folder, then move it into the library in one step."""
    shutil.rmtree(TEMP, ignore_errors=True)
    TEMP.mkdir()
    total, state = sum(e - s for _, s, e, _ in toc.audio), {"n": 0, "error": None, "bad": {}}
    tracks = []

    def tick(n):
        if stop and stop.is_set():
            raise InterruptedError
        state["n"] += n

    def work():
        try:
            drive.full_speed()
            for i, (num, s, e, _) in enumerate(toc.audio):
                name = f"{i + 1:02d}.mp3"
                bad = rip_track(drive, s, e, TEMP / name, tick)
                if bad:
                    state["bad"][i + 1] = bad
                tracks.append({"file": name, "title": f"Part {i + 1}", "seconds": round((e - s) / 75)})
        except BaseException as err:
            state["error"] = err

    t = threading.Thread(target=work, daemon=True)
    t.start()
    shown = -1
    while t.is_alive():
        label.poll()
        pct = 100 * state["n"] // total
        if pct != shown:
            shown = pct
            print(f"\x1b]0;Ripping {pct}%\x07", end="", flush=True)  # window title, so it never mixes with typing
        t.join(.05)
    label.finished = time.monotonic()
    label.poll()
    if state["error"]:
        print()
        raise state["error"]
    if label.m and not label.done:
        try:
            wait_for_title(drive, toc, label)
        except KeyboardInterrupt:
            label.quit = True  # save this CD first, then stop
    if not label.done:
        print()
    typed = label.text.strip() or (suggested if label.done else "")  # Enter alone takes the suggestion
    names = understand(typed, series) if typed else {
        "series": "", "title": f"Untitled talk {datetime.now():%Y-%m-%d %H%M}", "speaker": ""}
    album = {"id": toc.disc_id(), **names, "named": bool(typed),
             "added": datetime.now().isoformat(timespec="seconds"), "tracks": tracks}
    if state["bad"]:
        album["damaged"] = state["bad"]
    for i, tr in enumerate(tracks, 1):
        tag(TEMP / tr["file"], album, i, len(tracks), tr["title"])
    save_album(TEMP, album)
    TEMP.rename(folder_name(full_name(album), part_with_room(megabytes(TEMP))))
    return album


def run(drive, do_publish=True):
    jobs = queue.Queue()

    def publisher():
        while (msg := jobs.get()) is not None:
            for job in (backup_new, lambda: do_publish and publish(msg)):
                try:
                    job()
                except Exception as err:
                    print("  Copy or upload problem:", err)
    pub = threading.Thread(target=publisher, daemon=True)
    pub.start()
    stop, count = threading.Event(), 0
    AUDIO.mkdir(exist_ok=True)
    if do_publish and not any((p / ".git").exists() for p in part_dirs()):
        print("Note: run setup.bat once so new CDs can go online.")
    if do_publish and len(build_library()) < len(albums()):
        print("Sending CDs that are not online yet. You can start ripping meanwhile.")
        jobs.put("Add earlier CDs")
    print("Put in a CD. Press Ctrl+C when you are finished.")
    try:
        while True:
            toc = drive.toc()
            if not toc:
                time.sleep(2)
                continue
            if not toc.audio:
                print("\nThat is a data disc, not an audio CD.")
                drive.eject()
                continue
            have = next((a for a, _ in albums() if a["id"] == toc.disc_id()), None)
            if have:
                print(f"\nAlready have \"{full_name(have)}\". Next CD, please.")
                drive.eject()
                time.sleep(3)
                continue
            minutes = sum(e - s for _, s, e, _ in toc.audio) // 75 // 60
            print(f"\nCD found: {len(toc.audio)} tracks, {minutes} minutes. Ripping now.")
            series, suggested = last_named()
            if series:
                print(f"  Series: {series}   (to change it, type: New series / Title)")
                ask = "Title"
            else:
                print("  Type it like this:  KSA May 2005 / Dr. Shakar 1")
                ask = "Series / Title"
            global asking
            began = time.monotonic()
            asking = label = Label(f"  {ask}{f' [press Enter for {suggested}, or type another]' if suggested else ''}: ", suggested)
            print(label.prompt, end="", flush=True)
            try:
                album = rip_disc(drive, toc, label, series, suggested, stop)
            except OSError as err:
                asking = None
                print(f"  This CD could not be ripped ({err}). Wipe it and try again.")
                drive.eject()
                time.sleep(3)
                continue
            asking = None
            count += 1
            took = label.finished - began
            print(f"  Ripped in {took / 60:.0f} min ({minutes * 60 / max(took, 1):.0f}x speed).")
            print(f"  Saved \"{full_name(album)}\".")
            for n, bad in album.get("damaged", {}).items():
                print(f"  Track {n} has about {max(1, round(bad / 75))}s of damage, left silent. Listen to that one.")
            if not do_publish:
                build_library()
            jobs.put(f"Add {full_name(album)}")
            if not label.ejected:  # otherwise the next CD may already be in
                drive.eject()
            if label.quit:
                raise KeyboardInterrupt
            print("\aReady for the next CD.")
            time.sleep(3)
    except KeyboardInterrupt:
        stop.set()
        asking = None
        print(f"\nStopping. {count} CD{'' if count == 1 else 's'} ripped this time. Finishing any upload.")
    jobs.put(None)
    pub.join()
    shutil.rmtree(TEMP, ignore_errors=True)
    if any(not a["named"] for a, _ in albums()):
        print("Some CDs have no title yet. To name them: py rip.py name")


def name_all():
    todo = [(a, f) for a, f in albums() if not a["named"]]
    if not todo:
        return print("Every CD has a title.")
    for a, f in todo:
        print(f"\n{a['title']}: {len(a['tracks'])} tracks, {sum(t['seconds'] for t in a['tracks']) // 60} min\n  {f / a['tracks'][0]['file']}")
        series = last_named()[0]
        typed = input(f"  Title, like Dr. Shakar 1{f', in {series}' if series else ''}. Or Series / Title. Enter to skip: ").strip()
        if typed:
            rename(f, typed, series)
    backup_new()
    publish("Name talks")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", nargs="?", default="rip", choices=["rip", "name", "usb", "publish", "setup", "hide-email"])
    p.add_argument("--drive"); p.add_argument("--no-publish", action="store_true")
    a = p.parse_args()
    if a.action == "name":
        return name_all()
    if a.action == "setup":
        return setup()
    if a.action == "hide-email":
        return hide_email()
    if a.action == "usb":
        return usb()
    if a.action == "publish":
        return publish("Update library")
    if os.name != "nt":
        sys.exit("Ripping needs Windows.")
    os.system("")  # turns on window-title codes in older consoles
    letters = [a.drive.strip(":\\").upper()] if a.drive else Drive.find()
    if not letters:
        sys.exit("No CD drive found. Check the USB cable and try again.")
    for other in letters[1:]:  # one window per drive, so they rip side by side
        subprocess.Popen([sys.executable, __file__, "--drive", other] + ["--no-publish"] * a.no_publish,
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
    global TEMP
    TEMP = ROOT / f"ripping-{letters[0]}"
    print(f"Drive {letters[0]}:")
    run(Drive(letters[0]), not a.no_publish)


if __name__ == "__main__":
    main()
