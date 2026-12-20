# Xclude

Free, private help to quit porn, for Windows PCs and Android phones.

Xclude watches your screen. When porn shows up, as a picture, a video frame or explicit text, it closes it in under three seconds. Everything runs on the device: no account, no internet, nothing sent anywhere.

**Website and downloads:** https://cdjohnel.github.io/xclude/

## When it was built

Xclude was built by Chimdike John on 19 December 2026, with the last Android change merged just after midnight on 20 December (Lagos time). The commit history in this repository is the real history of the project, so each step can be checked with its date:

- **19 Dec, morning:** Windows tray app, installer and build pipeline.
- **19 Dec, afternoon:** waits before pausing or loosening, planned pauses, the after-close card and data wipe.
- **19 Dec, evening:** the Android app, plus fewer wrong closes on Windows.
- **20 Dec, 00:26:** Android keeps the guard in the foreground and logs why it stopped.

## How it works

1. **It watches.** Several times a second it captures every monitor (Windows) or the current screen (Android).
2. **It recognises.** An image model (OpenNSFW2) scores what's on screen, and on Windows a text reader (EasyOCR) checks the words. Plain words like "sex" on a school form don't count; only clearly explicit phrases do, and text has to be seen on two checks in a row.
3. **It closes.** In a browser it closes just that tab, after making sure the browser is the focused window. Other apps get a normal close request, so you can still save your work.

What makes it more than a blocker:

- **A wait before loosening.** You choose a wait at setup (2, 8 or 24 hours). Pausing, quitting or loosening a setting only becomes available after that wait, so a 1 a.m. urge can't switch it off. Tightening is always instant.
- **Kind after a slip.** After a close it shows a note you wrote to yourself and one next step. No streaks, no judging.
- **Private by design.** The Android app has no internet permission at all (CI fails the build if it ever asks for it). Logs show matched words redacted, like `p******`, and no screenshots are kept unless you turn that on.
- **Never a trap.** Uninstalling always works.

## What's in this repository

| Path | What it is |
|---|---|
| `moderator.py`, `screen_watcher.py`, `controller.py`, `commitment.py`, `xclude_app.py` | The Windows engine and tray app (Python) |
| `windows/` | PyInstaller and Inno Setup build for `Xclude-Setup-<version>.exe` ([build guide](windows/BUILD_WINDOWS.md)) |
| `android/` | The Android app (Kotlin, Jetpack Compose, an accessibility service and TensorFlow Lite) |
| `tests/` | Python tests; `android/app/src/test` and `src/androidTest` hold the Android tests |
| `.github/workflows/` | CI: builds both apps, runs the tests, and runs the Android app on an emulator |
| `app.py` | An early Streamlit page for testing the engine on an uploaded image or video |

## Build and run

### Windows (Python 3.12, Windows 10 or 11)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-windows.txt
pythonw xclude_app.py        # tray app; or: python screen_watcher.py for the bare guard
```

The models (about 125 MB) download on first run. To build the installer, see [windows/BUILD_WINDOWS.md](windows/BUILD_WINDOWS.md), or push to GitHub and let the **Build Windows app** workflow make it.

### Android (Android 8+, image checks need Android 11+)

```bash
cd android
gradle assembleDebug          # JDK 17, Gradle 8.11; output in app/build/outputs/apk/debug/
gradle testDebugUnitTest      # unit tests
```

Install the APK, open Xclude, make your choices, then tap **Turn on Xclude** and switch it on under Accessibility. The image model ships inside the app (`android/app/src/main/assets/open_nsfw.tflite`, converted by `android/tools/convert_model.py`).

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

## Credits

- Image model: [OpenNSFW2](https://github.com/bhky/opennsfw2), a Keras port of Yahoo's Open NSFW model.
- Text reading on Windows: [EasyOCR](https://github.com/JaidedAI/EasyOCR).
- Fonts: Fraunces and Manrope, under the SIL Open Font License (see `windows/brand/`).

## Contact

Chimdike John, easykelchimdikejohn@gmail.com
