"""Shared exact-origin, cookie and CSRF boundary for the browser API."""

from fastapi import Request

from bingo_studio.web.api_errors import ApiError, ErrorCode
from bingo_studio.web.auth_security import AuthHttpSettings, CsrfProtection


class BrowserSecurity:
    def __init__(self, settings: AuthHttpSettings) -> None:
        self.settings = settings
        self.csrf = CsrfProtection()

    def token(self, request: Request) -> str | None:
        return request.cookies.get(self.settings.session_cookie)

    def check_target(self, request: Request) -> None:
        hosts = request.headers.getlist("host")
        if len(hosts) != 1 or f"{request.url.scheme}://{hosts[0]}" != self.settings.origin:
            raise ApiError(ErrorCode.ORIGIN_DENIED)

    def guard(self, request: Request) -> None:
        self.check_target(request)
        proofs = request.headers.getlist("x-csrf-token")
        if (
            request.headers.getlist("origin") != [self.settings.origin]
            or len(proofs) != 1
            or not self.csrf.verify(
                request.cookies.get(self.settings.csrf_cookie), self.token(request), proofs[0]
            )
        ):
            raise ApiError(ErrorCode.CSRF_FAILED)


async def read_json_body(request: Request, limit: int) -> bytes:
    """Bound actual ASGI chunks, not just Content-Length; reject ambiguous headers."""
    media = request.headers.getlist("content-type")
    encoding = request.headers.getlist("content-encoding")
    if (
        len(media) != 1
        or media[0].split(";", 1)[0].strip().lower() != "application/json"
        or encoding not in ([], ["identity"])
    ):
        raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE)
    sizes = request.headers.getlist("content-length")
    if len(sizes) > 1:
        raise ApiError(ErrorCode.INVALID_REQUEST)
    if sizes:
        size = sizes[0]
        if not size.isascii() or not size.isdecimal() or len(size) > 10:
            raise ApiError(ErrorCode.INVALID_REQUEST)
        if int(size) > limit:
            raise ApiError(ErrorCode.REQUEST_TOO_LARGE)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise ApiError(ErrorCode.REQUEST_TOO_LARGE)
        body.extend(chunk)
    if sizes and len(body) != int(sizes[0]):
        raise ApiError(ErrorCode.INVALID_REQUEST)
    return bytes(body)
