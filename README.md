# CD talks

Rips CDs of talks to MP3 and publishes them to a phone player: **https://mqsack.github.io/cd-talks/**

The talks are freeware. Everything here, the MP3s included, is public.

## Using it

1. Once: double-click `setup.bat`. It creates the GitHub repos (one for the player, three for the audio) and turns on the web pages.
2. Double-click `Rip CDs.bat` and put in a CD. While it rips, type the name as `KSA May 2005 / Dr. Shakar 1`
   (series, slash, title). The series is remembered, and Enter alone takes the suggested next number.
   The sound is cleaned in the background and then uploaded, while you rip the next CD. The first time, it asks to download
   the cleaning program. When you press Ctrl+C it finishes what is left; press it again to stop and carry on another day.
3. When the tray opens, put in the next one. Each CD goes online by itself. Ctrl+C when finished.
   With two drives plugged in, each gets its own window and they rip at the same time.

`py rip.py name` gives titles to CDs you skipped. A CD you already have is recognised and ejected.

**Jump drive backup:** plug it in and double-click `Copy to jump drive.bat`. After that, each new CD is copied to it
as well whenever it is plugged in. Nothing on the drive is ever deleted.

On her phone: open the link, then Add to Home Screen. "Save to phone" on a talk makes it play without signal.

Your untouched rips are in `originals/`. Keep that folder: it is the only copy without cleaning. `Clean talks.bat` cleans any
talks that were not cleaned yet, without ripping.

**Published CDs** (Kripalu): use `Rip store CDs.bat`. They go online locked, and she needs the passcode in `passcode.txt`, once.
Send it to her privately, and keep a copy of it.
