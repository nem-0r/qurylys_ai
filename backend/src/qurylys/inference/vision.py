"""Bounded local-only image protocol. No automatic model discovery, download or retries.

This is an opt-in building block, not product job wiring or a Path B experiment.
Image token pricing is intentionally unsupported: hosted vision is refused before I/O.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import json
import math
import struct
from time import monotonic
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from qurylys.inference.base import (
    CallPurpose,
    LedgerWriter,
    LlmCallError,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.openai_compat import OpenAICompatibleLlm, OpenAICompatResponse

VISION_PROTOCOL: Literal["local-vision-1.0.0"] = "local-vision-1.0.0"
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_PIXELS = 4_000_000
MAX_IMAGE_SIDE = 2048
MAX_IMAGES = 2
MAX_TOTAL_IMAGE_BYTES = 6 * 1024 * 1024
MAX_TEXT_CHARS = 16000
MAX_RESPONSE_BYTES = 1024 * 1024


class VisionImage(BaseModel):
    """PNG plus caller-supplied source region in displayed PDF points, NOT located evidence.

    Only bounded PNG headers are accepted. This does not certify image integrity or content;
    the normal producer is our PDF renderer. No URL/path is accepted or fetched.
    """

    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )

    png_base64: str = Field(repr=False, max_length=4 * ((MAX_IMAGE_BYTES + 2) // 3))
    page_no: int = Field(ge=1, strict=True)
    bbox: tuple[float, float, float, float]
    width: int = Field(ge=1, le=MAX_IMAGE_SIDE, strict=True)
    height: int = Field(ge=1, le=MAX_IMAGE_SIDE, strict=True)

    @model_validator(mode="after")
    def bounded_png(self) -> VisionImage:
        x0, y0, x1, y1 = self.bbox
        if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0:
            raise ValueError("invalid displayed PDF region")
        if self.width * self.height > MAX_IMAGE_PIXELS:
            raise ValueError("image pixel limit exceeded")
        try:
            data = base64.b64decode(self.png_base64, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("image must be strict base64 PNG") from None
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("image byte limit exceeded")
        if (
            len(data) < 33
            or data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
            or struct.unpack(">II", data[16:24]) != (self.width, self.height)
        ):
            raise ValueError("PNG header dimensions do not match image metadata")
        return self

    @property
    def sha256(self) -> str:
        return hashlib.sha256(base64.b64decode(self.png_base64)).hexdigest()


class VisionRequest(StructuredRequest):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    protocol_version: Literal["local-vision-1.0.0"] = VISION_PROTOCOL
    system: str = Field(max_length=MAX_TEXT_CHARS)
    user: str = Field(max_length=MAX_TEXT_CHARS)
    schema_name: str = Field(default="vision_extraction", min_length=1, max_length=64)
    images: tuple[VisionImage, ...] = Field(min_length=1, max_length=MAX_IMAGES, repr=False)

    @model_validator(mode="after")
    def bounded_payload(self) -> VisionRequest:
        if len(self.system) + len(self.user) + len(json.dumps(self.json_schema)) > MAX_TEXT_CHARS:
            raise ValueError("vision text/schema limit exceeded")
        if sum(len(base64.b64decode(i.png_base64)) for i in self.images) > MAX_TOTAL_IMAGE_BYTES:
            raise ValueError("total image byte limit exceeded")
        return self


def _local_endpoint(base_url: str) -> str:
    try:
        parts = urlsplit(base_url)
        # Numeric loopback only: no DNS resolution, credentials, queries or proxy routing.
        local = ipaddress.ip_address(parts.hostname or "").is_loopback
        _ = parts.port
    except ValueError:
        local = False
    if (
        not local
        or parts.scheme not in ("http", "https")
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise LlmCallError("vision requires an explicit numeric loopback http(s) endpoint")
    return base_url.rstrip("/")


def _validate_config(config: ModelConfig) -> None:
    if config.provider not in ("ollama", "openai_compatible"):
        raise LlmCallError("vision requires an explicit local compatible provider")
    if (
        not math.isfinite(config.timeout_s)
        or not 0 < config.timeout_s <= 120
        or not math.isfinite(config.temperature)
        or not 0 <= config.temperature <= 2
        or not math.isfinite(config.top_p)
        or not 0 < config.top_p <= 1
        or not 1 <= config.max_output_tokens <= 4096
    ):
        raise LlmCallError("vision generation parameters exceed finite resource limits")
    if set(config.extra) - {"response_mode", "context_tokens"}:
        raise LlmCallError("unsupported vision extra parameters")
    if config.extra.get("response_mode", "json_schema") not in ("json_schema", "json_object"):
        raise LlmCallError("unsupported vision response mode")
    window = config.extra.get("context_tokens")
    if window is not None and (
        isinstance(window, bool) or not isinstance(window, int) or not 1 <= window <= 32768
    ):
        raise LlmCallError("vision context_tokens must be an integer in 1..32768")


class LocalVisionProvider(OpenAICompatibleLlm):
    """OpenAI-compatible inline PNG content; compatible Ollama vision model required.

    Use build_guarded_vision_provider for application/diagnostic calls. Instantiation does
    not contact the endpoint or load a model. Refusal bodies never enter errors/ledgers.
    """

    def __init__(
        self,
        config: ModelConfig,
        *,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        endpoint = _local_endpoint(base_url)
        _validate_config(config)
        super().__init__(
            config,
            base_url=endpoint,
            is_hosted=False,
            transport=transport,
            trust_env=False,
            allow_schema_fallback=False,
        )

    def complete_structured(self, request: StructuredRequest) -> OpenAICompatResponse:
        try:
            return super().complete_structured(request)
        except LlmCallError:
            raise  # Existing classifications contain no provider response bodies.
        except Exception:
            # Provider metadata validation errors can contain the complete rejected
            # input. BudgetGuard records unexpected exception text: sanitize here,
            # before that boundary, including errors raised after an HTTP200 response.
            raise LlmCallError("local vision invocation failed", possibly_billed=True) from None

    def _body(self, request: StructuredRequest, mode: str) -> dict[str, Any]:
        _validate_config(self.config)
        if not isinstance(request, VisionRequest):
            raise LlmCallError("vision requires a versioned image request")
        # Revalidate at the I/O boundary, including copies built via Pydantic model_copy.
        try:
            checked = VisionRequest.model_validate(request.model_dump())
        except (ValidationError, ValueError, TypeError):
            raise LlmCallError("invalid bounded vision request") from None
        body = super()._body(checked, mode)
        content: list[dict[str, Any]] = [{"type": "text", "text": checked.user}]
        for image in checked.images:
            content.append(
                {
                    "type": "text",
                    "text": f"Source page {image.page_no}; displayed PDF region {image.bbox}.",
                }
            )
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64," + image.png_base64},
                }
            )
        body["messages"][1]["content"] = content
        return body

    def _send(self, body: dict[str, Any]) -> httpx.Response:
        # max_tokens is a generation request, not a transport memory bound. Refuse
        # compression before HTTPX's decoder can expand an untrusted response chunk.
        headers = {**self._headers(), "Accept-Encoding": "identity"}
        deadline = monotonic() + self.config.timeout_s

        def check_elapsed() -> None:
            # HTTPX read timeout resets for each network operation. Also stop a
            # trickling peer at the next observable boundary; do not accept a late
            # complete answer. This cannot preempt an active socket/system call.
            if monotonic() >= deadline:
                raise LlmCallError("vision response elapsed budget exceeded", possibly_billed=True)

        with self._client.stream(
            "POST", f"{self._base_url}/chat/completions", json=body, headers=headers
        ) as response:
            check_elapsed()
            encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
            if encoding != "identity":
                raise LlmCallError("unsupported vision response encoding", possibly_billed=True)
            length = response.headers.get("Content-Length")
            if length is not None:
                # Validate without int() on arbitrarily many server-supplied digits.
                length = length.strip()
                if not length or not length.isascii() or not length.isdecimal():
                    raise LlmCallError("invalid vision response length", possibly_billed=True)
                significant = length.lstrip("0") or "0"
                if len(significant) > len(str(MAX_RESPONSE_BYTES)) or (
                    int(significant) > MAX_RESPONSE_BYTES
                ):
                    raise LlmCallError("vision response byte limit exceeded", possibly_billed=True)
            content = bytearray()
            # Inspect every received chunk, including when a small Content-Length lies
            # or is absent. No text/JSON decoding or fallback before the bounded read.
            for chunk in response.iter_bytes():
                check_elapsed()
                if len(chunk) > MAX_RESPONSE_BYTES - len(content):
                    raise LlmCallError("vision response byte limit exceeded", possibly_billed=True)
                content.extend(chunk)
            check_elapsed()
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                content=bytes(content),
                request=response.request,
            )

    @staticmethod
    def _raise_for_status(resp: httpx.Response, *, hosted: bool = True) -> None:
        # Even a local error can echo a document/image. Keep classifications, drop bodies.
        if resp.is_redirect:
            raise LlmCallError("vision endpoint redirect refused")
        OpenAICompatibleLlm._raise_for_status(resp, hosted=True)

    def close(self) -> None:
        self._client.close()


class VisionGuard(BudgetGuard):
    """Explicit lifetime for the owned local HTTP connection pool."""

    def close(self) -> None:
        assert isinstance(self._inner, LocalVisionProvider)
        self._inner.close()


def build_guarded_vision_provider(
    config: ModelConfig,
    ledger: LedgerWriter,
    *,
    base_url: str,
    project_id: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> VisionGuard:
    """Same extraction-purpose ledger as text; hosted calls unconditionally disabled.

    The caller owns provider lifetime; use guard.close() after the diagnostic/work unit.
    Image billing cannot accidentally reuse text-only token estimates.
    """
    return VisionGuard(
        LocalVisionProvider(config, base_url=base_url, transport=transport),
        ledger,
        hosted_enabled=False,
        budget_usd=0,
        purpose=CallPurpose.EXTRACTION,
        project_id=project_id,
    )
