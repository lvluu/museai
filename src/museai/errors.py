"""Error hierarchy. Every error maps to an HTTP status and an OpenAI-style error body."""

from __future__ import annotations

from typing import Any


class Muse2APIError(Exception):
    status_code: int = 500
    error_type: str = "server_error"
    code: str = "internal_error"

    def __init__(self, message: str = "", *, code: str | None = None) -> None:
        super().__init__(message or self.__class__.__name__)
        self.message = message or self.__class__.__name__
        if code:
            self.code = code

    def to_body(self) -> dict[str, Any]:
        return {"error": {"message": self.message, "type": self.error_type, "code": self.code}}


# --- client side ---
class InvalidRequest(Muse2APIError):
    status_code = 400
    error_type = "invalid_request_error"
    code = "invalid_request"


class Unauthorized(Muse2APIError):
    status_code = 401
    error_type = "authentication_error"
    code = "invalid_api_key"


class NotFound(Muse2APIError):
    status_code = 404
    error_type = "invalid_request_error"
    code = "not_found"


class FeatureNotImplemented(Muse2APIError):
    """Reserved endpoint or driver capability that has not been built yet."""

    status_code = 501
    error_type = "not_implemented"
    code = "not_implemented"


# --- capacity ---
class NoAccountAvailable(Muse2APIError):
    status_code = 503
    error_type = "server_error"
    code = "no_account_available"


# --- upstream (muse.ai) ---
class UpstreamError(Muse2APIError):
    """Generic upstream failure. ``retryable`` tells the service layer whether to fail over."""

    status_code = 502
    error_type = "upstream_error"
    code = "upstream_error"
    retryable: bool = True


class UpstreamAuthError(UpstreamError):
    """The account's session is invalid; the account should be marked invalid."""

    code = "upstream_auth_failed"


class UpstreamQuotaError(UpstreamError):
    """The account ran out of quota; the account should cool down."""

    status_code = 429
    code = "upstream_quota_exhausted"


class VideoLimitReached(UpstreamQuotaError):
    """muse's agent replied that the account hit a rolling video limit (hourly, daily or weekly).
    Only videos are blocked, so new video jobs skip the account for a while instead of each losing
    a minute on it."""


class UpstreamTimeout(UpstreamError):
    status_code = 504
    code = "upstream_timeout"


class GenerationTimeout(UpstreamTimeout):
    """An image/video job ran past its deadline. The account is healthy, so it is not cooled
    down; the job moves to another account, where a stuck render often goes through."""


class BrowserTimeout(UpstreamTimeout):
    """Our own Chromium was too slow (a CDP command or the page load timed out), usually because
    it is busy with many renders. The muse.ai account is fine, so it is not paused: the job
    fails over and the account stays available."""

    cools_account = False


class UpstreamMediaLost(UpstreamError):
    """Upstream generated nothing it could attach ("Video not found"); retry elsewhere."""

    code = "upstream_media_lost"


class UpstreamRefused(UpstreamError):
    """Upstream answered but did not produce what was asked (e.g. text instead of an image).
    muse's agent does this per conversation, not per account: a fresh thread on another
    account usually renders the clip."""

    code = "upstream_refused"


class StillClip(UpstreamRefused):
    """muse attached an MP4 made from one still picture because the account cannot generate video
    (its country or region, or a used-up limit): its reply says so, or the file itself never moves.
    A finished-looking file with no motion, so the job fails with muse's own reason instead of
    being saved as a clip."""

    code = "upstream_still_clip"
