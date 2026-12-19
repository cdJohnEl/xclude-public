import os
import re

# EasyOCR already needs PyTorch, so run OpenNSFW2 (Keras 3) on PyTorch too and
# skip installing TensorFlow. Set KERAS_BACKEND=tensorflow yourself to override.
if not os.environ.get("KERAS_BACKEND"):
    os.environ["KERAS_BACKEND"] = "torch"
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import cv2
import numpy as np
import opennsfw2 as n2
from PIL import Image

# Words that are almost never innocent. Each pattern matches the whole word
# that contains it (e.g. "pornhub", "nudes"), so variants are caught too.
DEFAULT_BANNED_PATTERNS: List[str] = [
    # Whole words only: a list, not "any word containing porn".
    r"\b(?:free|teen|hd|hard|soft)?porn(?:o|os|s|hub|ography|ographic|star|stars)?\b",
    r"\bxxx+\b",
    r"\bnudes?\b",
    r"\bnudity\b",
    r"\bnsfw\b",
    r"\bonlyfans\b",
    r"\bhentai\b",
    r"\bxvideos\b",
    r"\bxnxx\b",
    r"\bxhamster\b",
    r"\bchaturbate\b",
    r"\bstripchat\b",
    # "sex" and "escort" on their own appear in forms, schoolbooks and car
    # names, so they only count in phrases that are clearly explicit.
    r"\bsex\s*(?:tape|video|videos|cam|cams|chat|movie|movies|clip|clips)\b",
    r"\bsexcam\w*\b",
    r"\b(?:free|live|hot|teen)\s+sex\b",
    r"\bescort\s*(?:service|services|agency|girls?)\b",
    r"\bescorts\b",
]

_NSFW_MODEL = None  # one OpenNSFW2 model per process, built on first use

VERDICT_BLOCK = ("BLOCKED (18+ Detected)", "Reject")
VERDICT_REVIEW = ("FLAGGED FOR REVIEW", "Manual Review")
VERDICT_PASS = ("SAFE (Approved)", "Pass")


# Everyday words that merely contain "porn" ("food porn" is a cooking photo, not porn).
BENIGN_PORN_PREFIXES = (
    "food", "earth", "ruin", "cabin", "space", "map", "city", "sky", "car", "tech", "gear",
    "book", "design", "architecture", "sound", "doom", "history", "village", "nature",
    "plant", "garden", "sun", "cloud", "water", "machine", "military", "weather", "art",
    "cat", "dog", "coffee", "travel", "interior",
)
_BENIGN_PORN = re.compile(r"^(?:%s)\s*porn(?:s)?$" % "|".join(BENIGN_PORN_PREFIXES))
_BENIGN_PHRASE = re.compile(r"\b(?:%s)\s+porn\b" % "|".join(BENIGN_PORN_PREFIXES))


def find_banned_terms(text: str, patterns: Iterable[str] = DEFAULT_BANNED_PATTERNS) -> List[str]:
    """Returns the distinct banned terms found in text (case-insensitive), sorted."""
    lowered = " ".join(text.lower().split())  # collapse OCR line breaks / double spaces
    lowered = _BENIGN_PHRASE.sub(" ", lowered)  # "food porn" etc.
    found = set()
    for pattern in patterns:
        for match in re.finditer(pattern, lowered):
            term = match.group(0)
            if not _BENIGN_PORN.match(term):
                found.add(term)
    return sorted(found)


MIN_OCR_CONFIDENCE = 0.4  # EasyOCR guesses below this are too often misreads


def group_text_lines(results) -> List[Tuple[str, Tuple[float, float]]]:
    """Joins OCR boxes that sit next to each other on the same line, so a phrase
    split into two boxes ("sex" | "video") is still read as one.

    Boxes from different places on screen are never joined: on a busy page like
    YouTube, a "LIVE" badge next to an unrelated title would otherwise read as a phrase.
    `results` is EasyOCR's [(box, text, confidence)]. Returns [(text, (x, y) centre)].
    """
    items = []
    for box, text, conf in results:
        if conf < MIN_OCR_CONFIDENCE or not str(text).strip():
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        items.append({"text": str(text), "x1": min(xs), "x2": max(xs),
                      "y1": min(ys), "y2": max(ys)})
    items.sort(key=lambda b: (b["y1"], b["x1"]))
    lines: List[List[dict]] = []
    for b in items:
        h = b["y2"] - b["y1"]
        cy = (b["y1"] + b["y2"]) / 2
        for line in lines:
            last = line[-1]
            lh = last["y2"] - last["y1"]
            lcy = (last["y1"] + last["y2"]) / 2
            same_row = abs(cy - lcy) < 0.5 * max(h, lh)
            similar_size = 0.6 < (h / lh if lh else 0) < 1.7
            gap = b["x1"] - last["x2"]
            if same_row and similar_size and -0.3 * h < gap < 1.5 * max(h, lh):
                line.append(b)
                break
        else:
            lines.append([b])
    out = []
    for line in lines:
        x1 = min(b["x1"] for b in line); x2 = max(b["x2"] for b in line)
        y1 = min(b["y1"] for b in line); y2 = max(b["y2"] for b in line)
        out.append((" ".join(b["text"] for b in line), ((x1 + x2) / 2, (y1 + y2) / 2)))
    return out


def classify(
    visual_score: float, has_banned_text: bool, visual_threshold: float, review_threshold: float
) -> Tuple[str, str]:
    """Maps a score and keyword result to (status, action)."""
    if visual_score >= visual_threshold or has_banned_text:
        return VERDICT_BLOCK
    if visual_score >= review_threshold:
        return VERDICT_REVIEW
    return VERDICT_PASS


class ContentModerationEngine:
    def __init__(
        self,
        visual_threshold: float = 0.75,
        review_threshold: float = 0.45,
        ocr_max_width: int = 1280,
        banned_patterns: Optional[List[str]] = None,
        use_gpu: bool = False,
    ):
        self.visual_threshold = visual_threshold
        self.review_threshold = review_threshold
        self.ocr_max_width = ocr_max_width
        self.banned_patterns = list(banned_patterns or DEFAULT_BANNED_PATTERNS)
        self.use_gpu = use_gpu
        self._ocr_reader = None  # created on first use (EasyOCR is slow to load)

    @property
    def ocr_reader(self):
        if self._ocr_reader is None:
            import easyocr  # imported lazily so the visual check works without it loaded

            self._ocr_reader = easyocr.Reader(["en"], gpu=self.use_gpu, verbose=False)
        return self._ocr_reader

    # ---------- single checks ----------

    @property
    def nsfw_model(self):
        global _NSFW_MODEL
        if _NSFW_MODEL is None:
            _NSFW_MODEL = n2.make_open_nsfw_model()
        return _NSFW_MODEL

    def score_images(self, pil_images: List[Image.Image]) -> List[float]:
        """NSFW probability (0.0 to 1.0) for several images in one batch.

        Calls the model with predict_on_batch, which returns plain numbers on every
        Keras backend. (opennsfw2's own predict_images breaks on the PyTorch backend:
        "Can't call numpy() on Tensor that requires grad".)
        """
        if not pil_images:
            return []
        batch = np.array([
            n2.preprocess_image(img.convert("RGB"), n2.Preprocessing.YAHOO) for img in pil_images
        ])
        out = np.asarray(self.nsfw_model.predict_on_batch(batch))
        return [float(p) for p in out[:, 1]]

    def analyze_visual_nsfw(self, pil_image: Image.Image) -> float:
        """Calculates visual NSFW probability between 0.0 and 1.0."""
        return self.score_images([pil_image])[0]

    def _resize_for_ocr(self, pil_image: Image.Image, max_width: Optional[int]) -> np.ndarray:
        """Downscales very wide frames before OCR. 1280 px keeps normal UI text readable."""
        pil_image = pil_image.convert("RGB")
        w, h = pil_image.size
        if max_width and w > max_width:
            new_h = int(h * (max_width / w))
            pil_image = pil_image.resize((max_width, new_h), Image.Resampling.LANCZOS)
        return np.array(pil_image)

    def analyze_text_ocr(
        self, pil_image: Image.Image, max_width: Optional[int] = None
    ) -> Tuple[List[str], List[str]]:
        """Extracts text via OCR and returns (all text lines, flagged banned terms)."""
        image_np = self._resize_for_ocr(pil_image, max_width or self.ocr_max_width)
        results = self.ocr_reader.readtext(image_np, detail=0)
        extracted_texts = [str(text) for text in results]
        return extracted_texts, find_banned_terms(" ".join(extracted_texts), self.banned_patterns)

    def locate_banned_text(
        self, pil_image: Image.Image, max_width: Optional[int] = None
    ) -> List[Tuple[str, Optional[Tuple[int, int]]]]:
        """Like analyze_text_ocr, but also says where each banned term is.

        Returns [(term, (x, y) centre in the original image's pixels or None)].
        None means the term only appeared when lines were joined together.
        """
        pil_image = pil_image.convert("RGB")
        image_np = self._resize_for_ocr(pil_image, max_width or self.ocr_max_width)
        scale = pil_image.width / image_np.shape[1]
        results = self.ocr_reader.readtext(image_np, detail=1)

        hits: List[Tuple[str, Optional[Tuple[int, int]]]] = []
        seen = set()
        for text, (cx, cy) in group_text_lines(results):
            for term in find_banned_terms(text, self.banned_patterns):
                if term not in seen:
                    hits.append((term, (int(cx * scale), int(cy * scale))))
                    seen.add(term)
        return hits

    # ---------- images ----------

    def evaluate(
        self,
        pil_image: Image.Image,
        visual_threshold: Optional[float] = None,
        review_threshold: Optional[float] = None,
    ) -> Dict:
        """Evaluates a single image for both visual and textual safety.

        Thresholds can be passed per call so callers (e.g. several Streamlit
        sessions sharing one cached engine) don't overwrite each other.
        """
        vt = self.visual_threshold if visual_threshold is None else visual_threshold
        rt = self.review_threshold if review_threshold is None else review_threshold

        visual_score = self.analyze_visual_nsfw(pil_image)
        all_text, flagged_terms = self.analyze_text_ocr(pil_image)
        status, action = classify(visual_score, bool(flagged_terms), vt, rt)

        return {
            "status": status,
            "action": action,
            "visual_score": visual_score,
            "detected_text": all_text,
            "flagged_keywords": flagged_terms,
        }

    # ---------- video ----------

    def evaluate_video(
        self,
        video_path: str,
        sample_fps: float = 1,
        ocr_every_n_samples: int = 2,
        early_exit: bool = True,
        progress_callback: Optional[Callable[[float, str], None]] = None,
        visual_threshold: Optional[float] = None,
        review_threshold: Optional[float] = None,
    ) -> Dict:
        """Samples video frames and (optionally) stops at the first explicit one."""
        vt = self.visual_threshold if visual_threshold is None else visual_threshold
        rt = self.review_threshold if review_threshold is None else review_threshold
        ocr_every_n_samples = max(1, int(ocr_every_n_samples))

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Could not open video: {video_path}")

        video_fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0  # keep 29.97 etc. exact
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        # Never 0, even when sample_fps is higher than the video's own frame rate.
        frame_interval = max(1, round(video_fps / max(sample_fps, 0.01)))

        frame_count = 0
        sample_idx = 0
        max_visual_score = 0.0
        all_detected_text: List[str] = []
        all_flagged_keywords = set()
        flagged_events = []
        stopped_early = False

        try:
            while True:
                # grab() skips decoding-to-array for frames we don't sample.
                if not cap.grab():
                    break

                if frame_count % frame_interval == 0:
                    ok, frame = cap.retrieve()
                    if not ok:
                        break
                    timestamp_sec = round(frame_count / video_fps, 1)
                    if progress_callback:
                        pct = min(0.99, frame_count / total_frames)
                        progress_callback(pct, f"Scanning frame at {timestamp_sec}s...")

                    pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

                    # 1. Visual check
                    v_score = self.analyze_visual_nsfw(pil_img)
                    max_visual_score = max(max_visual_score, v_score)

                    # 2. OCR (skipped when the frame is already blocked visually)
                    frame_keywords: List[str] = []
                    if v_score < vt and sample_idx % ocr_every_n_samples == 0:
                        texts, frame_keywords = self.analyze_text_ocr(pil_img)
                        for t in texts:
                            if t not in all_detected_text:
                                all_detected_text.append(t)
                        all_flagged_keywords.update(frame_keywords)

                    # 3. Record and optionally stop
                    status, _ = classify(v_score, bool(frame_keywords), vt, rt)
                    if status != VERDICT_PASS[0]:
                        flagged_events.append({
                            "timestamp_sec": timestamp_sec,
                            "status": status,
                            "visual_score": v_score,
                            "flagged_keywords": frame_keywords,
                        })
                        if status == VERDICT_BLOCK[0] and early_exit:
                            stopped_early = True
                            break

                    sample_idx += 1

                frame_count += 1
        finally:
            cap.release()

        if progress_callback:
            progress_callback(
                1.0, "Stopped early: violation detected." if stopped_early else "Scan complete."
            )

        overall_status, overall_action = classify(
            max_visual_score, bool(all_flagged_keywords), vt, rt
        )
        return {
            "status": overall_status,
            "action": overall_action,
            "visual_score": max_visual_score,
            "detected_text": all_detected_text,
            "flagged_keywords": sorted(all_flagged_keywords),
            "flagged_events": flagged_events,
            "stopped_early": stopped_early,
            "frames_sampled": sample_idx,
        }
