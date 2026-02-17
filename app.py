"""
Fake iMessage Video Generator — Streamlit UI
==============================================
A web interface for creating fake iMessage conversation videos
with a Minecraft parkour background.
"""

import json
import os
import subprocess
import shutil
import time

import streamlit as st

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "output")
CONVERSATION_JSON = os.path.join(ASSETS_DIR, "conversation.json")
DEFAULT_BG_VIDEO = os.path.join(ASSETS_DIR, "background.mp4")
DEFAULT_POP_SOUND = os.path.join(ASSETS_DIR, "pop.mp3")
OUTPUT_VIDEO = os.path.join(OUTPUT_DIR, "output.mp4")
MAIN_SCRIPT = os.path.join(PROJECT_ROOT, "src", "main.py")

# ---------------------------------------------------------------------------
# Page Config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="iMessage Video Generator",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Custom CSS
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    /* ---- Sent bubble (blue, right-aligned) ---- */
    .bubble-sent {
        background: #007AFF;
        color: white;
        padding: 10px 16px;
        border-radius: 18px 18px 4px 18px;
        max-width: 75%;
        margin: 4px 0 4px auto;
        font-size: 15px;
        line-height: 1.4;
        word-wrap: break-word;
    }
    /* ---- Received bubble (gray, left-aligned) ---- */
    .bubble-received {
        background: #E9E9EB;
        color: black;
        padding: 10px 16px;
        border-radius: 18px 18px 18px 4px;
        max-width: 75%;
        margin: 4px auto 4px 0;
        font-size: 15px;
        line-height: 1.4;
        word-wrap: break-word;
    }
    .bubble-wrapper-sent {
        display: flex;
        justify-content: flex-end;
        padding: 2px 8px;
    }
    .bubble-wrapper-received {
        display: flex;
        justify-content: flex-start;
        padding: 2px 8px;
    }
    /* Chat preview container */
    .chat-preview-box {
        background: #FFFFFF;
        border-radius: 16px;
        padding: 16px 8px;
        max-height: 520px;
        overflow-y: auto;
        border: 1px solid #E0E0E0;
    }
    /* Section headers */
    .section-header {
        font-size: 13px;
        font-weight: 600;
        color: #888;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        margin-bottom: 8px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Session State Initialization
# ---------------------------------------------------------------------------
if "messages" not in st.session_state:
    st.session_state.messages = []
if "generating" not in st.session_state:
    st.session_state.generating = False
if "video_ready" not in st.session_state:
    st.session_state.video_ready = False


# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------
def add_message(msg_type: str, text: str):
    """Add a message to the conversation list."""
    st.session_state.messages.append({"type": msg_type, "text": text})


def delete_message(index: int):
    """Delete a message by index."""
    if 0 <= index < len(st.session_state.messages):
        st.session_state.messages.pop(index)


def move_message(index: int, direction: int):
    """Swap a message with its neighbor. direction: -1 = up, +1 = down."""
    new_index = index + direction
    if 0 <= new_index < len(st.session_state.messages):
        msgs = st.session_state.messages
        msgs[index], msgs[new_index] = msgs[new_index], msgs[index]


def save_conversation(messages: list[dict], path: str):
    """Write messages list to a JSON file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=4)


def render_chat_preview(messages: list[dict]):
    """Render an iMessage-style chat preview with HTML."""
    if not messages:
        st.info("Henüz mesaj eklenmedi. Yukarıdan mesaj ekleyerek başlayın.")
        return

    html_parts = ['<div class="chat-preview-box">']
    for msg in messages:
        css_class = "sent" if msg["type"] == "sent" else "received"
        escaped_text = msg["text"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        html_parts.append(
            f'<div class="bubble-wrapper-{css_class}">'
            f'<div class="bubble-{css_class}">{escaped_text}</div>'
            f"</div>"
        )
    html_parts.append("</div>")
    st.markdown("".join(html_parts), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# SIDEBAR — Settings & Generate
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## Ayarlar")

    # ---- Background Video ----
    st.markdown('<p class="section-header">Arka Plan Videosu</p>', unsafe_allow_html=True)

    bg_source = st.radio(
        "Kaynak",
        ["Varsayılan (assets/background.mp4)", "Dosya Yükle"],
        index=0,
        label_visibility="collapsed",
    )

    uploaded_bg = None
    bg_video_path = DEFAULT_BG_VIDEO

    if bg_source == "Dosya Yükle":
        uploaded_bg = st.file_uploader(
            "Video dosyası seçin (.mp4)",
            type=["mp4", "mov", "avi", "mkv"],
            key="bg_upload",
        )
        if uploaded_bg is not None:
            # Save uploaded file to assets
            bg_video_path = os.path.join(ASSETS_DIR, "uploaded_bg.mp4")
            with open(bg_video_path, "wb") as f:
                f.write(uploaded_bg.getvalue())
            st.success(f"Yüklendi: {uploaded_bg.name}")
        else:
            st.caption("Dosya yüklenmezse varsayılan kullanılır.")
            bg_video_path = DEFAULT_BG_VIDEO
    else:
        if os.path.isfile(DEFAULT_BG_VIDEO):
            st.success("background.mp4 mevcut")
        else:
            st.warning("assets/background.mp4 bulunamadı!")

    st.markdown("---")

    # ---- Pop Sound ----
    st.markdown('<p class="section-header">Bildirim Sesi</p>', unsafe_allow_html=True)

    pop_source = st.radio(
        "Kaynak",
        ["Varsayılan (assets/pop.mp3)", "Dosya Yükle"],
        index=0,
        label_visibility="collapsed",
        key="pop_radio",
    )

    pop_sound_path = DEFAULT_POP_SOUND

    if pop_source == "Dosya Yükle":
        uploaded_pop = st.file_uploader(
            "Ses dosyası seçin (.mp3/.wav)",
            type=["mp3", "wav", "ogg", "m4a"],
            key="pop_upload",
        )
        if uploaded_pop is not None:
            pop_sound_path = os.path.join(ASSETS_DIR, "uploaded_pop.mp3")
            with open(pop_sound_path, "wb") as f:
                f.write(uploaded_pop.getvalue())
            st.success(f"Yüklendi: {uploaded_pop.name}")
        else:
            st.caption("Dosya yüklenmezse varsayılan kullanılır.")
            pop_sound_path = DEFAULT_POP_SOUND
    else:
        if os.path.isfile(DEFAULT_POP_SOUND):
            st.success("pop.mp3 mevcut")
        else:
            st.warning("assets/pop.mp3 bulunamadı!")

    st.markdown("---")

    # ---- Message Count Info ----
    msg_count = len(st.session_state.messages)
    st.metric("Toplam Mesaj", msg_count)

    # ---- Generate Button ----
    st.markdown("---")

    can_generate = msg_count >= 2
    if not can_generate:
        st.caption("Video oluşturmak için en az 2 mesaj ekleyin.")

    generate_clicked = st.button(
        "Videoyu Oluştur",
        type="primary",
        disabled=not can_generate,
        use_container_width=True,
    )


# ---------------------------------------------------------------------------
# MAIN AREA — Chat Builder
# ---------------------------------------------------------------------------
st.markdown("# 💬 iMessage Video Generator")
st.caption("Mesajlarınızı ekleyin, önizleyin ve TikTok formatında video oluşturun.")

# ---- Add Message Form ----
col_type, col_text, col_btn = st.columns([1.5, 4, 1])

with col_type:
    msg_type = st.selectbox(
        "Tür",
        options=["sent", "received"],
        format_func=lambda x: "Gönderen (Sent)" if x == "sent" else "Alan (Received)",
    )

with col_text:
    msg_text = st.text_input(
        "Mesaj",
        placeholder="Mesajınızı buraya yazın...",
        key="msg_input",
    )

with col_btn:
    st.markdown("<br>", unsafe_allow_html=True)
    add_clicked = st.button("Ekle", type="primary", use_container_width=True)

if add_clicked and msg_text.strip():
    add_message(msg_type, msg_text.strip())
    st.rerun()

if add_clicked and not msg_text.strip():
    st.warning("Boş mesaj ekleyemezsiniz.")

st.markdown("---")

# ---- Layout: Preview + Message List side by side ----
col_preview, col_list = st.columns([1, 1])

# ---- Chat Preview ----
with col_preview:
    st.markdown("### Sohbet Önizleme")
    render_chat_preview(st.session_state.messages)

# ---- Message List (editable) ----
with col_list:
    st.markdown("### Mesaj Listesi")

    if not st.session_state.messages:
        st.info("Henüz mesaj yok.")
    else:
        for i, msg in enumerate(st.session_state.messages):
            type_emoji = "🔵" if msg["type"] == "sent" else "⚪"
            type_label = "Sent" if msg["type"] == "sent" else "Received"

            cols = st.columns([0.5, 3.5, 0.5, 0.5, 0.5])

            with cols[0]:
                st.markdown(f"**{type_emoji}**")
            with cols[1]:
                st.markdown(f"*{type_label}:* {msg['text']}")
            with cols[2]:
                if st.button("⬆", key=f"up_{i}", help="Yukarı taşı"):
                    move_message(i, -1)
                    st.rerun()
            with cols[3]:
                if st.button("⬇", key=f"down_{i}", help="Aşağı taşı"):
                    move_message(i, +1)
                    st.rerun()
            with cols[4]:
                if st.button("🗑", key=f"del_{i}", help="Sil"):
                    delete_message(i)
                    st.rerun()

    # ---- Quick Actions ----
    st.markdown("---")
    qcol1, qcol2, qcol3 = st.columns(3)
    with qcol1:
        if st.button("Tümünü Temizle", use_container_width=True):
            st.session_state.messages = []
            st.rerun()
    with qcol2:
        if st.button("Örnek Yükle", use_container_width=True):
            st.session_state.messages = [
                {"type": "received", "text": "Hey, are you coming tonight?"},
                {"type": "sent", "text": "Can't tonight, too much homework 😔"},
                {"type": "received", "text": "Come on it'll be fun"},
                {"type": "received", "text": "Everyone's gonna be there"},
                {"type": "sent", "text": "Who's everyone?"},
                {"type": "received", "text": "Jake, Sarah, Mike, literally the whole group"},
                {"type": "sent", "text": "Ugh fine you convinced me"},
                {"type": "sent", "text": "But if I fail my exam tomorrow it's your fault"},
                {"type": "received", "text": "LETS GOOO 🎉🎉🎉"},
                {"type": "sent", "text": "Pick me up at 8?"},
                {"type": "received", "text": "Already on my way 😂"},
            ]
            st.rerun()
    with qcol3:
        if st.button("JSON'dan Yükle", use_container_width=True):
            if os.path.isfile(CONVERSATION_JSON):
                with open(CONVERSATION_JSON, "r", encoding="utf-8") as f:
                    st.session_state.messages = json.load(f)
                st.rerun()
            else:
                st.error("conversation.json bulunamadı!")


# ---------------------------------------------------------------------------
# VIDEO GENERATION
# ---------------------------------------------------------------------------
if generate_clicked and can_generate:
    st.markdown("---")
    st.markdown("### Video Oluşturuluyor...")

    # Step 1: Save conversation JSON
    save_conversation(st.session_state.messages, CONVERSATION_JSON)

    # Step 2: Run the pipeline via subprocess
    progress_bar = st.progress(0, text="Hazırlanıyor...")
    log_container = st.empty()

    cmd = [
        "python", MAIN_SCRIPT,
        "--conversation", CONVERSATION_JSON,
        "--background", bg_video_path,
        "--pop", pop_sound_path,
        "--output", OUTPUT_VIDEO,
    ]

    progress_bar.progress(10, text="Pipeline başlatılıyor...")

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=PROJECT_ROOT,
        )

        log_lines = []
        step_progress = {
            "[1/4]": 20,
            "[2/4]": 40,
            "[3/4]": 60,
            "[4/4]": 80,
        }

        for line in process.stdout:
            line = line.rstrip()
            log_lines.append(line)

            # Update progress based on pipeline step
            for step_key, pct in step_progress.items():
                if step_key in line:
                    step_label = line.strip()
                    progress_bar.progress(pct, text=step_label)

            # Show last 12 lines of log
            log_container.code("\n".join(log_lines[-12:]), language="text")

        process.wait()

        if process.returncode == 0:
            progress_bar.progress(100, text="Tamamlandı!")
            st.success("Video başarıyla oluşturuldu!")

            # Step 3: Show the video
            if os.path.isfile(OUTPUT_VIDEO):
                st.markdown("### Sonuç")
                st.video(OUTPUT_VIDEO)

                # Download button
                with open(OUTPUT_VIDEO, "rb") as vf:
                    st.download_button(
                        label="Videoyu İndir",
                        data=vf,
                        file_name="imessage_video.mp4",
                        mime="video/mp4",
                        type="primary",
                    )
            else:
                st.error("Video dosyası bulunamadı!")
        else:
            progress_bar.progress(100, text="Hata!")
            st.error(f"Pipeline hata ile sonlandı (kod: {process.returncode})")
            st.code("\n".join(log_lines[-20:]), language="text")

    except FileNotFoundError:
        st.error(
            "Python veya main.py bulunamadı. "
            "Lütfen proje yapısını ve bağımlılıkları kontrol edin."
        )
    except Exception as e:
        st.error(f"Beklenmeyen hata: {e}")

# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.markdown("---")
st.caption("Fake iMessage Video Generator — Streamlit UI")
