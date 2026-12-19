"""Downloads the OpenNSFW2 weights and EasyOCR English models into windows/models,
so they are packed into the app and the first start works offline."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
os.makedirs(MODELS, exist_ok=True)
# Must be set before opennsfw2 / easyocr are imported.
os.environ["OPENNSFW2_HOME"] = MODELS
os.environ["EASYOCR_MODULE_PATH"] = os.path.join(MODELS, "easyocr")
os.environ.setdefault("KERAS_BACKEND", "torch")

import easyocr  # noqa: E402
import opennsfw2 as n2  # noqa: E402
from PIL import Image  # noqa: E402

n2.predict_image(Image.new("RGB", (224, 224)))
easyocr.Reader(["en"], gpu=False, verbose=False)

need = [
    os.path.join(MODELS, ".opennsfw2", "weights", "open_nsfw_weights.h5"),
    os.path.join(MODELS, "easyocr", "model", "craft_mlt_25k.pth"),
    os.path.join(MODELS, "easyocr", "model", "english_g2.pth"),
]
missing = [p for p in need if not os.path.isfile(p)]
if missing:
    sys.exit(f"Missing model files: {missing}")
for p in need:
    print(f"{os.path.getsize(p) / 1e6:7.1f} MB  {p}")
