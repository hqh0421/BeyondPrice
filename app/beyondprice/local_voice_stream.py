"""Bounded, same-host streaming dictation with an isolated native decoder."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import struct
import subprocess
import sys
from threading import Lock, Thread, Timer
from time import monotonic
from uuid import uuid4

from .local_voice import MAX_SECONDS, MAX_TRANSCRIPT_CHARS, SAMPLE_RATE, VoiceError, _ACTIVE, _PROCESS_ENV

STREAM_ENGINE = "sherpa-onnx-online-zipformer-int8"
STREAM_MAX_CHUNK_BYTES = SAMPLE_RATE * 2
_MAX_BYTES = STREAM_MAX_CHUNK_BYTES * MAX_SECONDS
_MAX_REPLY = MAX_TRANSCRIPT_CHARS * 12 + 64
_ID = re.compile(r"[0-9a-f]{32}")
_HEADER = struct.Struct("<cI")
_IDLE_SECONDS = 25
_LIFETIME_SECONDS = 75
_MODEL_FILES = ("encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx", "tokens.txt")


class _Process:
    def __init__(self, root):
        self.child = subprocess.Popen(
            [sys.executable, "-B", "-u", "-m", "beyondprice.local_voice_stream", str(root)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**{k: os.environ[k] for k in _PROCESS_ENV if k in os.environ},
                 "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
        )

    def exchange(self, command, pcm=b"", *, timeout=7):
        reply = SimpleQueue()

        def transact():
            try:
                if command is not None:
                    self.child.stdin.write(_HEADER.pack(command, len(pcm)))
                    self.child.stdin.write(pcm)
                    self.child.stdin.flush()
                raw = self.child.stdout.readline(_MAX_REPLY + 1)
                if not 0 < len(raw) <= _MAX_REPLY or not raw.endswith(b"\n"):
                    raise ValueError()
                result = json.loads(raw)
                if command is None:
                    if result != {"ready": True}:
                        raise ValueError()
                    reply.put("")
                    return
                if type(result) is not dict or result.keys() != {"text"}:
                    raise ValueError()
                text = result["text"]
                if (not isinstance(text, str) or len(text) > MAX_TRANSCRIPT_CHARS
                        or any(not ch.isprintable() for ch in text)):
                    raise ValueError()
                reply.put(text)
            except (OSError, ValueError, UnicodeError, RecursionError):
                reply.put(None)

        worker = Thread(target=transact, daemon=True, name="bp-voice-pipe")
        try:
            worker.start()
            result = reply.get(timeout=timeout)
        except Empty:
            raise VoiceError(504, "VOICE_TIMEOUT") from None
        except RuntimeError:
            raise VoiceError(503, "VOICE_UNAVAILABLE") from None
        if result is None:
            raise VoiceError(503, "VOICE_UNAVAILABLE")
        return result

    def close(self):
        try:
            if self.child.poll() is None:
                self.child.kill()
            self.child.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            return
        for pipe in (self.child.stdin, self.child.stdout):
            try:
                pipe.close()
            except (OSError, ValueError):
                pass


class _Session:
    def __init__(self, process):
        self.id = uuid4().hex
        self.process = process
        self.deadline = monotonic() + _LIFETIME_SECONDS
        self.total = 0
        self.busy = Lock()
        self.timer = None
        self.version = None


class OnlineVoice:
    def __init__(self, *, model_dir=None, process_factory=None):
        path = model_dir if model_dir is not None else os.environ.get("BP_VOICE_STREAM_MODEL_DIR")
        self._dir = Path(path) if path else None
        self._process = process_factory or _Process
        self._lock = Lock()
        self._session = None

    def status(self):
        available = False
        if self._dir is not None and self._dir.is_absolute():
            try:
                available = (
                    all((self._dir / name).is_file() and
                        0 < (self._dir / name).stat().st_size <= (2**20 if name == "tokens.txt" else 512 * 2**20)
                        for name in _MODEL_FILES)
                    and find_spec("numpy") is not None and find_spec("sherpa_onnx") is not None
                )
            except (OSError, ImportError, ValueError):
                pass
        return {"stream_available": available, "stream_max_chunk_bytes": STREAM_MAX_CHUNK_BYTES,
                **({"stream_engine": STREAM_ENGINE} if available else {})}

    def _release(self, session):
        if self._session is session:
            try:
                if session.timer:
                    session.timer.cancel()
                session.process.close()
            finally:
                self._session = None
                _ACTIVE.release()

    def _expire(self, session, version):
        with self._lock:
            if self._session is session and session.version is version:
                self._release(session)

    def _refresh(self, session):
        if session.timer:
            session.timer.cancel()
        session.version = object()
        timer = Timer(max(0, min(_IDLE_SECONDS, session.deadline - monotonic())), self._expire,
                      (session, session.version))
        timer.daemon = True
        session.timer = timer
        try:
            timer.start()
        except RuntimeError:
            self._release(session)
            raise VoiceError(503, "VOICE_UNAVAILABLE") from None

    def _get(self, ident):
        session = self._session
        if not isinstance(ident, str) or not _ID.fullmatch(ident) or session is None or session.id != ident:
            raise VoiceError(404, "VOICE_STREAM_EXPIRED")
        if monotonic() >= session.deadline:
            self._release(session)
            raise VoiceError(404, "VOICE_STREAM_EXPIRED")
        return session

    def start(self):
        if not self.status()["stream_available"]:
            raise VoiceError(503, "VOICE_UNAVAILABLE")
        with self._lock:
            if self._session is not None or not _ACTIVE.acquire(blocking=False):
                raise VoiceError(429, "VOICE_BUSY")
            try:
                session = _Session(self._process(self._dir))
            except (OSError, ValueError, RuntimeError):
                _ACTIVE.release()
                raise VoiceError(503, "VOICE_UNAVAILABLE") from None
            self._session = session
            self._refresh(session)
        try:
            session.process.exchange(None, timeout=20)
            with self._lock:
                self._get(session.id)
                self._refresh(session)
            return {"id": session.id}
        except Exception:
            with self._lock:
                self._release(session)
            raise

    def chunk(self, ident, raw):
        if type(raw) is not bytes or not 0 < len(raw) <= STREAM_MAX_CHUNK_BYTES or len(raw) % 2:
            raise VoiceError(422, "VOICE_INVALID_AUDIO")
        return self._act(ident, b"C", raw)

    def finish(self, ident):
        return self._act(ident, b"F")

    def cancel(self, ident):
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            raise VoiceError(404, "VOICE_STREAM_EXPIRED")
        with self._lock:
            if self._session is not None and self._session.id == ident:
                self._release(self._session)
        return {}

    def _act(self, ident, command, raw=b""):
        with self._lock:
            session = self._get(ident)
            if not session.busy.acquire(blocking=False):
                raise VoiceError(429, "VOICE_BUSY")
            session.total += len(raw)
            if session.total > _MAX_BYTES:
                session.busy.release()
                self._release(session)
                raise VoiceError(413, "VOICE_AUDIO_TOO_LONG")
            try:
                self._refresh(session)
            except VoiceError:
                session.busy.release()
                raise
        try:
            text = session.process.exchange(command, raw)
            with self._lock:
                self._get(ident)
                if command == b"F":
                    self._release(session)
                else:
                    self._refresh(session)
            return {"text": text}
        except Exception:
            with self._lock:
                self._release(session)
            raise
        finally:
            session.busy.release()


def _send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _decode_loop(root):
    import numpy as np
    import sherpa_onnx

    rec = sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(root / "tokens.txt"), encoder=str(root / "encoder.int8.onnx"),
        decoder=str(root / "decoder.onnx"), joiner=str(root / "joiner.int8.onnx"),
        num_threads=2, sample_rate=SAMPLE_RATE,
        enable_endpoint_detection=False, debug=False, provider="cpu",
    )
    stream = rec.create_stream()
    audio = sys.stdin.buffer
    total = 0
    _send({"ready": True})
    while length := audio.read(_HEADER.size):
        op, size = _HEADER.unpack(length)
        if op == b"C" and 0 < size <= STREAM_MAX_CHUNK_BYTES and size % 2 == 0:
            pcm = audio.read(size)
            total += len(pcm)
            if len(pcm) != size or total > _MAX_BYTES:
                return 4
            stream.accept_waveform(SAMPLE_RATE, np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
            del pcm
        elif op == b"F" and size == 0:
            if total:
                stream.accept_waveform(SAMPLE_RATE, np.zeros(SAMPLE_RATE // 2, dtype=np.float32))
            stream.input_finished()
        else:
            return 4
        for _ in range(128):
            if not rec.is_ready(stream):
                break
            rec.decode_stream(stream)
        else:
            return 4
        text = rec.get_result(stream)
        if not isinstance(text, str):
            return 4
        text = " ".join("".join(ch if ch.isprintable() else " " for ch in text).split())[:MAX_TRANSCRIPT_CHARS]
        _send({"text": text})
        if op == b"F":
            return 0
    return 0


def _main():
    if len(sys.argv) != 2:
        return 2
    try:
        if sys.platform.startswith("linux"):
            import resource
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        return _decode_loop(Path(sys.argv[1]))
    except Exception:
        return 5


if __name__ == "__main__":
    raise SystemExit(_main())
