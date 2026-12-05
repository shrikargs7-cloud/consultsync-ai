import os
import threading

from dotenv import load_dotenv
from google import genai

# Load .env and clear any stale shell GOOGLE_API_KEY so GEMINI_API_KEY is used cleanly
load_dotenv(override=True)
os.environ.pop("GOOGLE_API_KEY", None)
_API_KEY = os.environ["GEMINI_API_KEY"]

_TLS = threading.local()


def get_client() -> genai.Client:
    """Returns a thread-local v1 genai.Client so parallel threads never deadlock httpx2."""
    c = getattr(_TLS, "v1_client", None)
    if c is None:
        c = genai.Client(api_key=_API_KEY, http_options={"timeout": 45_000})
        _TLS.v1_client = c
    return c


def get_beta_client() -> genai.Client:
    """Returns a thread-local v1beta genai.Client so parallel threads never deadlock httpx2."""
    c = getattr(_TLS, "beta_client", None)
    if c is None:
        c = genai.Client(api_key=_API_KEY, http_options={"api_version": "v1beta", "timeout": 45_000})
        _TLS.beta_client = c
    return c


def generate_content_resilient(
    *,
    contents,
    config=None,
    primary_model: str = "gemini-3.5-flash-lite",
    fallback_models: tuple[str, ...] = ("gemini-4-hydrogen",),
):
    """Calls generate_content with automatic retry + model fallback on transient 503/429 spikes."""
    import time as _time

    candidates = [primary_model, *[m for m in fallback_models if m != primary_model]]
    last_exc: Exception | None = None
    for model_name in candidates:
        for attempt in range(2):
            try:
                return get_client().models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                if any(code in msg for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "DEADLINE")):
                    _time.sleep(0.8 * (attempt + 1))
                    continue
                raise
    assert last_exc is not None
    raise last_exc

MODEL_IDS = {
    # Gemini 4 reasoning and coding models (defaulting to gemini-4-hydrogen where neon/carbon hit 429 quota)
    "frontier_deep": os.getenv("GEMINI_FRONTIER_DEEP", "gemini-4-hydrogen"),
    "frontier_fast": os.getenv("GEMINI_FRONTIER_FAST", "gemini-4-hydrogen"),
    "fast_workhorse": "gemini-4-hydrogen",
    "frontier_argon": "gemini-4-hydrogen",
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

# Stable v1 client for Gemini model calls
client = genai.Client(
    api_key=_API_KEY,
    http_options={"timeout": 60_000},
)

# v1beta client for Interactions API, Managed Agents, and the Decisions API
beta_client = genai.Client(
    api_key=_API_KEY,
    http_options={"api_version": "v1beta", "timeout": 60_000},
)
