import csv
import json
from datetime import date

import pytest

from roi.ingest import InputError, load_snapshots


BLOG = dict(views=310, avg_dwell_seconds=77.5, scroll_pct=43.2, search_terms=["데이터 분석"])
CHANNELS = [
    ("blog_naver", "post_id", "글", BLOG),
    ("blog_tistory", "post_id", "글", BLOG),
    ("blog_velog", "post_id", "글", BLOG),
    ("blog_medium", "post_id", "글", BLOG),
    ("youtube", "video_id", "영상", dict(views=310, watch_hours=19.5, ctr_pct=5.2, subscribers_gained=9)),
    ("x", "tweet_id", "짧은 글", dict(impressions=310, likes=37, reposts=4, profile_clicks=13)),
    ("github", "repo_id", "코드", dict(views=310, clones=26, stars=3, issue_reactions=5, pr_reactions=1)),
]


def raw(channel="blog_naver", id_column="post_id", metrics=BLOG):
    return {
        "channel": channel, id_column: "item/01", "title": "콘텐츠, 사례",
        "published_at": "2026-06-01", "observed_at": "2026-06-08",
        "tags": ["분석", "쇼핑"], "hours": 1.5, **metrics,
        "referrals": {"github/dev/repo": 23},
    }


def save(path, rows):
    if path.suffix == ".json":
        path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        for row in rows:
            cells = {}
            for key, value in row.items():
                if isinstance(value, list):
                    cells[key] = "|".join(value)
                elif isinstance(value, dict):
                    cells[key] = json.dumps(value)
                else:
                    cells[key] = value
            writer.writerow(cells)


@pytest.mark.parametrize("suffix", ["csv", "json"])
def test_each_adapter_normalizes_mixed_channel_file(tmp_path, suffix):
    save(tmp_path / f"data.{suffix}", [raw(ch, col, m) for ch, col, _, m in CHANNELS])
    snapshots = {item.channel: item for item in load_snapshots(tmp_path)}
    assert len(snapshots) == 7
    for channel, _, expected_format, raw_metrics in CHANNELS:
        item = snapshots[channel]
        assert (item.content_id, item.format, item.title) == ("item/01", expected_format, "콘텐츠, 사례")
        assert (item.published, item.observed) == (date(2026, 6, 1), date(2026, 6, 8))
        assert item.tags == ("분석", "쇼핑")
        assert item.metrics == {k: v for k, v in raw_metrics.items() if k != "search_terms"}
        assert item.search_terms == tuple(raw_metrics.get("search_terms", []))
        assert (item.hours, item.referrals) == (1.5, {"github/dev/repo": 23})


@pytest.mark.parametrize("suffix", ["csv", "json"])
@pytest.mark.parametrize("column", ["channel", "post_id", "scroll_pct", "search_terms"])
def test_missing_column_includes_file_and_column(tmp_path, suffix, column):
    row = raw()
    del row[column]
    save(tmp_path / f"input.{suffix}", [row])
    with pytest.raises(InputError) as exc:
        load_snapshots(tmp_path)
    assert column in str(exc.value) and f"input.{suffix}" in str(exc.value)


@pytest.mark.parametrize(("field", "bad"), [
    ("channel", "기타"), ("post_id", 42), ("tags", "분석"), ("tags", []), ("tags", [None]),
    ("views", -1), ("views", 4.5), ("views", True), ("avg_dwell_seconds", "80"),
    ("scroll_pct", 100.1), ("scroll_pct", float("nan")), ("hours", 0), ("hours", -1),
    ("observed_at", "20260530"), ("observed_at", "2026-05-30"), ("published_at", "2026-02-30"),
    ("referrals", {"이상한채널/id": 4}), ("referrals", {"youtube/": 0}),
    ("referrals", {"youtube/v": "1"}), ("referrals", []),
])
def test_json_type_and_range_validation(tmp_path, field, bad):
    row = raw()
    row[field] = bad
    save(tmp_path / "data.json", [row])
    with pytest.raises(InputError) as exc:
        load_snapshots(tmp_path)
    assert "data.json[0]" in str(exc.value)
    assert field in str(exc.value)


@pytest.mark.parametrize(("field", "bad"), [("views", "2.5"), ("scroll_pct", "68%"),
                                           ("referrals", "youtube/1:2"), ("hours", "3시간")])
def test_invalid_csv_values_have_row_location(tmp_path, field, bad):
    row = raw()
    row[field] = bad
    save(tmp_path / "data.csv", [row])
    with pytest.raises(InputError) as exc:
        load_snapshots(tmp_path)
    assert "data.csv:2:" in str(exc.value)
    assert field in str(exc.value)


def test_csv_header_checked_even_without_rows(tmp_path):
    path = tmp_path / "header.csv"
    path.write_text("channel,title,published_at,observed_at\n", encoding="utf-8")
    with pytest.raises(InputError, match="tags"):
        load_snapshots(tmp_path)
    path.write_text("channel,title,published_at,observed_at,tags,title\n", encoding="utf-8")
    with pytest.raises(InputError, match="중복"):
        load_snapshots(tmp_path)
    fields = list(raw())
    fields.remove("views")
    path.write_text(",".join(fields) + "\n", encoding="utf-8")
    with pytest.raises(InputError, match="views"):
        load_snapshots(tmp_path)
    path.write_text(",".join(raw()) + "\n", encoding="utf-8")
    assert load_snapshots(tmp_path) == []


def test_duplicate_observation_across_files_is_rejected(tmp_path):
    save(tmp_path / "a.csv", [raw()])
    save(tmp_path / "b.json", [raw()])
    with pytest.raises(InputError, match="중복"):
        load_snapshots(tmp_path)


@pytest.mark.parametrize(("field", "bad"), [("title", "새 제목"), ("published_at", "2026-06-02"),
                                          ("tags", ["도구"]), ("hours", 4)])
def test_content_metadata_conflict(tmp_path, field, bad):
    second = dict(raw(), observed_at="2026-06-29")
    second[field] = bad
    save(tmp_path / "a.json", [raw(), second])
    with pytest.raises(InputError, match="동일 콘텐츠"):
        load_snapshots(tmp_path)


def test_optional_fields_and_hours_carried_across_snapshots(tmp_path):
    second = dict(raw(), observed_at="2026-06-29", search_terms=[])
    del second["hours"], second["referrals"]
    save(tmp_path / "late.csv", [second])
    save(tmp_path / "early.json", [raw()])
    first, last = load_snapshots(tmp_path)
    assert last.hours == first.hours == 1.5
    assert last.search_terms == ()
    assert last.referrals == {}


def test_empty_input_and_malformed_json(tmp_path):
    assert load_snapshots(tmp_path) == []
    save(tmp_path / "empty.json", [])
    assert load_snapshots(tmp_path) == []
    (tmp_path / "invalid.json").write_text("{", encoding="utf-8")
    with pytest.raises(InputError, match=r"invalid.json:1:2"):
        load_snapshots(tmp_path)
