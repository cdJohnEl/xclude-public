import os
import tempfile

import streamlit as st
from PIL import Image

from moderator import ContentModerationEngine

# Refuse absurdly large images (decompression bombs) instead of eating all RAM.
Image.MAX_IMAGE_PIXELS = 60_000_000

st.set_page_config(page_title="AI 18+ Content Moderation Shield", layout="wide")

st.title("🛡️ Multimodal Content Moderation System")
st.write(
    "Detects explicit imagery and illicit text overlays in **images and videos** "
    "using **OpenNSFW2** and **EasyOCR**."
)


@st.cache_resource
def get_engine():
    # One engine (and one copy of each model) shared by every session.
    # Thresholds are passed per call below, so sessions never change each other's.
    return ContentModerationEngine()


engine = get_engine()

st.sidebar.header("Moderation Settings")
visual_thresh = st.sidebar.slider("Explicit Visual Threshold", 0.0, 1.0, 0.75, 0.05)
review_thresh = st.sidebar.slider("Manual Review Threshold", 0.0, 1.0, 0.45, 0.05)
sample_fps = st.sidebar.slider("Video Sample Rate (frames/sec)", 1, 5, 1, 1)
early_exit = st.sidebar.checkbox("Stop immediately on first 18+ frame", value=True)

if review_thresh > visual_thresh:
    st.sidebar.warning("Review threshold is above the block threshold, so nothing will go to review.")

uploaded_file = st.file_uploader(
    "Upload Image or Video...",
    type=["jpg", "jpeg", "png", "webp", "mp4", "mov", "avi", "mkv", "webm"],
)

if uploaded_file is not None:
    file_ext = os.path.splitext(uploaded_file.name)[1].lower()
    is_video = file_ext in [".mp4", ".mov", ".avi", ".mkv", ".webm"]
    data = uploaded_file.getvalue()  # read once; independent of the stream position

    col1, col2 = st.columns([1, 1])
    result = None

    if not is_video:
        try:
            image = Image.open(uploaded_file).convert("RGB")
        except (Image.DecompressionBombError, OSError) as exc:
            st.error(f"Could not open this image: {exc}")
            st.stop()
        with col1:
            st.image(image, caption="Input Frame", width="stretch")
        with col2:
            with st.spinner("Analyzing image features and running OCR..."):
                result = engine.evaluate(
                    image, visual_threshold=visual_thresh, review_threshold=review_thresh
                )
    else:
        with col1:
            st.video(data)
        with col2:
            progress_bar = st.progress(0, text="Initializing video analysis...")
            with tempfile.NamedTemporaryFile(delete=False, suffix=file_ext) as tmp:
                tmp.write(data)
                tmp_path = tmp.name
            try:
                result = engine.evaluate_video(
                    tmp_path,
                    sample_fps=sample_fps,
                    ocr_every_n_samples=2,
                    early_exit=early_exit,
                    progress_callback=lambda p, msg: progress_bar.progress(p, text=msg),
                    visual_threshold=visual_thresh,
                    review_threshold=review_thresh,
                )
            except ValueError as exc:
                st.error(str(exc))
                st.stop()
            finally:
                progress_bar.empty()
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

    with col2:
        st.subheader("Diagnostic Results")

        if result["action"] == "Reject":
            st.error(f"### Status: {result['status']}")
        elif result["action"] == "Manual Review":
            st.warning(f"### Status: {result['status']}")
        else:
            st.success(f"### Status: {result['status']}")

        if is_video and result.get("stopped_early"):
            st.caption("⚡ Fail-fast triggered: scan halted on the first explicit frame.")

        metric_label = "Peak Visual NSFW Score" if is_video else "Visual NSFW Score"
        st.metric(metric_label, f"{result['visual_score'] * 100:.2f}%")

        if is_video and result.get("flagged_events"):
            st.markdown("**Flagged Timestamps:**")
            for ev in result["flagged_events"]:
                st.write(
                    f"- **{ev['timestamp_sec']}s**: {ev['status']} "
                    f"(Visual: {ev['visual_score'] * 100:.1f}%, Keywords: {ev['flagged_keywords']})"
                )

        st.write("---")
        st.markdown("**OCR Text Detected:**")
        if result["detected_text"]:
            st.code("\n".join(result["detected_text"]))
        else:
            st.caption("No text recognized.")

        if result["flagged_keywords"]:
            st.markdown("**Flagged Banned Words:**")
            st.write(result["flagged_keywords"])
