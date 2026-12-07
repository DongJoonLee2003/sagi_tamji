import os

import httpx
from pydantic import BaseModel, ValidationError

from schemas import Platform, SearchError, SearchErrorCode


class ProviderError(Exception):
    def __init__(
        self, platform: Platform, code: SearchErrorCode, http_status: int | None = None
    ) -> None:
        self.error = SearchError(platform=platform, code=code, http_status=http_status)
        super().__init__(f"{platform}: {code}")


def credential(platform: Platform, name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ProviderError(platform, "missing_credentials")
    return value


async def request_json[ResponseModel: BaseModel](
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    platform: Platform,
    response_model: type[ResponseModel],
    headers: dict[str, str],
    timeout: float,
    params: dict[str, str | int] | None = None,
    body: dict[str, object] | None = None,
) -> ResponseModel:
    try:
        response = await client.request(
            method,
            url,
            headers=headers,
            params=params,
            json=body,
            timeout=timeout,
            follow_redirects=False,
        )
    except httpx.TimeoutException:
        raise ProviderError(platform, "timeout") from None
    except httpx.RequestError:
        raise ProviderError(platform, "network") from None

    status = response.status_code
    if status in (401, 403):
        raise ProviderError(platform, "authentication", status)
    if status == 429:
        raise ProviderError(platform, "rate_limit", status)
    if not response.is_success:
        raise ProviderError(platform, "upstream_error", status)

    try:
        return response_model.model_validate_json(response.content)
    except ValidationError:
        raise ProviderError(platform, "invalid_response") from None
