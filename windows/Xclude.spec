# PyInstaller spec for Xclude.  Build from the project folder with:
#   pyinstaller windows\Xclude.spec --noconfirm
# Output: dist\Xclude\Xclude.exe  (a folder build; the installer packs the folder)
import os

# Keras must pick the PyTorch backend while PyInstaller inspects it too; otherwise
# it looks for TensorFlow and skips its own submodules and opennsfw2's.
os.environ["KERAS_BACKEND"] = "torch"

from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
WIN = os.path.join(ROOT, "windows")

datas, binaries, hiddenimports = [], [], []
for pkg in ("opennsfw2", "easyocr", "keras", "gdown", "winotify", "pystray"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("keras.src.backend.torch")
# torchvision's compiled ops (_C_stable.pyd, image_stable.pyd and their DLLs) are
# loaded by file path, not imported, so PyInstaller's hook misses the new names.
import glob
import importlib.util
_tv_dir = os.path.dirname(importlib.util.find_spec("torchvision").origin)
for _f in glob.glob(os.path.join(_tv_dir, "*.pyd")) + glob.glob(os.path.join(_tv_dir, "*.dll")):
    binaries.append((_f, "torchvision"))

# Packages that read their own version via importlib.metadata at import time.
for dist in ("gdown", "keras", "opennsfw2", "easyocr", "torch", "torchvision", "numpy",
             "tqdm", "requests", "filelock", "packaging", "scikit-image", "pillow",
             "opencv-python", "opencv-python-headless", "h5py", "optree", "ml_dtypes",
             "rich", "namex", "absl-py", "beautifulsoup4", "imageio", "networkx",
             "scipy", "matplotlib", "lazy_loader", "tifffile"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass
hiddenimports += ["brand_icons", "ocr_worker", "settings_window", "app_settings", "controller", "commitment", "dialogs", "ui_theme", "pystray._win32", "PIL._tkinter_finder", "winreg"]

# Model files fetched by windows\fetch_models.py (optional: without them the app
# downloads the models on first start instead).
models = os.path.join(WIN, "models")
if os.path.isdir(models):
    datas.append((models, "models"))

a = Analysis(
    [os.path.join(ROOT, "xclude_app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tensorflow", "tf_keras", "jax", "streamlit", "IPython", "jupyter", "notebook",
              "pytest", "torch.utils.tensorboard"],
    module_collection_mode={"torchvision": "pyz+py", "keras": "pyz+py", "opennsfw2": "pyz+py", "easyocr": "pyz+py"},
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Xclude",
    icon=os.path.join(WIN, "brand", "out", "xclude.ico"),
    version=os.path.join(WIN, "version_info.txt"),
    console=False,          # tray app: no console window
    upx=False,              # UPX breaks torch DLLs and upsets antivirus tools
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Xclude")
