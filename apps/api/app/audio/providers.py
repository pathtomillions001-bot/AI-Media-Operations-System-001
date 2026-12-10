from __future__ import annotations

import asyncio
import base64
import binascii
import importlib.util
import io
import json
import math
import re
import struct
import threading
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

import httpx
from openai import AsyncOpenAI

from app.core.config import Settings

OPENAI_TTS_VOICES = (
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "fable",
    "marin",
    "onyx",
    "nova",
    "sage",
    "shimmer",
    "verse",
    "cedar",
)


class AudioProviderError(RuntimeError):
    def __init__(self, message: str, *, category: str = "provider_error", retryable: bool = False):
        super().__init__(message)
        self.category = category
        self.retryable = retryable


class AudioProviderNotConfigured(AudioProviderError):
    def __init__(self, message: str):
        super().__init__(message, category="provider_not_configured")


@dataclass(frozen=True, slots=True)
class GeneratedAudio:
    content: bytes
    content_type: str
    provider: str
    model_id: str
    usage: dict[str, Any] = field(default_factory=dict)
    alignment: list[dict[str, Any]] = field(default_factory=list)
    actual_cost_usd: float | None = None
    cost_source: str = "not_reported"
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def extension(self) -> str:
        return {
            "audio/wav": "wav",
            "audio/x-wav": "wav",
            "audio/mpeg": "mp3",
            "audio/mp3": "mp3",
            "audio/ogg": "ogg",
            "audio/flac": "flac",
            "audio/aac": "aac",
            "audio/opus": "opus",
            "audio/pcm": "pcm",
        }.get(self.content_type.split(";", 1)[0].casefold(), "bin")


class TTSProvider(Protocol):
    name: str
    model_id: str
    configured: bool
    is_live_provider: bool
    capabilities: dict[str, bool]

    async def synthesize(
        self,
        *,
        text: str,
        voice_id: str,
        model_id: str,
        language: str,
        parameters: dict[str, Any],
        instructions: str = "",
        include_timestamps: bool = False,
    ) -> GeneratedAudio: ...

    async def list_voices(self, *, language: str = "en") -> list[dict[str, Any]]: ...

    async def close(self) -> None: ...


def _safe_provider_base_url(value: str) -> bool:
    parsed = urlsplit(value.rstrip("/"))
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    safe_https = parsed.scheme == "https" and bool(parsed.hostname)
    return bool(
        (safe_https or local_http)
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
    )


def _http_error(provider: str, status_code: int, operation: str) -> AudioProviderError:
    retryable = status_code == 429 or status_code >= 500
    category = (
        "rate_limited"
        if status_code == 429
        else ("provider_unavailable" if retryable else "provider_request_failed")
    )
    return AudioProviderError(
        f"{provider} {operation} failed with HTTP {status_code}.",
        category=category,
        retryable=retryable,
    )


async def _read_limited_response(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_bytes: int,
    **kwargs: Any,
) -> tuple[httpx.Response, bytes]:
    async with client.stream(method, url, **kwargs) as response:
        if response.status_code != 200:
            await response.aread()
            return response, b""
        declared = response.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise AudioProviderError(
                "Provider response exceeded the configured size limit.", category="output_too_large"
            )
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > max_bytes:
                raise AudioProviderError(
                    "Provider response exceeded the configured size limit.",
                    category="output_too_large",
                )
            chunks.append(chunk)
        return response, b"".join(chunks)


class OpenAITTSProvider:
    """OpenAI speech adapter using its separately configured TTS credential."""

    name = "openai"
    is_live_provider = True
    capabilities = {
        "tts": True,
        "long_form_speech": False,
        "voice_selection": True,
        "voice_cloning": False,
        "pronunciation_dictionary": False,
        "streaming": True,
        "timestamps": False,
        "music": False,
        "music_stems": False,
        "sound_effects": False,
        "wav_output": True,
        "mp3_output": True,
        "voice_consistency_controls": True,
    }

    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.audio_openai_tts_model.strip()
        self.timeout_seconds = settings.audio_openai_tts_timeout_seconds
        self.max_response_bytes = settings.audio_openai_tts_max_response_bytes
        key = settings.audio_openai_tts_api_key.get_secret_value().strip()
        self._client = (
            AsyncOpenAI(api_key=key, timeout=self.timeout_seconds)
            if settings.audio_openai_tts_enabled and key and self.model_id
            else None
        )
        self.configured = self._client is not None

    async def list_voices(self, *, language: str = "en") -> list[dict[str, Any]]:
        return [
            {
                "provider": self.name,
                "voice_id": voice,
                "name": voice.replace("_", " ").title(),
                "language": language,
                "accent": "provider-defined; audition required",
                "metadata_source": "OpenAI Python SDK speech voice enum",
                "preview_available": self.configured,
            }
            for voice in OPENAI_TTS_VOICES
        ]

    async def synthesize(
        self,
        *,
        text: str,
        voice_id: str,
        model_id: str,
        language: str,
        parameters: dict[str, Any],
        instructions: str = "",
        include_timestamps: bool = False,
    ) -> GeneratedAudio:
        del language, include_timestamps
        if not self.configured or self._client is None:
            raise AudioProviderNotConfigured(
                "OpenAI TTS requires AUDIO_OPENAI_TTS_ENABLED, "
                "AUDIO_OPENAI_TTS_API_KEY, and AUDIO_OPENAI_TTS_MODEL."
            )
        if voice_id not in OPENAI_TTS_VOICES:
            raise AudioProviderError(
                "The selected voice is not in the configured OpenAI speech voice set."
            )
        speed = float(parameters.get("speed", 1.0))
        if not math.isfinite(speed) or not 0.25 <= speed <= 4.0:
            raise ValueError("OpenAI speech speed must be between 0.25 and 4.0.")
        response_format = str(parameters.get("response_format", "wav")).casefold()
        if response_format not in {"wav", "mp3", "opus", "aac", "flac", "pcm"}:
            raise ValueError(
                "OpenAI speech response format must be wav, mp3, opus, aac, flac, or pcm."
            )
        active_model = model_id.strip() or self.model_id
        request: dict[str, Any] = {
            "input": text,
            "model": active_model,
            "voice": voice_id,
            "response_format": response_format,
            "speed": speed,
        }
        if instructions and active_model.startswith("gpt-4o-mini-tts"):
            request["instructions"] = instructions[:1000]
        try:
            response = await self._client.audio.speech.create(**request)
            content = response.content
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            retryable = status_code == 429 or (isinstance(status_code, int) and status_code >= 500)
            category = (
                "rate_limited"
                if status_code == 429
                else ("provider_unavailable" if retryable else "provider_request_failed")
            )
            raise AudioProviderError(
                f"OpenAI speech generation failed ({type(exc).__name__}).",
                category=category,
                retryable=retryable,
            ) from None
        if not isinstance(content, bytes) or not content:
            raise AudioProviderError(
                "OpenAI returned an empty audio response.", category="invalid_audio"
            )
        if len(content) > self.max_response_bytes:
            raise AudioProviderError(
                "OpenAI audio exceeded the configured response size limit.",
                category="output_too_large",
            )
        content_type = {
            "wav": "audio/wav",
            "mp3": "audio/mpeg",
            "opus": "audio/opus",
            "aac": "audio/aac",
            "flac": "audio/flac",
            "pcm": "audio/pcm",
        }[response_format]
        return GeneratedAudio(
            content=content,
            content_type=content_type,
            provider=self.name,
            model_id=active_model,
            usage={"characters": len(text), "reported_usage": "not_returned_by_speech_response"},
            metadata={
                "voice_id": voice_id,
                "speed": speed,
                "instructions_applied": bool(request.get("instructions")),
            },
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()


class ElevenLabsTTSProvider:
    """ElevenLabs speech adapter aligned to the inspected v2 SDK endpoint shapes."""

    name = "elevenlabs"
    is_live_provider = True
    capabilities = {
        "tts": True,
        "long_form_speech": True,
        "voice_selection": True,
        "voice_cloning": False,
        "pronunciation_dictionary": True,
        "streaming": True,
        "timestamps": True,
        "forced_alignment": True,
        "music": True,
        "music_stems": False,
        "sound_effects": True,
        "wav_output": False,
        "mp3_output": True,
        "voice_consistency_controls": True,
    }

    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.audio_elevenlabs_tts_model.strip()
        self.music_model_id = settings.audio_elevenlabs_music_model.strip()
        self.sfx_model_id = settings.audio_elevenlabs_sfx_model.strip()
        self.base_url = settings.audio_elevenlabs_base_url.rstrip("/")
        self.timeout_seconds = settings.audio_request_timeout_seconds
        self.max_response_bytes = settings.audio_max_generated_bytes
        self.api_key = settings.audio_elevenlabs_api_key.get_secret_value().strip()
        parsed = urlsplit(self.base_url)
        local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
        safe_https = parsed.scheme == "https" and bool(parsed.hostname)
        self.configured = bool(
            settings.audio_elevenlabs_enabled
            and self.api_key
            and (safe_https or local_http)
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
            and self.model_id
        )

    def _headers(self) -> dict[str, str]:
        return {"xi-api-key": self.api_key, "Accept": "application/json"}

    async def list_voices(self, *, language: str = "en") -> list[dict[str, Any]]:
        del language
        if not self.configured:
            raise AudioProviderNotConfigured("ElevenLabs voice browsing is not configured.")
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, follow_redirects=False
            ) as client:
                response = await client.get(
                    f"{self.base_url}/v2/voices",
                    params={"page_size": 100},
                    headers=self._headers(),
                )
        except httpx.HTTPError as exc:
            raise AudioProviderError(
                f"ElevenLabs voice listing failed ({type(exc).__name__}).",
                category="provider_unavailable",
                retryable=True,
            ) from None
        if response.status_code != 200:
            raise _http_error(self.name, response.status_code, "voice listing")
        if len(response.content) > 2_000_000:
            raise AudioProviderError(
                "ElevenLabs voice response exceeded the metadata size limit.",
                category="output_too_large",
            )
        payload = response.json()
        voices = payload.get("voices", []) if isinstance(payload, dict) else []
        output = []
        for voice in voices:
            if not isinstance(voice, dict):
                continue
            labels: dict[str, Any] = (
                voice["labels"] if isinstance(voice.get("labels"), dict) else {}
            )
            output.append(
                {
                    "provider": self.name,
                    "voice_id": str(voice.get("voice_id", "")),
                    "name": str(voice.get("name", "Unnamed provider voice")),
                    "language": str(labels.get("language", "provider metadata unavailable")),
                    "accent": str(labels.get("accent", "provider metadata unavailable")),
                    "category": str(voice.get("category", "")),
                    "labels": labels,
                    "preview_url": voice.get("preview_url"),
                    "preview_available": bool(voice.get("preview_url")),
                    "metadata_source": "ElevenLabs v2 voices API",
                }
            )
        return output

    async def synthesize(
        self,
        *,
        text: str,
        voice_id: str,
        model_id: str,
        language: str,
        parameters: dict[str, Any],
        instructions: str = "",
        include_timestamps: bool = False,
    ) -> GeneratedAudio:
        del instructions
        if not self.configured:
            raise AudioProviderNotConfigured("ElevenLabs TTS is not configured.")
        if not 1 <= len(text) <= 30_000:
            raise ValueError("ElevenLabs narration input must contain 1 to 30,000 characters.")
        if not voice_id.strip():
            raise ValueError("An ElevenLabs voice ID is required.")
        model = model_id.strip() or self.model_id
        voice_settings: dict[str, Any] = {}
        for key, lower, upper in (
            ("stability", 0.0, 1.0),
            ("similarity_boost", 0.0, 1.0),
            ("style", 0.0, 1.0),
            ("speed", 0.7, 1.2),
        ):
            if key in parameters:
                value = float(parameters[key])
                if not math.isfinite(value) or not lower <= value <= upper:
                    raise ValueError(f"ElevenLabs {key} must be between {lower} and {upper}.")
                voice_settings[key] = value
        if "use_speaker_boost" in parameters:
            voice_settings["use_speaker_boost"] = bool(parameters["use_speaker_boost"])
        output_format = str(parameters.get("output_format", "mp3_44100_128"))
        endpoint = f"{self.base_url}/v1/text-to-speech/{quote(voice_id, safe='')}"
        if include_timestamps:
            endpoint += "/with-timestamps"
        body: dict[str, Any] = {
            "text": text,
            "model_id": model,
            "voice_settings": voice_settings,
            "apply_text_normalization": "auto",
        }
        if language:
            body["language_code"] = language
        for key in ("previous_text", "next_text"):
            context_text = parameters.get(key)
            if isinstance(context_text, str) and context_text.strip():
                body[key] = context_text[:1000]
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, follow_redirects=False
            ) as client:
                response, response_body = await _read_limited_response(
                    client,
                    "POST",
                    endpoint,
                    max_bytes=self.max_response_bytes,
                    params={"output_format": output_format},
                    headers={**self._headers(), "Content-Type": "application/json"},
                    json=body,
                )
        except AudioProviderError:
            raise
        except httpx.HTTPError as exc:
            raise AudioProviderError(
                f"ElevenLabs speech generation failed ({type(exc).__name__}).",
                category="provider_unavailable",
                retryable=True,
            ) from None
        if response.status_code != 200:
            raise _http_error(self.name, response.status_code, "speech generation")
        content_type = response.headers.get("content-type", "audio/mpeg").split(";", 1)[0]
        alignment: list[dict[str, Any]] = []
        if include_timestamps:
            content_type = "audio/wav" if output_format.startswith("wav") else "audio/mpeg"
            try:
                payload = json.loads(response_body)
                encoded = payload.get("audio_base64")
                content = (
                    base64.b64decode(encoded, validate=True) if isinstance(encoded, str) else b""
                )
                alignment = self._alignment_words(
                    payload.get("normalized_alignment") or payload.get("alignment")
                )
            except (ValueError, TypeError, binascii.Error):
                raise AudioProviderError(
                    "ElevenLabs timestamp response did not contain valid encoded audio.",
                    category="invalid_audio",
                ) from None
        else:
            content = response_body
        if not content:
            raise AudioProviderError("ElevenLabs returned empty audio.", category="invalid_audio")
        if len(content) > self.max_response_bytes:
            raise AudioProviderError(
                "ElevenLabs audio exceeded the configured response size limit.",
                category="output_too_large",
            )
        return GeneratedAudio(
            content=content,
            content_type=content_type,
            provider=self.name,
            model_id=model,
            usage={"characters": len(text), "reported_usage": "not_returned_by_audio_response"},
            alignment=alignment,
            metadata={
                "voice_id": voice_id,
                "output_format": output_format,
                "timestamps_returned": bool(alignment),
            },
        )

    @staticmethod
    def _alignment_words(alignment: Any) -> list[dict[str, Any]]:
        if not isinstance(alignment, dict):
            return []
        chars = alignment.get("chars") or alignment.get("characters")
        milliseconds = isinstance(alignment.get("char_start_times_ms"), list)
        starts = (
            alignment.get("char_start_times_ms")
            if milliseconds
            else alignment.get("character_start_times_seconds")
        )
        durations = alignment.get("char_durations_ms")
        ends = alignment.get("character_end_times_seconds")
        if not isinstance(chars, list) or not isinstance(starts, list):
            return []
        output: list[dict[str, Any]] = []
        current: list[str] = []
        current_start: float | None = None
        current_end = 0.0
        for index, character in enumerate(chars):
            if index >= len(starts):
                break
            start = float(starts[index])
            if milliseconds:
                start /= 1000.0
            if isinstance(ends, list) and index < len(ends):
                end = float(ends[index])
            elif milliseconds:
                duration = (
                    float(durations[index])
                    if isinstance(durations, list) and index < len(durations)
                    else 0.0
                )
                end = start + duration / 1000.0
            else:
                end = start
            char = str(character)
            if char.isspace():
                if current and current_start is not None:
                    output.append(
                        {
                            "text": "".join(current),
                            "start_seconds": current_start,
                            "end_seconds": current_end,
                        }
                    )
                    current = []
                    current_start = None
                continue
            if current_start is None:
                current_start = start
            current.append(char)
            current_end = max(start, end)
        if current and current_start is not None:
            output.append(
                {
                    "text": "".join(current),
                    "start_seconds": current_start,
                    "end_seconds": current_end,
                }
            )
        return output

    async def align_transcript(
        self, *, content: bytes, filename: str, text: str, content_type: str = "audio/wav"
    ) -> dict[str, Any]:
        if not self.configured:
            raise AudioProviderNotConfigured("ElevenLabs forced alignment is not configured.")
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, follow_redirects=False
            ) as client:
                response = await client.post(
                    f"{self.base_url}/v1/forced-alignment",
                    headers={"xi-api-key": self.api_key},
                    data={"text": text},
                    files={"file": (filename, content, content_type)},
                )
        except httpx.HTTPError as exc:
            raise AudioProviderError(
                f"ElevenLabs forced alignment failed ({type(exc).__name__}).",
                category="provider_unavailable",
                retryable=True,
            ) from None
        if response.status_code != 200:
            raise _http_error(self.name, response.status_code, "forced alignment")
        payload = response.json()
        words = payload.get("words", []) if isinstance(payload, dict) else []
        return {
            "engine": "elevenlabs_forced_alignment",
            "granularity": "word",
            "loss": payload.get("loss") if isinstance(payload, dict) else None,
            "word_alignments": [
                {
                    "text": str(item.get("text", "")),
                    "start_seconds": float(item.get("start", 0)),
                    "end_seconds": float(item.get("end", 0)),
                    "confidence_loss": float(item.get("loss", 0)),
                }
                for item in words
                if isinstance(item, dict)
            ],
        }

    async def close(self) -> None:
        return None


class ElevenLabsMusicProvider:
    """Optional music-only adapter using the inspected ElevenLabs music endpoint."""

    name = "elevenlabs_music"
    is_live_provider = True
    capabilities = {"music": True, "instrumental": True, "stems": False, "long_form": False}

    def __init__(self, settings: Settings) -> None:
        self.enabled = (
            settings.audio_elevenlabs_enabled and settings.audio_music_provider == "elevenlabs"
        )
        self.api_key = settings.audio_elevenlabs_api_key.get_secret_value().strip()
        self.base_url = settings.audio_elevenlabs_base_url.rstrip("/")
        self.model_id = settings.audio_elevenlabs_music_model.strip()
        self.timeout_seconds = settings.audio_request_timeout_seconds
        self.max_response_bytes = settings.audio_max_generated_bytes
        self.max_duration_seconds = settings.audio_max_music_duration_seconds
        self.configured = bool(
            self.enabled
            and self.api_key
            and self.model_id
            and _safe_provider_base_url(self.base_url)
        )

    async def generate(self, *, prompt: str, duration_seconds: float) -> GeneratedAudio:
        if not self.configured:
            raise AudioProviderNotConfigured("ElevenLabs music is not configured and selected.")
        if not 5 <= duration_seconds <= self.max_duration_seconds:
            raise ValueError("Music cue duration is outside configured generation limits.")
        _reject_imitation_prompt(prompt)
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, follow_redirects=False
            ) as client:
                response, content = await _read_limited_response(
                    client,
                    "POST",
                    f"{self.base_url}/v1/music",
                    max_bytes=self.max_response_bytes,
                    params={"output_format": "mp3_44100_128"},
                    headers={"xi-api-key": self.api_key, "Content-Type": "application/json"},
                    json={
                        "prompt": prompt,
                        "music_length_ms": round(duration_seconds * 1000),
                        "model_id": self.model_id,
                        "force_instrumental": True,
                    },
                )
        except AudioProviderError:
            raise
        except httpx.HTTPError as exc:
            raise AudioProviderError(
                f"ElevenLabs music request failed ({type(exc).__name__}).",
                category="provider_unavailable",
                retryable=True,
            ) from None
        if response.status_code != 200:
            raise _http_error(self.name, response.status_code, "music generation")
        if not content:
            raise AudioProviderError(
                "ElevenLabs music response was empty.", category="invalid_audio"
            )
        return GeneratedAudio(
            content=content,
            content_type=response.headers.get("content-type", "audio/mpeg").split(";", 1)[0],
            provider=self.name,
            model_id=self.model_id,
            usage={
                "duration_seconds_requested": duration_seconds,
                "reported_usage": "not_returned",
            },
            metadata={"instrumental_requested": True, "output_format": "mp3_44100_128"},
        )

    async def close(self) -> None:
        return None


class ElevenLabsSoundEffectsProvider:
    """Optional sound-effects-only adapter using the inspected sound-generation route."""

    name = "elevenlabs_sfx"
    is_live_provider = True
    capabilities = {"sound_effects": True, "loop_control": True, "duration_control": True}

    def __init__(self, settings: Settings) -> None:
        self.enabled = (
            settings.audio_elevenlabs_enabled and settings.audio_sfx_provider == "elevenlabs"
        )
        self.api_key = settings.audio_elevenlabs_api_key.get_secret_value().strip()
        self.base_url = settings.audio_elevenlabs_base_url.rstrip("/")
        self.model_id = settings.audio_elevenlabs_sfx_model.strip()
        self.timeout_seconds = settings.audio_request_timeout_seconds
        self.max_response_bytes = settings.audio_max_generated_bytes
        self.max_duration_seconds = settings.audio_max_sfx_duration_seconds
        self.configured = bool(
            self.enabled
            and self.api_key
            and self.model_id
            and _safe_provider_base_url(self.base_url)
        )

    async def generate(
        self,
        *,
        prompt: str,
        duration_seconds: float,
        loop: bool = False,
        prompt_influence: float = 0.3,
    ) -> GeneratedAudio:
        if not self.configured:
            raise AudioProviderNotConfigured(
                "ElevenLabs sound effects are not configured and selected."
            )
        if not 0.5 <= duration_seconds <= self.max_duration_seconds:
            raise ValueError("Sound effect duration is outside configured generation limits.")
        if not 0.0 <= prompt_influence <= 1.0:
            raise ValueError("Sound effect prompt influence must be between zero and one.")
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, follow_redirects=False
            ) as client:
                response, content = await _read_limited_response(
                    client,
                    "POST",
                    f"{self.base_url}/v1/sound-generation",
                    max_bytes=self.max_response_bytes,
                    params={"output_format": "mp3_44100_128"},
                    headers={"xi-api-key": self.api_key, "Content-Type": "application/json"},
                    json={
                        "text": prompt,
                        "loop": loop,
                        "duration_seconds": duration_seconds,
                        "prompt_influence": prompt_influence,
                        "model_id": self.model_id,
                    },
                )
        except AudioProviderError:
            raise
        except httpx.HTTPError as exc:
            raise AudioProviderError(
                f"ElevenLabs sound effect request failed ({type(exc).__name__}).",
                category="provider_unavailable",
                retryable=True,
            ) from None
        if response.status_code != 200:
            raise _http_error(self.name, response.status_code, "sound generation")
        if not content:
            raise AudioProviderError(
                "ElevenLabs sound effect response was empty.", category="invalid_audio"
            )
        return GeneratedAudio(
            content=content,
            content_type=response.headers.get("content-type", "audio/mpeg").split(";", 1)[0],
            provider=self.name,
            model_id=self.model_id,
            usage={
                "duration_seconds_requested": duration_seconds,
                "reported_usage": "not_returned",
            },
            metadata={"loop_requested": loop, "prompt_influence": prompt_influence},
        )

    async def close(self) -> None:
        return None


class KokoroLocalTTSProvider:
    """Local Kokoro ONNX adapter requiring operator-supplied, rights-reviewed model files."""

    name = "kokoro"
    is_live_provider = False
    capabilities = {
        "tts": True,
        "long_form_speech": False,
        "voice_selection": True,
        "voice_cloning": False,
        "pronunciation_dictionary": False,
        "streaming": False,
        "timestamps": False,
        "music": False,
        "sound_effects": False,
        "wav_output": True,
        "mp3_output": False,
        "voice_consistency_controls": True,
    }

    def __init__(self, settings: Settings) -> None:
        self.model_path = Path(settings.audio_kokoro_model_path).expanduser()
        self.voices_path = Path(settings.audio_kokoro_voices_path).expanduser()
        self.voice_ids = [
            item.strip() for item in settings.audio_kokoro_voice_ids.split(",") if item.strip()
        ]
        self.license_reviewed = settings.audio_kokoro_license_reviewed
        self.model_id = "user-provisioned-kokoro-onnx"
        self.configured = bool(
            settings.audio_local_tts_provider == "kokoro"
            and self.model_path.is_file()
            and self.voices_path.is_file()
            and self.voice_ids
            and self.license_reviewed
            and importlib.util.find_spec("kokoro_onnx") is not None
        )
        self._engine: Any | None = None
        self._lock = threading.Lock()

    async def list_voices(self, *, language: str = "en") -> list[dict[str, Any]]:
        return [
            {
                "provider": self.name,
                "voice_id": voice,
                "name": voice,
                "language": language,
                "accent": "model metadata must be reviewed by the operator",
                "metadata_source": "operator-supplied Kokoro voice ID list",
                "preview_available": self.configured,
            }
            for voice in self.voice_ids
        ]

    async def synthesize(
        self,
        *,
        text: str,
        voice_id: str,
        model_id: str,
        language: str,
        parameters: dict[str, Any],
        instructions: str = "",
        include_timestamps: bool = False,
    ) -> GeneratedAudio:
        del instructions, include_timestamps
        if not self.configured:
            raise AudioProviderNotConfigured(
                "Kokoro requires kokoro-onnx, operator-supplied model and voice files, "
                "a voice ID, and explicit rights review."
            )
        if voice_id not in self.voice_ids:
            raise ValueError("The selected Kokoro voice ID is not in the configured voice list.")
        lang = language.split("-", 1)[0].casefold()
        if lang not in {"en", "ja", "zh", "es", "fr", "hi", "it", "pt"}:
            raise ValueError("Kokoro language support must be confirmed for the installed model.")
        speed = float(parameters.get("speed", 1.0))
        if not math.isfinite(speed) or not 0.5 <= speed <= 2.0:
            raise ValueError("Kokoro speed must be between 0.5 and 2.0.")
        content, sample_rate = await asyncio.to_thread(
            self._render_wav, text, voice_id, speed, lang
        )
        return GeneratedAudio(
            content=content,
            content_type="audio/wav",
            provider=self.name,
            model_id=model_id.strip() or self.model_id,
            usage={"characters": len(text), "reported_usage": "local_inference"},
            metadata={
                "voice_id": voice_id,
                "sample_rate": sample_rate,
                "operator_supplied_weights": True,
            },
        )

    def _render_wav(
        self, text: str, voice_id: str, speed: float, language: str
    ) -> tuple[bytes, int]:
        with self._lock:
            if self._engine is None:
                try:
                    from kokoro_onnx import Kokoro
                except ImportError:
                    raise AudioProviderNotConfigured(
                        "Install the optional kokoro-onnx package."
                    ) from None
                self._engine = Kokoro(str(self.model_path), str(self.voices_path))
            samples, sample_rate = self._engine.create(
                text, voice=voice_id, speed=speed, lang=language
            )
        frames = bytearray()
        for sample in samples:
            value = max(-1.0, min(1.0, float(sample)))
            frames.extend(struct.pack("<h", round(value * 32767)))
        target = io.BytesIO()
        with wave.open(target, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(int(sample_rate))
            output.writeframes(bytes(frames))
        return target.getvalue(), int(sample_rate)

    async def close(self) -> None:
        self._engine = None


def _reject_imitation_prompt(prompt: str) -> None:
    patterns = (
        r"\bin the style of\b",
        r"\bsound(?:s)? like\b",
        r"\bcopy (?:the )?(?:music|score|sound|theme) of\b",
        r"\bimitat(?:e|ing|ion)\b.{0,60}\b(?:composer|artist|score|soundtrack)\b",
    )
    if any(re.search(pattern, prompt, re.IGNORECASE) for pattern in patterns):
        raise ValueError(
            "Music prompts may not request imitation of a named artist or existing score."
        )


def build_audio_providers(settings: Settings) -> dict[str, Any]:
    """Build selected providers with separate credential gates per capability."""
    selected = {settings.audio_primary_tts_provider, settings.audio_secondary_tts_provider}
    providers: dict[str, Any] = {}
    if "openai" in selected and settings.audio_openai_tts_enabled:
        providers["openai"] = OpenAITTSProvider(settings)
    if "elevenlabs" in selected and settings.audio_elevenlabs_enabled:
        providers["elevenlabs"] = ElevenLabsTTSProvider(settings)
    if "kokoro" in selected and settings.audio_local_tts_provider == "kokoro":
        providers["kokoro"] = KokoroLocalTTSProvider(settings)
    if settings.audio_music_provider == "elevenlabs":
        providers["elevenlabs_music"] = ElevenLabsMusicProvider(settings)
    if settings.audio_sfx_provider == "elevenlabs":
        providers["elevenlabs_sfx"] = ElevenLabsSoundEffectsProvider(settings)
    return providers
