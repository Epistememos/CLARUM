"""Sound: the microphone, what the computer plays, and cutting both into pieces of speech at the pauses."""
from __future__ import annotations

import ctypes
import importlib
import importlib.util
import sys
import threading
import warnings
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np

RATE, BLOCK = 16000, 1600  # Whisper wants 16 kHz; sound is read a tenth of a second at a time
_BLOCK_S = BLOCK / RATE
_MIN, _MAX, _PAUSE, _SPEECH, _BEFORE = 2.0, 14.0, 0.7, 0.3, 3  # seconds; _BEFORE: blocks kept from before the first word


def available() -> bool:
    return importlib.util.find_spec("soundcard") is not None


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    playback: bool  # what the computer plays, rather than a microphone


@contextmanager
def _sound():
    """Windows gives sound only to threads that have signed up for it."""
    if "soundcard" not in sys.modules:  # its import fails on a thread that has signed up already: use a new one
        loader = threading.Thread(target=importlib.import_module, args=("soundcard",))
        loader.start()
        loader.join()
    com = ctypes.windll.ole32 if sys.platform == "win32" else None
    joined = com is not None and com.CoInitializeEx(None, 0) >= 0
    try:
        import soundcard

        yield soundcard
    finally:
        if joined:
            com.CoUninitialize()


def devices() -> tuple[list[Device], list[Device]]:
    """(microphones, playback devices), the default ones first."""
    with _sound() as sc:
        mics, speakers = sc.all_microphones(), sc.all_speakers()
        mic = sc.default_microphone().id if mics else ""
        speaker = sc.default_speaker().id if speakers else ""
        return ([Device(m.id, m.name, False) for m in sorted(mics, key=lambda m: m.id != mic)],
                [Device(s.id, s.name, True) for s in sorted(speakers, key=lambda s: s.id != speaker)])


def blocks(device: Device, stop):
    """The sound of a device, block after block, until stop is set."""
    with _sound() as sc, warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "data discontinuity": a few lost milliseconds
        source = sc.get_microphone(device.id, include_loopback=device.playback)
        with source.recorder(samplerate=RATE, channels=1, blocksize=BLOCK) as recorder:
            while not stop.is_set():
                yield recorder.record(BLOCK).ravel().astype("float32")


class Chunker:
    """Cuts one source into pieces of speech. A block is speech when it is clearly louder than the background noise,
    which is followed as the call goes. Silence, coughs and clicks are dropped."""

    def __init__(self) -> None:
        self.level, self._floor = 0.0, 0.004
        self._kept: list[np.ndarray] = []
        self._before: list[np.ndarray] = []
        self._speech = self._silence = 0.0

    def push(self, block: np.ndarray) -> np.ndarray | None:
        """A finished piece of speech, or None."""
        self.level = float(np.sqrt(np.mean(block * block)))
        speech = self.level > max(0.006, self._floor * 3)
        if not speech:
            self._floor = self._floor * 0.95 + self.level * 0.05
        if not self._kept:
            self._before = (self._before + [block])[-_BEFORE - 1:]
            if speech:
                self._kept, self._before, self._speech, self._silence = self._before, [], _BLOCK_S, 0.0
            return None
        self._kept.append(block)
        if speech:
            self._speech, self._silence = self._speech + _BLOCK_S, 0.0
        else:
            self._silence += _BLOCK_S
        length = len(self._kept) * _BLOCK_S
        if (length >= _MIN and self._silence >= _PAUSE) or length >= _MAX:
            return self.flush()
        return None

    def flush(self) -> np.ndarray | None:
        kept, enough = self._kept, self._speech >= _SPEECH
        self._kept, self._speech, self._silence = [], 0.0, 0.0
        return np.concatenate(kept) if kept and enough else None
