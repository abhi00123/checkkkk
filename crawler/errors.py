"""Exception types used across the crawler."""
from __future__ import annotations


class CrawlerError(Exception):
    """Base class for crawler errors."""


class NavigationError(CrawlerError):
    """A temporary failure loading the results page. Safe to retry."""


class AccessBlockedError(CrawlerError):
    """Google refused the request. Never retried; the run stops."""

    reason = "Access blocked"


class CaptchaDetectedError(AccessBlockedError):
    reason = "CAPTCHA / unusual-traffic page"


class AccessDeniedError(AccessBlockedError):
    reason = "Access denied (HTTP 403/429)"


class UnrecognisedPageError(CrawlerError):
    """The page loaded but is not a recognisable Google results page."""


class ExtractionError(CrawlerError):
    """An ad block was found but could not be parsed."""
