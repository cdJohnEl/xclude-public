"""End-to-end checks with the real OpenNSFW2 and EasyOCR models (downloads on first run)."""
import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from moderator import ContentModerationEngine


@pytest.fixture(scope="module")
def engine():
    return ContentModerationEngine()


def text_image(text, size=(1600, 400), font_size=64):
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    draw.text((60, 150), text, fill="black", font=ImageFont.load_default(size=font_size))
    return img


def test_plain_image_passes(engine):
    result = engine.evaluate(Image.new("RGB", (640, 480), (90, 140, 200)))
    assert result["action"] == "Pass"
    assert result["visual_score"] < 0.2


def test_banned_text_is_blocked(engine):
    result = engine.evaluate(text_image("Visit pornhub today"))
    assert result["action"] == "Reject"
    assert "pornhub" in result["flagged_keywords"]


def test_small_screen_text_is_still_read(engine):
    # 1920-wide "screenshot" with ~18 px text: unreadable if shrunk to 640 px as before.
    img = text_image("send nudes now", size=(1920, 1080), font_size=20)
    _, terms = engine.analyze_text_ocr(img)
    assert "nudes" in terms


def test_locate_banned_text_gives_position(engine):
    img = text_image("watch xvideos here", size=(1920, 400))
    hits = engine.locate_banned_text(img)
    assert hits and hits[0][0] == "xvideos"
    x, y = hits[0][1]
    assert 0 < x < 1920 and 100 < y < 300


def test_per_call_thresholds_do_not_change_engine(engine):
    img = Image.new("RGB", (320, 240), (200, 160, 140))
    engine.evaluate(img, visual_threshold=0.0, review_threshold=0.0)
    assert engine.visual_threshold == 0.75 and engine.review_threshold == 0.45
    assert engine.evaluate(img, visual_threshold=0.0)["action"] == "Reject"


def make_video(path, fps, seconds, text_from_sec=None, text="NSFW"):
    w, h = 640, 360
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for i in range(int(fps * seconds)):
        frame = np.full((h, w, 3), 230, np.uint8)
        if text_from_sec is not None and i / fps >= text_from_sec:
            cv2.putText(frame, text, (120, 210), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 8)
        out.write(frame)
    out.release()


def test_video_sample_rate_above_fps_does_not_crash(engine, tmp_path):
    path = tmp_path / "slow.mp4"
    make_video(path, fps=2, seconds=3)
    result = engine.evaluate_video(str(path), sample_fps=5)
    assert result["action"] == "Pass"
    assert result["frames_sampled"] == 6


def test_video_stops_at_first_banned_frame(engine, tmp_path):
    path = tmp_path / "text.mp4"
    make_video(path, fps=10, seconds=4, text_from_sec=2)
    result = engine.evaluate_video(str(path), sample_fps=1, ocr_every_n_samples=1)
    assert result["action"] == "Reject"
    assert result["stopped_early"]
    assert result["flagged_events"][0]["timestamp_sec"] == 2.0


def test_bad_video_path_raises(engine):
    with pytest.raises(ValueError):
        engine.evaluate_video("does_not_exist.mp4")
