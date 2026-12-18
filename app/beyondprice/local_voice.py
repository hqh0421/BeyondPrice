"""Optional offline SenseVoice dictation. Audio passes only through memory and pipes."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from threading import BoundedSemaphore

SAMPLE_RATE = 16000
MAX_SECONDS = 30
MAX_WAV_BYTES = 44 + SAMPLE_RATE * 2 * MAX_SECONDS
MAX_TRANSCRIPT_CHARS = 3000
ENGINE = "sherpa-onnx-sensevoice-int8"
_WHISPER = "sherpa-onnx-whisper-tiny-int8"
_TIMEOUT_SECONDS = 25
_ACTIVE = BoundedSemaphore(1)
_WAV = struct.Struct("<4sI4s4sIHHIIHH4sI")
_PROCESS_ENV = ("PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL")
_MODEL_FILES = {
    ENGINE: {"model.int8.onnx": 239233841, "tokens.txt": 315894},
    _WHISPER: {"tiny-encoder.int8.onnx": 12937772, "tiny-decoder.int8.onnx": 89855401,
               "tiny-tokens.txt": 816730},
}


class VoiceError(ValueError):
    """Bounded error classification; never include audio, text or local paths."""

    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


def _pcm(raw):
    """Accept the canonical single-fmt/single-data WAV emitted by this workbench."""
    if not isinstance(raw, bytes) or len(raw) < _WAV.size + 2:
        raise VoiceError(422, "VOICE_INVALID_AUDIO")
    if len(raw) > MAX_WAV_BYTES:
        raise VoiceError(413, "VOICE_AUDIO_TOO_LONG")
    riff, riff_size, wave, fmt, fmt_size, encoding, channels, rate, byte_rate, align, bits, data, size = _WAV.unpack_from(raw)
    if ((riff, wave, fmt, data) != (b"RIFF", b"WAVE", b"fmt ", b"data")
            or (fmt_size, encoding, channels, rate, byte_rate, align, bits) != (16, 1, 1, SAMPLE_RATE, 32000, 2, 16)
            or size != len(raw) - _WAV.size or riff_size != len(raw) - 8 or size % 2):
        raise VoiceError(422, "VOICE_INVALID_AUDIO")
    return memoryview(raw)[_WAV.size:]


class LocalVoice:
    def __init__(self, *, model_dir=None, engine=None):
        path = model_dir if model_dir is not None else os.environ.get("BP_VOICE_MODEL_DIR")
        self._directory = Path(path) if path else None
        self._engine = engine if engine is not None else os.environ.get("BP_VOICE_ENGINE", ENGINE)

    def _available(self):
        directory = self._directory
        if directory is None or not directory.is_absolute() or self._engine not in _MODEL_FILES:
            return False
        try:
            return (all((directory / name).is_file() and (directory / name).stat().st_size == size
                        for name, size in _MODEL_FILES[self._engine].items())
                    and find_spec("sherpa_onnx") is not None and find_spec("numpy") is not None)
        except (OSError, ImportError, ValueError):
            return False

    def status(self):
        available = self._available()
        return {"available": available, "max_seconds": MAX_SECONDS, **({"engine": self._engine} if available else {})}

    def transcribe(self, raw_wav: bytes):
        _pcm(raw_wav)
        if not self._available():
            raise VoiceError(503, "VOICE_UNAVAILABLE")
        if not _ACTIVE.acquire(blocking=False):
            raise VoiceError(429, "VOICE_BUSY")
        try:
            try:
                proc = subprocess.run(
                    [sys.executable, "-B", "-m", "beyondprice.local_voice", str(self._directory), self._engine],
                    input=raw_wav, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=_TIMEOUT_SECONDS, check=False,
                    env={**{key: os.environ[key] for key in _PROCESS_ENV if key in os.environ},
                         "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
                )
                if proc.returncode == 4 and not proc.stdout:
                    raise VoiceError(422, "VOICE_NO_SPEECH")
                if proc.returncode or not 1 <= len(proc.stdout) <= MAX_TRANSCRIPT_CHARS * 6 + 32:
                    raise VoiceError(503, "VOICE_UNAVAILABLE")
                row = json.loads(proc.stdout)
                result = row.get("text") if type(row) is dict else None
                if (not isinstance(result, str) or not 0 < len(result) <= MAX_TRANSCRIPT_CHARS
                        or not result.strip() or any(not ch.isprintable() for ch in result)):
                    raise VoiceError(503, "VOICE_UNAVAILABLE")
                return {"text": result}
            except subprocess.TimeoutExpired:
                raise VoiceError(504, "VOICE_TIMEOUT") from None
            except VoiceError:
                raise
            except (OSError, UnicodeError, ValueError, RecursionError):
                raise VoiceError(503, "VOICE_UNAVAILABLE") from None
        finally:
            _ACTIVE.release()


def _recognize(audio, model_dir, engine):
    import numpy as np
    import sherpa_onnx

    # Endianness is explicit even when a future host CPU differs from Windows/x86.
    signal = np.frombuffer(_pcm(audio), dtype="<i2").astype(np.float32) / 32768.0
    if float(np.max(np.abs(signal))) < 0.00025:
        return ""
    root = Path(model_dir)
    if engine == ENGINE:
        recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(root / "model.int8.onnx"), tokens=str(root / "tokens.txt"),
            num_threads=2, use_itn=True, language="auto", provider="cpu", debug=False,
        )
    elif engine == _WHISPER:
        recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=str(root / "tiny-encoder.int8.onnx"), decoder=str(root / "tiny-decoder.int8.onnx"),
            tokens=str(root / "tiny-tokens.txt"), num_threads=2, language="", task="transcribe", provider="cpu",
            debug=False,
        )
    else:
        raise VoiceError(503, "VOICE_UNAVAILABLE")
    stream = recognizer.create_stream()
    if engine == _WHISPER:
        stream.set_option("language_candidates", "zh,en")
    stream.accept_waveform(SAMPLE_RATE, signal)
    recognizer.decode_stream(stream)
    result = stream.result.text
    if not isinstance(result, str):
        return ""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in result).split())[:MAX_TRANSCRIPT_CHARS]


def _main():
    if len(sys.argv) != 3:
        return 2
    try:
        if sys.platform.startswith("linux"):
            import resource
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        text = _recognize(sys.stdin.buffer.read(MAX_WAV_BYTES + 1), sys.argv[1], sys.argv[2])
        if not text:
            return 4
        sys.stdout.write(json.dumps({"text": text}, ensure_ascii=True, separators=(",", ":")))
        return 0
    except Exception:
        # The supervising process also discards dependency diagnostics.
        return 5


if __name__ == "__main__":
    raise SystemExit(_main())
