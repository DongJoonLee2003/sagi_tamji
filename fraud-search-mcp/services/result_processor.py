from collections import Counter
from urllib.parse import parse_qsl, urlsplit

from schemas import SearchResult

_TRACKING_PARAMS = {"fbclid", "gclid", "msclkid"}


def _url_key(url: str) -> tuple:
    parts = urlsplit(url)
    query = tuple(
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if not name.lower().startswith("utm_") and name.lower() not in _TRACKING_PARAMS
    )
    return parts.scheme, parts.netloc, parts.path, tuple(sorted(query))


def ranked_results(
    batches: list[list[SearchResult]], max_results_per_platform: int, query: str = ""
) -> tuple[list[SearchResult], int]:
    """Keep the first result for a URL without changing its returned source URL."""
    seen = set()
    unique_batches = []
    for batch in batches:
        unique = []
        for result in batch:
            key = _url_key(str(result.url))
            if key not in seen:
                seen.add(key)
                unique.append(result)
        unique_batches.append(unique)

    # Share each platform's result cap among its sources after choosing the first copy.
    terms = set(query.casefold().split())

    def relevance(row):
        title = (row.title or "").casefold()
        body = (row.content or "").casefold()
        return sum(2 * (term in title) + (term in body) for term in terms)

    candidates = [
        batch[index]
        for index in range(max(map(len, unique_batches), default=0))
        for batch in unique_batches
        if index < len(batch)
    ]
    counts = Counter()
    kept = []
    for row in sorted(candidates, key=relevance, reverse=True):
        if counts[row.platform] < max_results_per_platform:
            counts[row.platform] += 1
            kept.append(row)
    return kept, len(candidates)


def process_results(
    batches: list[list[SearchResult]], max_results_per_platform: int
) -> list[SearchResult]:
    return ranked_results(batches, max_results_per_platform)[0]
