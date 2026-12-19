# Building and testing the Xclude Windows app

The result is `Xclude-Setup-<version>.exe`, a normal Windows installer. It installs for your
user only (no admin prompt), adds a Start-menu entry, can start the app when you sign in, and
puts the Xclude X in the tray:

| Tray icon | Meaning |
|---|---|
| Dim amber X | Starting, loading the models (10 to 40 seconds) |
| Bright amber X | Watching the screen |
| Grey X | Paused |
| Coral X | Stopped by an error: choose **Open log** |

Right-click the X for **Pause / Resume**, **Settings...**, **Start with Windows**, **Open log** and **Quit**.
Double-click it to pause or resume.

### Waits, pauses and passes

* **First start:** a welcome window asks for the wait (2, 8 or 24 hours), a note to yourself and
  the next steps Xclude should suggest.
* **Wait before loosening:** pausing, quitting, removing Xclude and loosening a setting become
  available only after the wait, then stay available for one hour. Tightening a setting and
  resuming are instant. Pending requests can be cancelled at any time.
* **Planned pauses:** Settings > Waits and pauses > Add. Weekly or one-off, up to 12 hours.
  Adding one waits like any loosening change; removing one is instant.
* **Closed by mistake?** After Xclude closes a program that isn't a browser, the card (and the
  tray menu for 10 minutes) offers to let that program through for 30 minutes, twice a day.
* **After a close:** a card shows your note and one next step.
* **Your data:** Settings > Your data shows where the log and screenshots are, with one button
  to delete them.
* **Removing Xclude:** the uninstaller (also what Windows Settings > Apps runs) asks you to
  start the wait while Xclude is running, then removal is ready from the tray menu. If Xclude
  isn't running, or the uninstall is silent, it removes straight away, so nobody is ever trapped.

The installer is large (roughly 300 to 500 MB) because it carries PyTorch and both models, so
the app works offline from the first start.

## Option A: let GitHub build it (no setup on your PC)

1. Create a **private** GitHub repository and upload everything in this folder, including the
   hidden `.github` folder.
2. Open the repository's **Actions** tab. The **Build Windows app** workflow starts by itself
   on every push to `main` (or click **Run workflow**). It takes about 15 to 25 minutes.
3. When it's green, open the run and download **Xclude-Setup-...** under *Artifacts*. It's a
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
   (with Inno Setup) writes `windows\Output\Xclude-Setup-1.0.0.exe`.
   Without Inno Setup you can still run `dist\Xclude\Xclude.exe` directly.

## Testing it on your PC

1. Run the installer. Leave *Start Xclude when I sign in* ticked. Windows SmartScreen may say
   "Windows protected your PC" because the exe isn't code-signed: click **More info > Run anyway**.
2. The dim X appears near the clock (click the **^** arrow if it's hidden) and turns bright amber,
   with a "Xclude is on" notification.
3. **Text test:** open Notepad and type `free porn videos` in large letters (Ctrl + mouse wheel).
   Within a few seconds Notepad gets a close request (it will ask to save; that is expected).
4. **Browser test:** open https://en.wikipedia.org/wiki/Not_safe_for_work in a new tab and zoom
   in (Ctrl +) until the word NSFW is large. That tab should close, and the rest of the browser stays.
5. **Pause:** right-click the X > Pause. Repeat step 3: nothing happens. Resume again.
6. **Settings:** change *Seconds between scans* and click Save; the change applies without a restart.
   Settings are stored in `%APPDATA%\Xclude\settings.json`.
7. **Start with Windows:** sign out and back in; the X should come back by itself.
8. **Log:** right-click > Open log. Every block is listed (words are shown as `p***`).

To uninstall: Settings > Apps > Xclude > Uninstall (it stops the app first).

## Notes

* Editors, terminals and Task Manager are never scanned while in front, and the app never acts
  on its own windows. Add more programs under *Settings > Never scan these programs*.
* Antivirus tools sometimes flag new unsigned PyInstaller apps as suspicious. If that happens,
  submit the file to your antivirus vendor as a false positive, or sign the exe with a
  code-signing certificate.
* Running from source still works: `pip install -r requirements-windows.txt`, then
  `pythonw xclude_app.py` (tray) or `python screen_watcher.py` (console, Ctrl+C to stop).
