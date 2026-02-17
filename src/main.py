"""
Fake iMessage Video Generator
==============================
Converts a JSON conversation script into a 9:16 social-media-ready video
with chat bubbles overlaid on a looping background video and pop sound effects.
"""

import json
import math
import os
import random
import sys
import shutil

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright
from moviepy import (
    ImageClip,
    VideoFileClip,
    AudioFileClip,
    CompositeVideoClip,
    CompositeAudioClip,
    concatenate_audioclips,
)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "output")
FRAMES_DIR = os.path.join(OUTPUT_DIR, "frames")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
VIEWPORT_W = 375
VIEWPORT_H = 812
VIDEO_W = 1080
VIDEO_H = 1920
WORDS_PER_SECOND = 0.3  # seconds per word for reading time
BUFFER_SECONDS = 1.0  # pause after each message
INTRO_PAUSE = 0.5  # pause before first message
OUTRO_PAUSE = 1.5  # hold on last frame
FPS = 30


# ===================================================================
# Module 1 — Template Engine
# ===================================================================
class TemplateEngine:
    """Renders the iMessage HTML from a Jinja2 template + conversation data."""

    def __init__(self, template_dir: str = SRC_DIR):
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=False,
        )
        self.template = self.env.get_template("template.html")

    def render(self, messages: list[dict]) -> str:
        """Return fully rendered HTML string."""
        return self.template.render(messages=messages)


# ===================================================================
# Module 2 — Asset Generator  (Playwright)
# ===================================================================
class AssetGenerator:
    """Captures progressive transparent PNG screenshots of the conversation."""

    def __init__(self, html_content: str, output_dir: str = FRAMES_DIR):
        self.html = html_content
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def capture_frames(self, message_count: int) -> list[str]:
        """
        Launch headless Chromium, load the HTML, and progressively reveal
        each message bubble — capturing a transparent screenshot at every step.

        Returns a list of PNG file paths in order.
        """
        frame_paths: list[str] = []

        # Write rendered HTML to a temp file so Playwright can load it
        # (file:// protocol) and resolve the CSS link correctly.
        tmp_html_path = os.path.join(SRC_DIR, "_render_tmp.html")
        with open(tmp_html_path, "w", encoding="utf-8") as f:
            f.write(self.html)

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(
                    viewport={"width": VIEWPORT_W, "height": VIEWPORT_H},
                    device_scale_factor=3,  # Retina-quality renders
                )
                page.goto(f"file://{tmp_html_path}")
                page.wait_for_load_state("networkidle")

                chat = page.locator("#chat-container")

                for i in range(message_count):
                    # Reveal message i
                    page.evaluate(
                        f"document.getElementById('msg-{i}').style.opacity = '1';"
                    )
                    page.wait_for_timeout(100)

                    frame_path = os.path.join(self.output_dir, f"step_{i}.png")
                    chat.screenshot(
                        path=frame_path,
                        omit_background=True,
                        type="png",
                    )
                    frame_paths.append(frame_path)

                browser.close()
        finally:
            # Clean up temp file
            if os.path.exists(tmp_html_path):
                os.remove(tmp_html_path)

        return frame_paths


# ===================================================================
# Module 3 — Video Compositor  (MoviePy)
# ===================================================================
class VideoCompositor:
    """Layers background video, chat frames, and pop SFX into the final clip."""

    def __init__(
        self,
        bg_video_path: str,
        pop_sound_path: str,
        frame_paths: list[str],
        messages: list[dict],
    ):
        self.bg_video_path = bg_video_path
        self.pop_sound_path = pop_sound_path
        self.frame_paths = frame_paths
        self.messages = messages

    # ---- timing helpers ----
    @staticmethod
    def _reading_time(text: str) -> float:
        word_count = len(text.split())
        return max(word_count * WORDS_PER_SECOND + BUFFER_SECONDS, 1.5)

    def _build_timeline(self) -> list[dict]:
        """
        Compute the start time and duration of every message overlay.

        Returns a list of dicts:
            { "index": int, "start": float, "duration": float, "path": str }
        """
        timeline: list[dict] = []
        current_time = INTRO_PAUSE

        for i, msg in enumerate(self.messages):
            duration = self._reading_time(msg["text"])
            timeline.append(
                {
                    "index": i,
                    "start": current_time,
                    "duration": duration,
                    "path": self.frame_paths[i],
                }
            )
            current_time += duration

        return timeline

    def _calculate_total_duration(self, timeline: list[dict]) -> float:
        """Step 1: Calculate the total conversation duration."""
        return timeline[-1]["start"] + timeline[-1]["duration"] + OUTRO_PAUSE

    # ---- main compositing ----
    def compose(self, output_path: str) -> str:
        # Step 1: Build timeline and calculate total conversation duration
        timeline = self._build_timeline()
        total_duration = self._calculate_total_duration(timeline)
        print(f"      Conversation duration: {total_duration:.1f}s")

        # --- Background ---
        # Step 2: Random subclip from the long background video
        # Step 3: Vertical crop (9:16 — 1080×1920)
        bg = self._prepare_background_random_subclip(total_duration)

        # --- Overlay clips (each frame persists until replaced by next) ---
        overlay_clips: list[ImageClip] = []
        for idx, entry in enumerate(timeline):
            start = entry["start"]
            # This frame stays visible until the video ends
            end = total_duration
            dur = end - start

            img_clip = (
                ImageClip(entry["path"])
                .resized(height=VIDEO_H)
                .with_duration(dur)
                .with_start(start)
                .with_position("center")
            )
            overlay_clips.append(img_clip)

        # --- Audio pops ---
        pop = AudioFileClip(self.pop_sound_path)
        audio_clips = []
        for entry in timeline:
            p = pop.with_start(entry["start"])
            audio_clips.append(p)

        # If background has audio, include it underneath
        if bg.audio is not None:
            audio_clips.insert(0, bg.audio.with_duration(total_duration))

        composite_audio = CompositeAudioClip(audio_clips)

        # --- Step 4: Final composite — messages on top of the new background ---
        final = CompositeVideoClip(
            [bg] + overlay_clips,
            size=(VIDEO_W, VIDEO_H),
        )
        final = final.with_duration(total_duration)
        final = final.with_audio(composite_audio)

        final.write_videofile(
            output_path,
            fps=FPS,
            codec="libx264",
            audio_codec="aac",
            preset="medium",
            threads=4,
        )

        # Cleanup
        final.close()
        bg.close()
        pop.close()

        return output_path

    # ---- background helpers ----
    def _prepare_background_random_subclip(self, target_duration: float) -> VideoFileClip:
        """
        1) Load the full background video (e.g. 20 min Minecraft parkour).
        2) Pick a random start point so that a subclip of `target_duration`
           fits within the video.  If the video is shorter than needed,
           the entire video is used and looped.
        3) Resize height → 1920, then center-crop width → 1080 (9:16).
        """
        bg = VideoFileClip(self.bg_video_path)
        bg_duration = bg.duration

        # --- Step 2: Random Subclip ---
        if bg_duration >= target_duration:
            max_start = bg_duration - target_duration
            random_start = random.uniform(0, max_start)
            random_end = random_start + target_duration

            print(
                f"      Random subclip: "
                f"{self._format_time(random_start)} → {self._format_time(random_end)} "
                f"(from {self._format_time(bg_duration)} total)"
            )

            bg = bg.subclipped(random_start, random_end)
        else:
            # Video is shorter than conversation — loop it
            print(
                f"      Background ({bg_duration:.1f}s) shorter than conversation "
                f"({target_duration:.1f}s), looping..."
            )
            loops_needed = math.ceil(target_duration / bg_duration)
            bg = bg.looped(n=loops_needed)
            bg = bg.with_duration(target_duration)

        # --- Step 3: Vertical Crop (9:16 — 1080×1920) ---
        # 3a: Resize so that height = 1920
        cw, ch = bg.size
        scale = VIDEO_H / ch  # scale factor to make height 1920
        bg = bg.resized(scale)

        # 3b: Center-crop width to 1080
        new_w = int(round(cw * scale))
        if new_w > VIDEO_W:
            x_offset = (new_w - VIDEO_W) // 2
            bg = bg.cropped(x1=x_offset, width=VIDEO_W)
        # If new_w happens to be exactly 1080, no crop needed.
        # If somehow narrower (unlikely for 16:9 source), pad would be needed
        # but a 16:9 source scaled to h=1920 gives w=3413, so crop is guaranteed.

        print(f"      Background ready: {VIDEO_W}x{VIDEO_H} @ {target_duration:.1f}s")
        return bg

    @staticmethod
    def _format_time(seconds: float) -> str:
        """Format seconds as MM:SS for readable log output."""
        m = int(seconds) // 60
        s = seconds - (m * 60)
        return f"{m:02d}:{s:05.2f}"


# ===================================================================
# Pipeline
# ===================================================================
def load_conversation(json_path: str) -> list[dict]:
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list) or len(data) == 0:
        raise ValueError("Conversation JSON must be a non-empty array of messages.")
    for i, msg in enumerate(data):
        if "type" not in msg or "text" not in msg:
            raise ValueError(f"Message at index {i} missing 'type' or 'text' key.")
        if msg["type"] not in ("sent", "received"):
            raise ValueError(f"Message type must be 'sent' or 'received', got '{msg['type']}'.")
    return data


def run_pipeline(
    conversation_path: str,
    background_video_path: str,
    pop_sound_path: str,
    output_video_path: str | None = None,
):
    """
    Full pipeline: JSON → HTML → Frames → Video.
    """
    # Resolve defaults
    if output_video_path is None:
        output_video_path = os.path.join(OUTPUT_DIR, "output.mp4")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(FRAMES_DIR, exist_ok=True)

    # Validate inputs
    for label, path in [
        ("Conversation", conversation_path),
        ("Background video", background_video_path),
        ("Pop sound", pop_sound_path),
    ]:
        if not os.path.isfile(path):
            raise FileNotFoundError(f"{label} not found: {path}")

    print("[1/4] Loading conversation...")
    messages = load_conversation(conversation_path)
    print(f"      {len(messages)} messages loaded.")

    print("[2/4] Rendering HTML template...")
    engine = TemplateEngine()
    html = engine.render(messages)

    print("[3/4] Capturing frames with Playwright...")
    generator = AssetGenerator(html)
    frame_paths = generator.capture_frames(len(messages))
    print(f"      {len(frame_paths)} frames captured.")

    print("[4/4] Compositing final video...")
    compositor = VideoCompositor(
        bg_video_path=background_video_path,
        pop_sound_path=pop_sound_path,
        frame_paths=frame_paths,
        messages=messages,
    )
    result = compositor.compose(output_video_path)
    print(f"\nDone! Video saved to: {result}")

    return result


# ===================================================================
# CLI Entry Point
# ===================================================================
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Fake iMessage Video Generator"
    )
    parser.add_argument(
        "--conversation",
        required=True,
        help="Path to the conversation JSON file.",
    )
    parser.add_argument(
        "--background",
        required=True,
        help="Path to the background video file.",
    )
    parser.add_argument(
        "--pop",
        required=True,
        help="Path to the pop sound effect (mp3/wav).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output video path (default: output/output.mp4).",
    )

    args = parser.parse_args()

    run_pipeline(
        conversation_path=args.conversation,
        background_video_path=args.background,
        pop_sound_path=args.pop,
        output_video_path=args.output,
    )


if __name__ == "__main__":
    main()
