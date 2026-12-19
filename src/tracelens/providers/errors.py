class UpstreamError(Exception):
    """An upstream call failed.

    Carries the status and the provider's error code, never its message text:
    providers echo request content and key fragments there.
    """

    def __init__(self, provider: str, reason: str, status_code: int | None = None):
        self.provider = provider
        self.reason = reason
        self.status_code = status_code
        status = f" (HTTP {status_code})" if status_code is not None else ""
        super().__init__(f"{provider}: {reason}{status}")
