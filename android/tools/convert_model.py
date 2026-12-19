"""Converts the OpenNSFW2 Keras model to TensorFlow Lite for the Android app.

    pip install tensorflow-cpu opennsfw2 pillow
    python android/tools/convert_model.py

Writes android/app/src/main/assets/open_nsfw.tflite (float16 weights, about 12 MB).
Input: 1 x 224 x 224 x 3, BGR, minus the means 104 / 117 / 123 (OpenNSFW2's YAHOO
preprocessing, without its JPEG round trip). Output: [safe, nsfw] probabilities.
It then checks the TFLite model against the Keras model on a few test images.
"""
import os
import sys

os.environ["KERAS_BACKEND"] = "tensorflow"
import numpy as np  # noqa: E402
import opennsfw2 as n2  # noqa: E402
import tensorflow as tf  # noqa: E402
from PIL import Image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "app", "src", "main", "assets", "open_nsfw.tflite")

model = n2.make_open_nsfw_model()

import tempfile  # noqa: E402

saved = os.path.join(tempfile.mkdtemp(), "saved_model")
model.export(saved, format="tf_saved_model",
             input_signature=[tf.TensorSpec([1, 224, 224, 3], tf.float32, name="image")])
conv = tf.lite.TFLiteConverter.from_saved_model(saved)
conv.optimizations = [tf.lite.Optimize.DEFAULT]
conv.target_spec.supported_types = [tf.float16]
data = conv.convert()
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "wb") as f:
    f.write(data)
print(f"wrote {OUT} ({len(data) / 1e6:.1f} MB)")

# Check: same scores as Keras (within a small tolerance).
interp = tf.lite.Interpreter(model_path=OUT)
interp.allocate_tensors()
inp, out = interp.get_input_details()[0], interp.get_output_details()[0]
rng = np.random.default_rng(0)
worst = 0.0
for i in range(6):
    arr = (rng.random((256, 256, 3)) * 255).astype("uint8")
    if i % 2:
        arr[:] = (200, 150, 120)  # flat skin-like tone
    img = Image.fromarray(arr)
    x = n2.preprocess_image(img, n2.Preprocessing.YAHOO)[None].astype("float32")
    k = float(model.predict(x, verbose=0)[0][1])
    interp.set_tensor(inp["index"], x)
    interp.invoke()
    t = float(interp.get_tensor(out["index"])[0][1])
    worst = max(worst, abs(k - t)) if t == t else 1.0  # NaN counts as a failure
    print(f"keras {k:.4f}  tflite {t:.4f}")
print(f"largest difference {worst:.4f}")
sys.exit(0 if worst < 0.02 else 1)
