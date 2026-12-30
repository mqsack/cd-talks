# CD talks: notes for coding agents

Windows ripper (`rip.py`) plus a static player (`index.html`, `sw.js`) on GitHub Pages, from `main`, root folder.
Pushing to `main` publishes. The ripping PC pushes by itself after each CD, so pull before you change anything.

- `audio/<Title>/album.json` is the source of truth for a CD. `library.json` is built from those by `rip.py`; never edit it by hand.
- `id` is the MusicBrainz disc ID. It spots repeat discs and keys saved positions on the phone. Do not change it.
- Two or more drives: one window (process) per drive, sharing the same folder and git repo.
- Drives on hand: LG GSA-E40L (own 12 V supply) and MSI UO882 (USB powered). Neither has been tested with this code yet.
- Rips go to `ripping-<drive>/` (ignored by git) and move to `audio/` only when complete, so half a CD is never published.
- The ripper reads the drive with Windows IOCTLs through ctypes. No admin rights and no external ripper.
- Nothing may block the loop: a missing title, no internet or a failed push must not stop the next CD.
- 48 kbps mono, constant bit rate. Constant matters: seeking is wrong in Safari without it.
- Player: one `<audio>` element, and the next part is prepared early, so it goes on with the phone locked. Buttons are large because it is used in a car.
- Only publish material the owner has the right to share. The repo is public.

Tests: `py tests/test_rip.py`. It uses a fake drive, so it needs no CD.

## When the library passes 900 MB
GitHub Pages holds 1 GB. The cutoff is about 33 full 74-minute CDs. `rip.py` then stops publishing. Do what `feel-better-sounds` does with
`dane-music-1..3`: put new audio in a second Pages repo and give each album in `library.json` a base address for `url()`.
