@echo off
cd /d "%~dp0"
py -c "import lameenc, mutagen, imageio_ffmpeg, cryptography" 2>nul || py -m pip install -r requirements.txt || goto bad
py rip.py --store %*
pause
exit /b
:bad
echo Could not install the MP3 tools. Copy the message above to Claude.
pause
