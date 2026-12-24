from __future__ import annotations

import tempfile
import threading
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

from .config import SAMPLE_RATE, Settings, clean_transcription


def token_budget(configured: int, seconds: float) -> int:
    """Generation limit that never cuts a long dictation short.

    Speech is about 4 tokens per second; 12 leaves a wide margin and costs
    nothing, because generation stops by itself at the end of the text.
    """
    return max(configured, int(seconds * 12))


class Transcriber:
    """Lazy-loaded Qwen3-ASR inference wrapper (native transformers backend)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model = None
        self.processor = None
        self.device = None
        self.dtype = None
        self.load_error: str | None = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()

    @property
    def is_loaded(self) -> bool:
        return self.model is not None and self.processor is not None

    def _resolve_device_and_dtype(self) -> tuple[str, torch.dtype]:
        torch.backends.cuda.matmul.allow_tf32 = True
        requested = self.settings.device
        if requested == "auto":
            if torch.cuda.is_available():
                device = "cuda:0"
            elif getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"
        elif requested == "cuda":
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA requested but torch.cuda.is_available() is False")
            device = "cuda:0"
        elif requested == "mps":
            if not (getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available()):
                raise RuntimeError("MPS requested but not available on this machine")
            device = "mps"
        elif requested == "cpu":
            device = "cpu"
        else:
            device = requested

        if device.startswith("cuda"):
            dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        elif device.startswith("mps"):
            dtype = torch.float16
        else:
            dtype = torch.float32
        return device, dtype

    def load(self) -> None:
        with self._load_lock:
            if self.is_loaded:
                return
            self.load_error = None
            try:
                from transformers import AutoModelForMultimodalLM, AutoProcessor

                device, dtype = self._resolve_device_and_dtype()
                processor = AutoProcessor.from_pretrained(self.settings.model_id)
                model = AutoModelForMultimodalLM.from_pretrained(
                    self.settings.model_id,
                    dtype=dtype,
                    device_map={"": device},
                    low_cpu_mem_usage=True,
                )
                model.eval()
                self.processor = processor
                self.model = model
                self.device = device
                self.dtype = dtype
            except Exception as exc:  # pragma: no cover - surfaced via /health
                self.load_error = f"{type(exc).__name__}: {exc}"
                raise

    def transcribe_array(self, audio: np.ndarray) -> dict:
        if not self.is_loaded:
            self.load()
        assert self.model is not None and self.processor is not None

        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 1.0:
            audio = audio / peak * 0.95

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            sf.write(str(tmp_path), audio, SAMPLE_RATE, subtype="PCM_16")
            return self.transcribe_file(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    def transcribe_file(self, wav_path: Path | str) -> dict:
        if not self.is_loaded:
            self.load()
        assert self.model is not None and self.processor is not None

        kwargs = {"audio": str(wav_path)}
        if self.settings.language_hint:
            kwargs["language"] = self.settings.language_hint
        if self.settings.prompt.strip():
            kwargs["prompt"] = self.settings.prompt.strip()

        max_new_tokens = token_budget(self.settings.max_new_tokens, sf.info(str(wav_path)).duration)

        with self._infer_lock, torch.inference_mode():
            inputs = self.processor.apply_transcription_request(**kwargs).to(
                self.model.device, self.model.dtype
            )
            output_ids = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
            )
            generated = output_ids[:, inputs["input_ids"].shape[1] :]
            language = None
            try:
                parsed = self.processor.decode(generated, return_format="parsed")[0]
                if isinstance(parsed, dict):
                    language = parsed.get("language")
                    text = parsed.get("transcription", "")
                else:
                    text = str(parsed)
            except Exception:
                text = self.processor.decode(generated, return_format="transcription_only")[0]

        return {"text": clean_transcription(text), "language": language}
