import os

import httpx2 as httpx
from dotenv import load_dotenv
from google import genai

# Load .env and clear any stale shell GOOGLE_API_KEY so GEMINI_API_KEY is used cleanly
load_dotenv(override=True)
os.environ.pop("GOOGLE_API_KEY", None)
_API_KEY = os.environ["GEMINI_API_KEY"]

# Bind to IPv4 (0.0.0.0) so broken venue/ISP IPv6 routes never stall live API calls
_IPV4_HTTP_ARGS = {
    "client_args": {"transport": httpx.HTTPTransport(local_address="0.0.0.0")},
    "async_client_args": {"transport": httpx.AsyncHTTPTransport(local_address="0.0.0.0")},
}

MODEL_IDS = {
    # Gemini 4 reasoning and coding models (1M unified context + long decode)
    "frontier_deep": "gemini-4-carbon",
    "frontier_fast": "gemini-4-neon",
    "fast_workhorse": "gemini-4-hydrogen",
    "frontier_argon": "gemini-4-argon",
    "text_fast_lite": "gemini-3.5-flash-lite",
    # Calibrated multimodal routing, gating, and rubric scoring (v1beta)
    "decisions": "gemini-decision-1",
    # Managed agents (v1beta)
    "antigravity_agent": "antigravity-preview-09-2026",
    "deep_research": "deep-research-preview-04-2026",
    "deep_research_max": "deep-research-max-preview-04-2026",
    # Live voice, camera, transcription, translation, and speech
    "live_voice_vision": "gemini-3.8-live",
    "live_extended_thinking": "gemini-3.8-live-extended-thinking",
    "transcribe_batch": "gemini-3.5-transcribe",
    "transcribe_live": "gemini-3.5-transcribe-live",
    "live_translate": "gemini-3.5-live-translate-preview",
    "tts_studio": "gemini-3.8-flash-tts",
    "tts_fast": "gemini-3.8-flash-lite-tts",
    # Native images, video with audio, and music
    "image_default": "gemini-nano-banana-2.1",
    "image_pro": "gemini-3-pro-image",
    "image_fast": "gemini-3.1-flash-lite-image",
    "video_audio": "gemini-omni-1.2-flash",
    "music_song": "lyria-3.5",
    "music_loop": "lyria-3-clip-preview",
    # Open-weight Gemma 4 models on the Interactions API
    "gemma_dense": "gemma-4-31b-it",
    "gemma_moe": "gemma-4-26b-a4b-it",
}

# Stable v1 client for Interactions API model calls
client = genai.Client(
    api_key=_API_KEY,
    http_options={**_IPV4_HTTP_ARGS},
)

# v1beta client for Managed Agents, Environments, and the Decisions API
beta_client = genai.Client(
    api_key=_API_KEY,
    http_options={"api_version": "v1beta", **_IPV4_HTTP_ARGS},
)
