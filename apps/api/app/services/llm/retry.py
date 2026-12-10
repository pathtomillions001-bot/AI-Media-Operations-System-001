from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import jsonschema
from pydantic import ValidationError

from app.core.config import ProviderName
from app.services.llm.base import LLMProvider, LLMRequest, LLMResponse
from app.services.llm.errors import ErrorCategory, LLMRouterError, ProviderError
from app.services.llm.registry import ProviderRegistry
from app.services.llm.schema import strict_json_schema

logger = logging.getLogger(__name__)

AttemptRecorder = Callable[..., Awaitable[object]]


class LLMRouter:
    """Bounded provider router. Only transient errors and an unconfigured primary can fail over."""

    def __init__(
        self,
        *,
        registry: ProviderRegistry,
        max_retries: int,
        retry_backoff_seconds: float,
        attempt_recorder: AttemptRecorder | None = None,
    ) -> None:
        self.registry = registry
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.attempt_recorder = attempt_recorder

    async def generate(self, request: LLMRequest) -> LLMResponse:
        primary_name = self.registry.primary_provider
        primary = self.registry.providers[primary_name]
        try:
            return await self._generate_with_retries(
                primary,
                request,
                fallback_used=False,
            )
        except ProviderError as primary_error:
            fallback_name = self.registry.fallback_provider
            can_fail_over = primary_error.retryable or (
                primary_error.category == ErrorCategory.NOT_CONFIGURED
            )
            if (
                not self.registry.fallback_enabled
                or fallback_name is None
                or fallback_name == primary_name
                or not can_fail_over
            ):
                raise LLMRouterError(primary_error) from None

            fallback = self.registry.providers[fallback_name]
            try:
                result = await self._generate_with_retries(
                    fallback,
                    request,
                    fallback_used=True,
                )
            except ProviderError as fallback_error:
                raise LLMRouterError(
                    primary_error,
                    fallback_error,
                    fallback_attempted=True,
                ) from None
            return LLMResponse(
                content=result.content,
                provider=result.provider,
                model=result.model,
                duration_ms=result.duration_ms,
                fallback_used=True,
                request_id=request.request_id,
                structured_output=result.structured_output,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )

    async def _generate_with_retries(
        self,
        provider: LLMProvider,
        request: LLMRequest,
        *,
        fallback_used: bool,
    ) -> LLMResponse:
        for attempt_number in range(self.max_retries + 1):
            started = datetime.now(UTC)
            started_monotonic = time.monotonic()
            try:
                response = await provider.generate(request)
                structured_output = self._validate_structured_response(request, response)
                self.registry.record_success(provider.name)
                duration_ms = max(0.0, (time.monotonic() - started_monotonic) * 1000)
                response = LLMResponse(
                    content=response.content,
                    provider=provider.name,
                    model=provider.model_name,
                    duration_ms=duration_ms,
                    fallback_used=fallback_used,
                    request_id=request.request_id,
                    structured_output=structured_output,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                )
                await self._record_attempt(
                    request=request,
                    provider=provider.name,
                    status="success",
                    fallback_used=fallback_used,
                    duration_ms=response.duration_ms,
                    error_category=None,
                    created_at=started,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                )
                return response
            except ProviderError as provider_error:
                self.registry.record_failure(provider.name, provider_error)
                duration_ms = max(0.0, (time.monotonic() - started_monotonic) * 1000)
                await self._record_attempt(
                    request=request,
                    provider=provider.name,
                    status="failed",
                    fallback_used=fallback_used,
                    duration_ms=duration_ms,
                    error_category=provider_error.category.value,
                    created_at=started,
                )
                if provider_error.retryable and attempt_number < self.max_retries:
                    delay = self.retry_backoff_seconds * (2**attempt_number)
                    if delay:
                        await asyncio.sleep(delay)
                    continue
                raise
            except Exception:
                unknown_error = ProviderError(provider.name, ErrorCategory.UNKNOWN, retryable=False)
                self.registry.record_failure(provider.name, unknown_error)
                duration_ms = max(0.0, (time.monotonic() - started_monotonic) * 1000)
                await self._record_attempt(
                    request=request,
                    provider=provider.name,
                    status="failed",
                    fallback_used=fallback_used,
                    duration_ms=duration_ms,
                    error_category=unknown_error.category.value,
                    created_at=started,
                )
                raise unknown_error from None
        raise ProviderError(provider.name, ErrorCategory.UNKNOWN, retryable=False)

    def _validate_structured_response(self, request: LLMRequest, response: LLMResponse) -> Any:
        if request.response_schema is None:
            return None
        try:
            schema = strict_json_schema(request.response_schema, response.provider)
            jsonschema.validate(json.loads(response.content), schema)
            return request.response_schema.model_validate_json(response.content, strict=True)
        except ProviderError:
            raise
        except jsonschema.SchemaError:
            raise ProviderError(
                response.provider,
                ErrorCategory.UNSUPPORTED_CAPABILITY,
                retryable=False,
            ) from None
        except (
            json.JSONDecodeError,
            jsonschema.ValidationError,
            ValidationError,
            ValueError,
            TypeError,
        ):
            raise ProviderError(
                response.provider,
                ErrorCategory.STRUCTURED_OUTPUT_INVALID,
                retryable=False,
            ) from None

    async def _record_attempt(
        self,
        *,
        request: LLMRequest,
        provider: ProviderName,
        status: str,
        fallback_used: bool,
        duration_ms: float,
        error_category: str | None,
        created_at: datetime,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        if self.attempt_recorder is None:
            return
        try:
            await self.attempt_recorder(
                request_id=request.request_id,
                operation=request.purpose,
                provider=provider,
                model=self.registry.providers[provider].model_name or None,
                status=status,
                fallback_used=fallback_used,
                duration_ms=duration_ms,
                error_category=error_category,
                created_at=created_at,
                completed_at=datetime.now(UTC),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except (
            Exception
        ) as exc:  # persistence failures must not turn a completed generation into fake failure
            logger.warning(
                "ai_request_log_persistence_failed",
                extra={"provider": provider, "exception_type": type(exc).__name__},
            )
