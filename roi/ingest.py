"""Read channel exports and validate their cumulative observations."""

import csv
import json
import math
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from .model import Snapshot


class InputError(ValueError):
    """An input file does not satisfy the export schema."""


@dataclass(frozen=True)
class ChannelAdapter:
    id_column: str
    format: str
    counts: tuple[str, ...]
    amounts: tuple[str, ...] = ()
    percentages: tuple[str, ...] = ()
    has_search_terms: bool = False

    @property
    def required_columns(self) -> tuple[str, ...]:
        columns = (self.id_column, *self.counts, *self.amounts, *self.percentages)
        return columns + ("search_terms",) if self.has_search_terms else columns


BLOG = ChannelAdapter(
    "post_id", "글", ("views",), ("avg_dwell_seconds",), ("scroll_pct",), True
)
ADAPTERS = {
    "blog_naver": BLOG,
    "blog_tistory": BLOG,
    "blog_velog": BLOG,
    "blog_medium": BLOG,
    "youtube": ChannelAdapter(
        "video_id", "영상", ("views", "subscribers_gained"), ("watch_hours",), ("ctr_pct",)
    ),
    "x": ChannelAdapter(
        "tweet_id", "짧은 글", ("impressions", "likes", "reposts", "profile_clicks")
    ),
    "github": ChannelAdapter(
        "repo_id", "코드", ("views", "clones", "stars", "issue_reactions", "pr_reactions")
    ),
}
COMMON = ("channel", "title", "published_at", "observed_at", "tags")


def _require(columns, required):
    missing = [key for key in required if key not in columns]
    if missing:
        raise InputError("필수 필드 누락: " + ", ".join(missing))


def _records(path: Path) -> Iterator[tuple[str, dict]]:
    """Yield each record together with a location meaningful to its author."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".json":
            try:
                rows = json.load(stream)
            except json.JSONDecodeError as exc:
                raise InputError(f"{path}:{exc.lineno}:{exc.colno}: JSON 형식 오류") from exc
            if not isinstance(rows, list):
                raise InputError(f"{path}: 최상위 JSON 값은 배열이어야 합니다")
            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise InputError(f"{path}[{index}]: 레코드는 객체여야 합니다")
                yield f"{path}[{index}]", row
            return

        reader = csv.DictReader(stream, strict=True)
        try:
            header = reader.fieldnames or []
            try:
                _require(header, COMMON)
            except InputError as exc:
                raise InputError(f"{path}:1: {exc}") from exc
            if "" in header or len(header) != len(set(header)):
                raise InputError(f"{path}:1: 헤더 이름이 비어 있거나 중복됨")
            have_rows = False
            for row in reader:
                have_rows = True
                if None in row or None in row.values():
                    raise InputError(f"{path}:{reader.line_num}: 헤더와 열 개수가 다릅니다")
                yield f"{path}:{reader.line_num}", row
            if not have_rows:
                schemas = {a for a in ADAPTERS.values() if a.id_column in header}
                if not schemas:
                    raise InputError(f"{path}:1: 헤더에 채널별 콘텐츠 ID 열이 필요합니다")
                for adapter in sorted(schemas, key=lambda a: a.id_column):
                    try:
                        _require(header, adapter.required_columns)
                    except InputError as exc:
                        raise InputError(f"{path}:1: {exc}") from exc
        except csv.Error as exc:
            raise InputError(f"{path}:{reader.line_num}: CSV 형식 오류: {exc}") from exc


def _string(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{field}: 비어 있지 않은 문자열이 필요합니다")
    return value.strip()


def _day(value, field: str) -> date:
    value = _string(value, field)
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return day
    except ValueError:
        pass
    raise InputError(f"{field}: YYYY-MM-DD 날짜가 필요합니다")


def _strings(value, field: str, is_csv: bool) -> tuple[str, ...]:
    if is_csv:
        value = value.split("|") if value.strip() else []
    if not isinstance(value, list):
        raise InputError(f"{field}: 문자열 배열이 필요합니다")
    return tuple(dict.fromkeys(_string(item, field) for item in value))


def _count(value, field: str, is_csv: bool) -> int:
    if is_csv and isinstance(value, str):
        token = value.strip()
        if token.isascii() and token.isdecimal():
            try:
                value = int(token)
            except ValueError as exc:
                raise InputError(f"{field}: 정수 범위를 확인해 주세요") from exc
    if type(value) is not int or value < 0:
        raise InputError(f"{field}: 0 이상의 정수가 필요합니다")
    return value


def _amount(value, field: str, is_csv: bool) -> float:
    if not is_csv and type(value) not in (int, float):
        raise InputError(f"{field}: 숫자가 필요합니다")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InputError(f"{field}: 숫자가 필요합니다") from exc
    if not math.isfinite(result) or result < 0:
        raise InputError(f"{field}: 0 이상의 유한한 숫자가 필요합니다")
    return result


def _referrals(value, is_csv: bool) -> dict[str, int]:
    if value is None or (is_csv and not value.strip()):
        return {}
    if is_csv:
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise InputError("referrals: JSON 객체가 필요합니다") from exc
    if not isinstance(value, dict):
        raise InputError("referrals: 출발 콘텐츠별 유입 수를 담은 객체가 필요합니다")
    result = {}
    for source, count in value.items():
        channel, _, content_id = source.partition("/")
        if channel not in ADAPTERS or not content_id.strip() or content_id.strip() != content_id:
            raise InputError(f"referrals: 출발 콘텐츠 키 오류 ({source})")
        result[source] = _count(count, f"referrals[{source}]", is_csv=False)
    return result


def _normalize(row: dict, is_csv: bool) -> Snapshot:
    _require(row, COMMON)
    channel = _string(row["channel"], "channel")
    if channel not in ADAPTERS:
        raise InputError(f"channel: 지원하지 않는 채널 ({channel})")
    adapter = ADAPTERS[channel]
    _require(row, adapter.required_columns)
    metrics = {key: _count(row[key], key, is_csv) for key in adapter.counts}
    for key in adapter.amounts + adapter.percentages:
        metrics[key] = _amount(row[key], key, is_csv)
        if key in adapter.percentages and metrics[key] > 100:
            raise InputError(f"{key}: 백분율은 0~100이어야 합니다")

    search_terms = ()
    if adapter.has_search_terms:
        search_terms = _strings(row["search_terms"], "search_terms", is_csv)
    tags = _strings(row["tags"], "tags", is_csv)
    if not tags:
        raise InputError("tags: 1개 이상의 주제 태그가 필요합니다")
    hours = row.get("hours")
    if hours is None or (is_csv and not hours.strip()):
        hours = None
    else:
        hours = _amount(hours, "hours", is_csv)
        if hours == 0:
            raise InputError("hours: 수동 입력 시간은 0보다 커야 합니다")
    published = _day(row["published_at"], "published_at")
    observed = _day(row["observed_at"], "observed_at")
    if observed < published:
        raise InputError("observed_at: 발행일보다 앞설 수 없습니다")
    return Snapshot(
        channel=channel, content_id=_string(row[adapter.id_column], adapter.id_column),
        title=_string(row["title"], "title"), published=published, observed=observed,
        tags=tags, format=adapter.format, metrics=metrics, search_terms=search_terms,
        hours=hours, referrals=_referrals(row.get("referrals"), is_csv),
    )


def load_snapshots(input_dir: Path) -> list[Snapshot]:
    """Load all CSV/JSON files directly inside input_dir as one validated dataset."""
    directory = Path(input_dir)
    if not directory.is_dir():
        raise InputError(f"{directory}: 입력 디렉터리를 찾을 수 없습니다")
    observations = {}
    first = {}
    hours = {}
    path = directory
    try:
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.suffix.lower() not in (".csv", ".json"):
                continue
            for location, row in _records(path):
                try:
                    snapshot = _normalize(row, path.suffix.lower() == ".csv")
                except InputError as exc:
                    raise InputError(f"{location}: {exc}") from exc
                key = (snapshot.channel, snapshot.content_id)
                observation_key = (*key, snapshot.observed)
                if observation_key in observations:
                    raise InputError(f"{location}: 동일 콘텐츠·관측일 중복 ({observation_key})")
                previous = first.setdefault(key, snapshot)
                if (previous.published != snapshot.published or previous.title != snapshot.title
                        or set(previous.tags) != set(snapshot.tags)):
                    raise InputError(f"{location}: 동일 콘텐츠의 발행일·제목·태그가 다릅니다 ({key})")
                if snapshot.hours is not None and hours.setdefault(key, snapshot.hours) != snapshot.hours:
                    raise InputError(f"{location}: 동일 콘텐츠의 hours 값이 다릅니다 ({key})")
                observations[observation_key] = snapshot
    except (OSError, UnicodeError) as exc:
        raise InputError(f"{getattr(exc, 'filename', None) or path}: 입력 파일 읽기 실패 ({exc})") from exc

    return [
        replace(observations[key], hours=hours.get(key[:2]))
        for key in sorted(observations)
    ]
