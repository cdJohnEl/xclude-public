# Building and testing the Shieldly Windows app

The result is `Shieldly-Setup-<version>.exe`, a normal Windows installer. It installs for your
user only (no admin prompt), adds a Start-menu entry, can start the app when you sign in, and
puts a shield icon in the tray:

| Tray icon | Meaning |
|---|---|
| Amber shield | Starting, loading the models (10 to 40 seconds) |
| Red shield | Watching the screen |
| Grey shield with pause bars | Paused |
| Black shield | Stopped by an error: choose **Open log** |

Right-click the shield for **Pause / Resume**, **Settings...**, **Start with Windows**, **Open log** and **Quit**.
Double-click it to pause or resume.

The installer is large (roughly 300 to 500 MB) because it carries PyTorch and both models, so
the app works offline from the first start.

## Option A: let GitHub build it (no setup on your PC)

1. Create a **private** GitHub repository and upload everything in this folder, including the
   hidden `.github` folder.
2. Open the repository's **Actions** tab. The **Build Windows app** workflow starts by itself
   on every push to `main` (or click **Run workflow**). It takes about 15 to 25 minutes.
3. When it's green, open the run and download **Shieldly-Setup-...** under *Artifacts*. It's a
   zip with the installer inside.
4. To publish a version: create a tag such as `v1.0.0`. The installer is then attached to a
   GitHub Release as well.

The workflow runs the tests, downloads the models, builds the exe, starts the packaged exe once
with `--self-test` (it must load both models and find a test phrase), then builds the installer.

## Option B: build on your own Windows PC

1. Install **Python 3.12** from python.org (tick *Add python.exe to PATH*).
2. Optional, for the installer: install **Inno Setup 6** from https://jrsoftware.org/isdl.php.
3. In this folder, open PowerShell and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File windows\build.ps1
   ```

   It makes a build environment in `.venv-build`, downloads the models, builds, self-tests and
   (with Inno Setup) writes `windows\Output\Shieldly-Setup-1.0.0.exe`.
   Without Inno Setup you can still run `dist\Shieldly\Shieldly.exe` directly.

## Testing it on your PC

1. Run the installer. Leave *Start Shieldly when I sign in* ticked. Windows SmartScreen may say
   "Windows protected your PC" because the exe isn't code-signed: click **More info > Run anyway**.
2. The amber shield appears near the clock (click the **^** arrow if it's hidden) and turns red,
   with a "Shieldly is on" notification.
3. **Text test:** open Notepad and type `free porn videos` in large letters (Ctrl + mouse wheel).
   Within a few seconds Notepad gets a close request (it will ask to save; that is expected).
4. **Browser test:** open https://en.wikipedia.org/wiki/Not_safe_for_work in a new tab and zoom
   in (Ctrl +) until the word NSFW is large. That tab should close, and the rest of the browser stays.
5. **Pause:** right-click the shield > Pause. Repeat step 3: nothing happens. Resume again.
6. **Settings:** change *Seconds between scans* and click Save; the change applies without a restart.
   Settings are stored in `%APPDATA%\Shieldly\settings.json`.
7. **Start with Windows:** sign out and back in; the shield should come back by itself.
8. **Log:** right-click > Open log. Every block is listed (words are shown as `p***`).

To uninstall: Settings > Apps > Shieldly > Uninstall (it stops the app first).

## Notes

* Editors, terminals and Task Manager are never scanned while in front, and the app never acts
  on its own windows. Add more programs under *Settings > Never scan these programs*.
* Antivirus tools sometimes flag new unsigned PyInstaller apps as suspicious. If that happens,
  submit the file to your antivirus vendor as a false positive, or sign the exe with a
  code-signing certificate.
* Running from source still works: `pip install -r requirements-windows.txt`, then
  `pythonw shieldly_app.py` (tray) or `python screen_watcher.py` (console, Ctrl+C to stop).
