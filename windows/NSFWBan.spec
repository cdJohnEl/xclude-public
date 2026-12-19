# PyInstaller spec for NSFW Ban.  Build from the project folder with:
#   pyinstaller windows\NSFWBan.spec --noconfirm
# Output: dist\NSFWBan\NSFWBan.exe  (a folder build; the installer packs the folder)
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
WIN = os.path.join(ROOT, "windows")

datas, binaries, hiddenimports = [], [], []
for pkg in ("opennsfw2", "easyocr", "keras", "winotify", "pystray"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("keras.src.backend.torch")
hiddenimports += ["pystray._win32", "PIL._tkinter_finder", "winreg"]

# Model files fetched by windows\fetch_models.py (optional: without them the app
# downloads the models on first start instead).
models = os.path.join(WIN, "models")
if os.path.isdir(models):
    datas.append((models, "models"))

a = Analysis(
    [os.path.join(ROOT, "nsfw_ban_app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tensorflow", "tf_keras", "jax", "streamlit", "IPython", "jupyter", "notebook",
              "pytest", "torch.utils.tensorboard"],
    module_collection_mode={"keras": "pyz+py", "opennsfw2": "pyz+py", "easyocr": "pyz+py"},
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NSFWBan",
    icon=os.path.join(WIN, "nsfw_ban.ico"),
    version=os.path.join(WIN, "version_info.txt"),
    console=False,          # tray app: no console window
    upx=False,              # UPX breaks torch DLLs and upsets antivirus tools
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="NSFWBan")
