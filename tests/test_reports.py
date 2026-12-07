"""Exercise the offline reporting command from exported files to its three artifacts."""

import csv
from html import escape
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from roi.cli import generate_report

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "data"
ARTIFACTS = {"summary.md", "dashboard.html", "priorities.json"}
SECTIONS = (
    "다음 발행 우선순위", "채널 기여도와 시간당 효율", "발행 후 반응 곡선",
    "주제와 포맷별 성과", "상위 기여 콘텐츠와 유입검색어", "콘텐츠 간 교차 유입",
)


class Dashboard(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


def run_cli(source, out, *, check=True):
    return subprocess.run(
        [sys.executable, "-m", "roi", "report", "--input", str(source), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=check,
    )


def read_artifacts(out):
    assert {file.name for file in out.iterdir()} == ARTIFACTS
    return {name: (out / name).read_text(encoding="utf-8") for name in ARTIFACTS}


def test_fixture_coverage_and_report_contents(tmp_path):
    exports = sorted(FIXTURES.iterdir())
    assert len(exports) == 6
    observations = []
    for file in exports:
        with file.open(encoding="utf-8-sig", newline="") as stream:
            if file.suffix == ".csv":
                observations.extend(csv.DictReader(stream))
            else:
                assert file.suffix == ".json"
                observations.extend(json.load(stream))
    content_keys = set()
    for row in observations:
        key = next(row[k] for k in ("post_id", "video_id", "tweet_id", "repo_id") if row.get(k))
        content_keys.add((row["channel"], key))
    assert len(content_keys) >= 30
    assert {channel for channel, _ in content_keys} == {
        "blog_naver", "blog_tistory", "blog_velog", "blog_medium", "youtube", "x", "github"
    }

    out = tmp_path / "out"
    run_cli(FIXTURES, out)
    files = read_artifacts(out)
    markdown = files["summary.md"]
    html = files["dashboard.html"]
    assert f"콘텐츠 **{len(content_keys)}**" in markdown
    assert f"관측 기록 **{len(observations)}**" in markdown
    assert "채널 **7**" in markdown
    parsed = Dashboard(html)
    assert ("html", {"lang": "ko"}) in parsed.elements
    assert sum(tag == "section" for tag, _ in parsed.elements) >= len(SECTIONS)
    assert any(tag == "table" for tag, _ in parsed.elements)
    for _, attrs in parsed.elements:
        for attr in ("src", "href"):
            assert not attrs.get(attr, "").startswith(("http:", "https:", "//"))
    for heading in SECTIONS:
        assert f"## {heading}" in markdown
        assert f"<h2>{heading}</h2>" in html
    for report in (markdown, html):
        assert "실행 계획 비교 실습 — JOIN 순서별 소요 시간 (yt-explain)" in report
        assert "조회 5,260회 · 시청시간 512.5시간" in report
        assert "6,244" in report  # 512.5 watch hours × 12 + 94 subscriptions.
        assert "1일 후" in report and "7일 후" in report and "28일 후" in report

    priorities = json.loads(files["priorities.json"])
    assert priorities["schema_version"] == 1
    assert priorities["as_of"] == max(x["published_at"] for x in observations)
    ranked = priorities["ranked"]
    assert [item["rank"] for item in ranked] == list(range(1, 11))
    assert len(priorities["weekly_plan"]) == 3
    for item in ranked:
        assert math.isfinite(item["score"]) and math.isfinite(item["expected_z"])
        assert item["trend_z"] is None or math.isfinite(item["trend_z"])
        assert item["sample_count"] >= item["recent_count"] + item["previous_count"]
        evidence = item["evidence"]
        assert (evidence["channel"], evidence["content_id"]) in content_keys
        assert evidence["metrics"] and evidence["title"]
    for plan, item in zip(priorities["weekly_plan"], ranked):
        for field in ("rank", "topic", "format", "score"):
            assert plan[field] == item[field]
        assert plan["action"] and plan["channel"] == item["evidence"]["channel"]

    run_cli(FIXTURES, out)
    assert read_artifacts(out) == files


def test_empty_inputs_produce_all_reports_and_no_suggestions(tmp_path):
    source, out = tmp_path / "empty", tmp_path / "out"
    source.mkdir()
    run_cli(source, out)
    files = read_artifacts(out)
    assert json.loads(files["priorities.json"]) == {
        "schema_version": 1, "as_of": None, "ranked": [], "weekly_plan": [],
    }
    for name in ("summary.md", "dashboard.html"):
        assert "추천할 주제와 포맷이 없습니다." in files[name]
        assert "이번 주 발행 계획" in files[name]


def test_single_content_keeps_user_labels_as_text(tmp_path):
    source, out = tmp_path / "data", tmp_path / "out"
    source.mkdir()
    title = '도표 <mark data-probe="title">A & B</mark> | 개정'
    topic = "시각화 <probe>"
    raw = {
        "channel": "github", "repo_id": "team/charts", "title": title,
        "published_at": "2026-05-01", "observed_at": "2026-05-08", "tags": [topic],
        "views": 215, "clones": 10, "stars": 7, "issue_reactions": 2, "pr_reactions": 3,
    }
    (source / "github.json").write_text(json.dumps([raw]), encoding="utf-8")
    run_cli(source, out)
    files = read_artifacts(out)
    html = files["dashboard.html"]
    assert escape(title) in html and escape(topic) in html
    assert all(tag not in ("mark", "probe") for tag, _ in Dashboard(html).elements)
    assert "&lt;probe&gt;" in files["summary.md"] and "&#124;" in files["summary.md"]
    priority = json.loads(files["priorities.json"])
    single, = priority["ranked"]
    plan, = priority["weekly_plan"]
    assert single["topic"] == plan["topic"] == topic
    assert single["score"] == plan["score"] == 0
    assert single["trend_z"] is None and single["evidence"]["title"] == title
    assert single["evidence"]["metrics"]["clones"] == 10
    assert "22 (1/1)" in html  # D+7 cumulative GitHub reactions, one of one observed.


def test_invalid_export_preserves_previous_reports(tmp_path):
    source, out = tmp_path / "data", tmp_path / "out"
    source.mkdir()
    run_cli(FIXTURES, out)
    previous = read_artifacts(out)
    (source / "broken.json").write_text('[{"channel":"x"}]', encoding="utf-8")
    result = run_cli(source, out, check=False)
    assert result.returncode != 0
    assert "broken.json" in result.stderr and "누락" in result.stderr
    assert read_artifacts(out) == previous


def test_publication_rolls_back_after_interrupted_replacement(tmp_path, monkeypatch):
    out = tmp_path / "out"
    generate_report(FIXTURES, out)
    previous = read_artifacts(out)
    empty = tmp_path / "empty"
    empty.mkdir()
    original_replace = Path.replace

    def refuse_dashboard(source, destination):
        if source.name == "dashboard.html" and destination.parent == out:
            raise PermissionError("파일 사용 중")
        return original_replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", refuse_dashboard)
        with pytest.raises(PermissionError, match="파일 사용 중"):
            generate_report(empty, out)
    assert read_artifacts(out) == previous
    generate_report(empty, out)
    assert read_artifacts(out)["summary.md"] != previous["summary.md"]


def test_concurrent_writer_keeps_staged_files_intact(tmp_path):
    out = tmp_path / "out"
    staging = out / ".roi-publish"
    staging.mkdir(parents=True)
    (staging / "summary.md").write_text("작성 중", encoding="utf-8")
    result = run_cli(FIXTURES, out, check=False)
    assert result.returncode != 0 and "쓰기 작업" in result.stderr
    assert (staging / "summary.md").read_text(encoding="utf-8") == "작성 중"
    assert not (out / "summary.md").exists()
