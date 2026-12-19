# NSFW Ban

Two tools built on one moderation engine (`moderator.py`: OpenNSFW2 for images, EasyOCR for text):

| File | What it does | Runs on |
|---|---|---|
| `app.py` | Streamlit web page: upload an image or video, get Block / Review / Safe | Any OS, or Streamlit Community Cloud |
| `screen_watcher.py` | Background guard that watches every monitor and closes explicit content | Windows only |
| `nsfw_ban_app.py` | The guard as a tray app with Settings, Pause and Start with Windows; packaged as `NSFWBan-Setup.exe` | Windows only |

**Windows installer:** see [windows/BUILD_WINDOWS.md](windows/BUILD_WINDOWS.md). GitHub Actions builds it for you on every push.

OpenNSFW2 runs on Keras 3 with the PyTorch backend (EasyOCR needs PyTorch anyway), so TensorFlow is not required.
The model weights (about 25 MB for OpenNSFW2, about 100 MB for EasyOCR) download automatically on first run.

## Run the web app

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
streamlit run app.py
```

## Put the web app online (Streamlit Community Cloud, free)

1. Push this folder to a GitHub repository.
2. Go to https://share.streamlit.io, choose **Create app**, pick the repository and set the main file to `app.py`.
3. It installs `requirements.txt` and `packages.txt` by itself. The first start takes a few minutes while PyTorch installs.

## Run the screen guard (Windows)

```powershell
pip install -r requirements-windows.txt
python screen_watcher.py
```

Stop it with Ctrl+C in that terminal. What it does when it finds something:

* **Browser:** closes the active tab with Ctrl+W, but only after making sure that browser is the focused window. If Windows won't focus it, the browser is minimised instead, so Ctrl+W never lands in another app.
* **Other apps:** sends a normal close request, so the app can still ask you to save. If it doesn't close, it's minimised.
  Force-killing is off by default (`allow_force_kill=False`). When turned on, it is used only for very confident image matches (93 %+), never for text matches, and kills only that one program.
* **Text matches:** act on the window under the word on screen, not on whatever is in the middle of the screen.
* Every monitor is scanned. Editors, terminals and Task Manager are recognised by their program name (`code.exe`, `windowsterminal.exe` ...), not by window title.
* Its own pop-ups and log lines show words redacted (`p******`), so they can't set it off again.

Settings are at the bottom of `screen_watcher.py`. The tray app (`pythonw nsfw_ban_app.py`) has a Settings window instead.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

`tests/test_engine.py` uses the real models; the rest are fast logic tests. The Win32 parts of the guard can only be tested by hand on Windows.

## Keyword list

`DEFAULT_BANNED_PATTERNS` in `moderator.py`. Words like *porn* match their variants (*pornhub*, *porno*). Plain *sex* and *escort* only count in clearly explicit phrases (*sex video*, *escort service*), because on their own they appear on forms, in school material and in car names.
