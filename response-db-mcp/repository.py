import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from schemas import Action, Agency, Evidence, ServiceLink, Source, Summary

DATA = Path(__file__).parent / "data"
WORKBOOK = DATA / "SafeTalk_피해대응_DB_87.xlsx"


def read_rows(sheet, model):
    rows = sheet.iter_rows(min_row=5, min_col=2, values_only=True)
    headers = next(rows, ())
    fields = [name for name in headers if name is not None]
    if len(fields) != len(set(fields)) or set(fields) != set(model.model_fields):
        raise ValueError(f"{sheet.title}: 컬럼 누락 또는 중복 {fields}")
    records = []
    seen = set()
    for number, values in enumerate(rows, 6):
        if all(v is None for v in values):
            continue
        try:
            item = model.model_validate(
                {k: v for k, v in zip(headers, values, strict=True) if k}
            )
        except ValueError as exc:
            raise ValueError(f"{sheet.title} {number}행: {exc}") from exc
        if item in seen:
            raise ValueError(f"{sheet.title} {number}행 중복")
        seen.add(item)
        records.append(item)
    if not records:
        raise ValueError(f"{sheet.title}: 데이터 없음")
    return records


def index(sheet, model, key):
    result = {}
    for item in read_rows(sheet, model):
        identifier = getattr(item, key)
        if identifier in result:
            raise ValueError(f"{sheet.title}: 중복 ID {identifier}")
        result[identifier] = item
    return result


class Repository:
    def __init__(self, path: Path = WORKBOOK, summary_path: Path | None = None):
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            if "Sheet1" not in book.sheetnames:
                raise ValueError("Sheet1 누락")
            self.actions = index(book["actions"], Action, "action_id")
            self.sources = index(book["sources"], Source, "source_id")
            self.agencies = index(book["agencies"], Agency, "service_id")
            self.services = {key: [] for key in self.actions}
            self.evidence = {key: [] for key in self.actions}
            for link in read_rows(book["actions_agencies"], ServiceLink):
                if (
                    link.action_id not in self.actions
                    or link.service_id not in self.agencies
                ):
                    raise ValueError(f"actions_agencies 참조 오류 {link}")
                self.services[link.action_id].append(link.service_id)
            for row in read_rows(book["action_sources"], Evidence):
                if row.action_id not in self.actions or (
                    row.source_id is not None and row.source_id not in self.sources
                ):
                    raise ValueError(
                        f"action_sources 참조 오류 {row.action_id} {row.source_id}"
                    )
                self.evidence[row.action_id].append(row)
        finally:
            book.close()
        self.summary = [
            Summary.model_validate(a.model_dump(include=set(Summary.model_fields)))
            for a in self.actions.values()
        ]
        self.categories = {a.category for a in self.summary}
        output = summary_path or path.with_name("action_summary.json")
        try:
            write_summary(output, self.summary)
        except (OSError, ValueError) as exc:
            logging.getLogger(__name__).warning(
                "요약 JSON 저장 실패 (%s), 메모리 조회 유지: %s",
                type(exc).__name__,
                output,
            )

    def select(self, ids):
        valid, invalid = [], []
        for key in dict.fromkeys(ids):
            if key in self.actions:
                valid.append(key)
            else:
                invalid.append(key)
        return valid, invalid


def write_summary(path, summary):
    if path.suffix.lower() != ".json":
        raise ValueError("요약 경로에는 JSON 파일을 지정하세요")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (
        json.dumps([a.model_dump() for a in summary], ensure_ascii=False, indent=2)
        + "\n"
    ).encode()
    if path.exists() and path.read_bytes() == data:
        return
    with TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        pending.write_bytes(data)
        pending.replace(path)


if __name__ == "__main__":
    print(f"{len(Repository().summary)}개 행동 요약 생성 완료")
