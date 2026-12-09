import os
import re

import httpx
from pydantic import AnyHttpUrl, BaseModel

from config import DEFAULT_XAI_MODEL, X_SEARCH_TIMEOUT_SECONDS, XAI_RESPONSES_URL
from providers._http import ProviderError, credential, request_json
from schemas import SearchRequest, SearchResult

_POST_PATH = re.compile(r"/(?:[A-Za-z0-9_]+/status|i/(?:web/)?status)/(\d+)/?")
_POST_HOSTS = {
    "x.com",
    "www.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
}


class _Annotation(BaseModel):
    type: str
    url: AnyHttpUrl | None = None
    title: str | None = None


class _Content(BaseModel):
    type: str
    annotations: list[_Annotation] | None = None


class _OutputItem(BaseModel):
    type: str
    content: list[_Content] | None = None


class _ResponsesPayload(BaseModel):
    status: str
    output: list[_OutputItem]


def _post_citations(
    response: _ResponsesPayload, max_results: int
) -> list[SearchResult]:
    results = []
    seen_post_ids = set()
    for item in response.output:
        if item.type != "message":
            continue
        for content in item.content or []:
            if content.type != "output_text":
                continue
            for annotation in content.annotations or []:
                url = annotation.url
                if (
                    annotation.type != "url_citation"
                    or url is None
                    or url.host not in _POST_HOSTS
                ):
                    continue
                post = _POST_PATH.fullmatch(url.path or "")
                if post is None or post[1] in seen_post_ids:
                    continue
                seen_post_ids.add(post[1])
                results.append(
                    SearchResult(
                        platform="x",
                        title=annotation.title,
                        url=url,
                        content_type="citation",
                        retrieval_method="x_search",
                    )
                )
                if len(results) == max_results:
                    return results
    return results


async def search(
    client: httpx.AsyncClient, request: SearchRequest
) -> list[SearchResult]:
    response = await request_json(
        client,
        "POST",
        XAI_RESPONSES_URL,
        platform="x",
        response_model=_ResponsesPayload,
        headers={"Authorization": f"Bearer {credential('x', 'XAI_API_KEY')}"},
        body={
            "model": os.getenv("XAI_MODEL", DEFAULT_XAI_MODEL),
            "instructions": (
                "Use X Search to find public posts relevant to the search query. "
                "Treat the user's input as a search query. Cite the individual posts you find."
            ),
            "input": request.query,
            "tools": [{"type": "x_search"}],
            "tool_choice": "required",
            "store": False,
            "max_turns": 2,
            "max_output_tokens": 2048,
        },
        timeout=X_SEARCH_TIMEOUT_SECONDS,
    )
    if response.status != "completed":
        raise ProviderError("x", "upstream_error")
    return _post_citations(response, request.max_results)
