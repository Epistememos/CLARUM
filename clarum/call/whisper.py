"""Speech to text with the open Whisper model, on this computer: on an NVIDIA card when there is one."""
from __future__ import annotations

import importlib.util
import os
import re
import sys
import threading
from pathlib import Path

import numpy as np

GPU_MODEL, CPU_MODEL = "large-v3-turbo", "small"  # 1.6 GB and 0.5 GB, downloaded once
_LOCK = threading.Lock()  # one load, then one transcription at a time
_model = None
running_on = ""

# what Whisper "hears" in silence or music
_NOISE = [re.compile(p, re.I) for p in (
    r"sous-titr(es|age)[^.]*(amara\.org|st' ?501|radio-canada)[^.]*\.?", r"merci d'avoir regardé[^.]*\.?", r"thank(s| you) for watching[^.]*\.?",
    r"[\[(](musique|music|blank_audio|silence|applause|applaudissements|rires|laughs|laughter)[\])]", "♪+")]


def available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def clean(text: str) -> str:
    for rx in _NOISE:
        text = rx.sub(" ", text)
    text = " ".join(text.split())
    return text if re.search(r"\w", text) else ""


def _gpu_libraries() -> None:
    """The NVIDIA libraries come from pip on Windows, where nothing else tells the system where they are."""
    if sys.platform == "win32":
        for folder in (Path(sys.prefix) / "Lib" / "site-packages" / "nvidia").glob("*/bin"):
            if str(folder) not in os.environ["PATH"]:
                os.add_dll_directory(str(folder))
                os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"


def _open(name: str, device: str, precision: str):
    from faster_whisper import WhisperModel

    try:  # already downloaded: no request to the internet
        model = WhisperModel(name, device=device, compute_type=precision, local_files_only=True)
    except Exception:
        model = WhisperModel(name, device=device, compute_type=precision)
    list(model.transcribe(np.zeros(16000, "float32"), language="en")[0])  # a missing NVIDIA library only shows on first use
    return model


def load() -> None:
    """Takes a few seconds, and the time of the download the first time. Later calls return at once."""
    global _model, running_on
    with _LOCK:
        if _model is not None:
            return
        _gpu_libraries()
        import ctranslate2

        if ctranslate2.get_cuda_device_count():
            try:
                _model, running_on = _open(GPU_MODEL, "cuda", "int8_float16"), "graphics card"
                return
            except Exception:  # too little memory, or no NVIDIA libraries: the processor does it
                pass
        _model, running_on = _open(CPU_MODEL, "cpu", "int8"), "processor"


def transcribe(sound: np.ndarray, language: str = "auto", hint: str = "") -> list[tuple[float, str]]:
    """[(seconds from the start, sentence)]. `hint` holds names and words to expect."""
    load()
    with _LOCK:
        segments, _ = _model.transcribe(sound, language=None if language == "auto" else language, initial_prompt=hint or None,
                                        vad_filter=True, condition_on_previous_text=False)
        found = [(s.start, clean(s.text)) for s in segments if s.no_speech_prob < 0.85]
    return [(t, text) for t, text in found if text and not (len(text) > 25 and text.rstrip(".") in hint)]  # it can also repeat the hint
