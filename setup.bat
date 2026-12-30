@echo off
rem Run once: puts this folder on GitHub as a public repo and turns on the web page.
cd /d "%~dp0"
set REPO=mqsack/cd-talks
where git >nul 2>nul || (echo Git is not installed. & goto end)
if not exist .git git init -b main
git add -A
git diff --cached --quiet || git commit -m "CD ripper and talks player"
git remote get-url origin >nul 2>nul && goto push
where gh >nul 2>nul || goto manual
gh auth status >nul 2>nul || gh auth login
gh repo create %REPO% --public --source . --remote origin || goto end
:push
git push -u origin HEAD:main || goto end
where gh >nul 2>nul || goto pages
gh api -X POST repos/%REPO%/pages -f "source[branch]=main" -f "source[path]=/" >nul 2>nul
gh api repos/%REPO%/pages >nul 2>nul || goto pages
goto done
:manual
echo Create the repo in the page that opens: keep the name, choose Public, add nothing else.
start "" "https://github.com/new?name=cd-talks&visibility=public"
pause
git remote add origin https://github.com/%REPO%.git
goto push
:pages
echo In the page that opens, under Branch choose main, then Save.
start "" "https://github.com/%REPO%/settings/pages"
:done
echo.
echo Her player: https://mqsack.github.io/cd-talks/   (allow a few minutes the first time)
:end
pause
