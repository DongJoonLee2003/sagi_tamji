import os


def server_address() -> tuple[str, int]:
    host = os.environ.get("SAFETALK_HOST", "127.0.0.1")
    port = int(os.environ.get("SAFETALK_PORT", "8000"))
    return host, port


# Fixed provider URLs keep credentials scoped to the intended API.
NAVER_SEARCH_BASE_URL = "https://naverapihub.apigw.ntruss.com/search/v1"
XAI_RESPONSES_URL = "https://api.x.ai/v1/responses"
BRAVE_WEB_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"

SEARCH_TIMEOUT_SECONDS = 10.0
X_SEARCH_TIMEOUT_SECONDS = 30.0
DEFAULT_XAI_MODEL = "grok-4.7"
