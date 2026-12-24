"""Technische Gemini-Fehler ohne vertrauliche Request- oder Antwortdaten melden."""

import logging

from google.genai.errors import APIError
from pydantic import ValidationError


logger = logging.getLogger("uvicorn.error.studyai.web")

_STATUSES = {
    "INVALID_ARGUMENT", "PERMISSION_DENIED", "UNAUTHENTICATED", "NOT_FOUND",
    "FAILED_PRECONDITION", "RESOURCE_EXHAUSTED", "CANCELLED", "ABORTED",
    "INTERNAL", "UNAVAILABLE", "DEADLINE_EXCEEDED", "UNKNOWN", "UNIMPLEMENTED",
}
_ERROR_TYPES = {
    "APIError", "ClientError", "ServerError", "ValidationError", "TimeoutError",
    "TimeoutException", "ReadTimeout", "WriteTimeout", "ConnectTimeout", "PoolTimeout",
    "ConnectError", "ReadError", "ValueError", "TypeError",
}
_MESSAGES = {
    "bad_request": "Gemini hat die Anfrage abgelehnt.",
    "rate_limit": "Das Anfragelimit von Gemini ist erreicht. Bitte versuche es später erneut.",
    "internal": "Bei Gemini ist ein interner Fehler aufgetreten. Bitte versuche es später erneut.",
    "unavailable": "Gemini ist derzeit nicht verfügbar. Bitte versuche es später erneut.",
    "timeout": "Gemini hat nicht rechtzeitig geantwortet. Bitte versuche es später erneut.",
    "schema_error": "Das Anfrageformat für Gemini konnte nicht verarbeitet werden.",
    "response_validation": "Die Antwort von Gemini hatte ein ungültiges Format.",
}


class GeminiFailure(RuntimeError):
    """Enthält ausschließlich lokal festgelegte, für den Chat geeignete Meldungen."""

    def __init__(self, reason: str):
        self.reason = reason
        self.http_status = 503
        if reason == "timeout":
            self.http_status = 504
        elif reason in {"bad_request", "schema_error", "response_validation"}:
            self.http_status = 502
        super().__init__(_MESSAGES.get(reason, "Die Verbindung zu Gemini ist fehlgeschlagen."))


def generation_failure(stage: str, error: Exception) -> GeminiFailure:
    # APIError.__str__ enthält die vollständigen Providerdetails. Auch das
    # Statusfeld kann Freitext enthalten, deshalb nur bekannte Werte zulassen.
    code = getattr(error, "code", None)
    if not isinstance(code, int) or not 100 <= code <= 599:
        code = getattr(getattr(error, "response", None), "status_code", None)
    http = int(code) if isinstance(code, int) and 100 <= code <= 599 else None
    status = getattr(error, "status", None)
    if not isinstance(status, str) or status not in _STATUSES:
        status = "unknown"

    if isinstance(error, APIError):
        kind = "api_error"
        reason = {
            400: "bad_request", 429: "rate_limit", 500: "internal", 503: "unavailable",
            408: "timeout", 504: "timeout",
        }.get(http, "api_error")
        if status == "DEADLINE_EXCEEDED":
            reason = "timeout"
        elif http is None:
            reason = {
                "RESOURCE_EXHAUSTED": "rate_limit", "UNAVAILABLE": "unavailable",
                "INVALID_ARGUMENT": "bad_request", "INTERNAL": "internal",
            }.get(status, reason)
    elif isinstance(error, TimeoutError) or any(
        cls.__name__ == "TimeoutException" and cls.__module__.split(".")[0] in {"httpx", "httpx2"}
        for cls in type(error).__mro__
    ):
        kind = reason = "timeout"
    elif isinstance(error, ValidationError):
        kind = reason = "schema_error"
    else:
        kind = reason = "sdk_or_transport_error"

    name = type(error).__name__
    logger.debug(
        "chat_web gemini=%s type=%s reason=%s http=%s status=%s error_type=%s",
        stage, kind, reason, http if http is not None else "unknown", status,
        name if name in _ERROR_TYPES else "other",
    )
    return GeminiFailure(reason)
