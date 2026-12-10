from budget import metadata, prefix


def search_output(data, offset=0):
    rows = data.pop("results")
    total = data.pop("total_count") or len(rows)
    data.pop("returned_count")
    reduced = data.pop("truncated")
    for row in rows:
        row.pop("retrieval_method", None)
        for key, limit in (("title", 120), ("content", 320)):
            if len(row.get(key) or "") > limit:
                row[key] = row[key][: limit - 1] + "…"
                reduced = True
    if len(data["query"]) > 200:
        data["query"] = data["query"][:199] + "…"
        reduced = True

    def build(n):
        return dict(
            data, results=rows[:n], result_count=n, **metadata(total, n, reduced)
        )

    return prefix(len(rows), build)
