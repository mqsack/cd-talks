# CD talks: notes for coding agents

Windows ripper (`rip.py`) plus a static player (`index.html`, `sw.js`) on GitHub Pages, from `main`, root folder.
Pushing to `main` publishes. The ripping PC pushes by itself after each CD, so pull before you change anything.

- `audio/<part>/<Title>/album.json` is the source of truth for a CD. `library.json` is built from those by `rip.py`; never edit it by hand.
- `id` is the MusicBrainz disc ID. It spots repeat discs and keys saved positions on the phone. Do not change it.
- Two or more drives: one window (process) per drive, sharing the same folder and git repo.
- Drives on hand: LG GSA-E40L (own 12 V supply) and MSI UO882 (USB powered). Drive D works at up to 27x.
- Names: `series` (KSA May 2005), `title` (Dr. Shakar 2), `speaker` (title without its number). See `understand()`.
  These CDs are in no online database, so there is no lookup.
- Rips go to `ripping-<drive>/` (ignored by git) and move to `originals/` only when complete, so half a CD is never published.
- The ripper reads the drive with Windows IOCTLs through ctypes. No admin rights and no external ripper.
- Nothing may block the loop: a missing title, no internet or a failed push must not stop the next CD.
- Order: rip to `originals/` (this PC only), clean in `cleaning/`, move to `audio/`, upload. Cleaning runs in a background thread
  with DeepFilterNet at full strength (Matt chose it by ear), then EQ and leveling: see `prepare()` and `clean_track()`.
  `cleaned` in album.json says how. To redo a talk, clean again from `originals/`, never from `audio/`.
  It is made for speech, so check singing or chanting by ear. If cleaning fails, the CD goes online as ripped.
- `keep_as_ripped` in album.json means: never clean this one (DR. LAD - Chants, because the cleaner removes singing).
  Series in `AS_RIPPED` (Kripalu) get it automatically.
- A passcode-locked mode for private CDs was built and dropped on 30 Dec 2026 (commit 720e851 has it). Matt confirmed every CD is a free recording.
- `tools/deep-filter.exe` is downloaded only after the person says yes in the window, and its checksum is verified.
- 128 kbps stereo, constant bit rate (Matt asked for better than 48). Constant matters: seeking is wrong in Safari without it.
- Look: plain and quiet, like the Danesounds player: system font, flat soft colors from the `Ayurveda-PPT` deck, light and dark.
  Matt tried and rejected arches, garlands, mandalas, decorative fonts and strong photos. Photos are faded, on series tiles only.
  Files are in `art/`; if you change one, bump `SHELL` in `sw.js`.
- Colors: one per series (`TONES` in `index.html`), the hues of the deck. A new series takes a spare one; give it its own there.
- On opening or returning, the player compares itself and the list with the server and reloads when idle (`update()`), like feel-better-sounds.
- Screens: series tiles, then that series' talks grouped by speaker, then the player. At the end of a talk the next one in the series starts.
- Player: one `<audio>` element, and the next part is prepared early, so it goes on with the phone locked. Buttons are large because it is used in a car.
- Only publish material the owner has the right to share. The repo is public.

Tests: `py tests/test_rip.py`. It uses a fake drive, so it needs no CD.

## Where the audio lives
A GitHub Pages site holds 1 GB, so the audio is split like `dane-music-1..3`. `audio/1`, `audio/2` and so on are separate
git repos (`mqsack/cd-talks-1`, ...), ignored by this one. `rip.py` puts each CD in the first part with room under 900 MB
and pushes that repo, then this one. `library.json` records the `part`; `url()` in `index.html` builds the address.
Three parts hold about 36 full CDs. If they fill up, `rip.py` starts `audio/4`; run `setup.bat` to put it online.
A CD that is one long track makes a file of about 71 MB. GitHub refuses files over 100 MB, so do not raise the bit rate past 160.
