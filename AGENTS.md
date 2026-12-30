# CD talks: notes for coding agents

Windows ripper (`rip.py`) plus a static player (`index.html`, `sw.js`) on GitHub Pages, from `main`, root folder.
Pushing to `main` publishes. The ripping PC pushes by itself after each CD, so pull before you change anything.

- `audio/<part>/<Title>/album.json` is the source of truth for a CD. `library.json` is built from those by `rip.py`; never edit it by hand.
- `id` is the MusicBrainz disc ID. It spots repeat discs and keys saved positions on the phone. Do not change it.
- Two or more drives: one window (process) per drive, sharing the same folder and git repo.
- Drives on hand: LG GSA-E40L (own 12 V supply) and MSI UO882 (USB powered). Neither has been tested with this code yet.
- Rips go to `ripping-<drive>/` (ignored by git) and move to `audio/` only when complete, so half a CD is never published.
- The ripper reads the drive with Windows IOCTLs through ctypes. No admin rights and no external ripper.
- Nothing may block the loop: a missing title, no internet or a failed push must not stop the next CD.
- 128 kbps stereo, constant bit rate (Matt asked for better than 48). Constant matters: seeking is wrong in Safari without it.
- Player: one `<audio>` element, and the next part is prepared early, so it goes on with the phone locked. Buttons are large because it is used in a car.
- Only publish material the owner has the right to share. The repo is public.

Tests: `py tests/test_rip.py`. It uses a fake drive, so it needs no CD.

## Where the audio lives
A GitHub Pages site holds 1 GB, so the audio is split like `dane-music-1..3`. `audio/1`, `audio/2` and so on are separate
git repos (`mqsack/cd-talks-1`, ...), ignored by this one. `rip.py` puts each CD in the first part with room under 900 MB
and pushes that repo, then this one. `library.json` records the `part`; `url()` in `index.html` builds the address.
Three parts hold about 36 full CDs. If they fill up, `rip.py` starts `audio/4`; run `setup.bat` to put it online.
A CD that is one long track makes a file of about 71 MB. GitHub refuses files over 100 MB, so do not raise the bit rate past 160.
