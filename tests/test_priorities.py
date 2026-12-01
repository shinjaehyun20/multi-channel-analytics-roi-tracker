from datetime import date, timedelta

import pytest

from roi.priorities import prioritize


def content(key, *, age=0, z=0.0, tags=("배포",), fmt="글", channel="blog_velog"):
    return {
        "content_id": key,
        "title": f"{key} 활용 사례",
        "channel": channel,
        "published": (date(2026, 5, 1) - timedelta(days=age)).isoformat(),
        "tags": tags,
        "format": fmt,
        "z_score": z,
        "metrics": {"views": 250},
    }


def test_weighted_expectation_and_recent_change_have_numeric_evidence():
    result = prioritize([
        content("오래된 글", age=56, z=-2.0),
        content("중간 글", age=28, z=1.0),
        content("최근 글", z=3.0),
    ])
    item, = result["ranked"]
    assert result["as_of"] == "2026-05-01"
    assert item["sample_count"] == 3
    # Three relative weights are 1, 1/2, 1/4. Only two pieces enter trend.
    assert item["expected_z"] == pytest.approx(1.7142857142857142)
    assert (item["recent_count"], item["previous_count"]) == (1, 1)
    assert (item["recent_mean_z"], item["previous_mean_z"]) == (3, 1)
    assert item["trend_z"] == 2
    assert item["score"] == pytest.approx(2.7142857142857144)
    assert item["evidence"]["content_id"] == "최근 글"
    assert item["evidence"]["metrics"] == {"views": 250}


def test_recent_and_previous_windows_include_their_last_day():
    result = prioritize([
        content("오늘", z=0), content("최근 마지막", age=27, z=-2),
        content("이전 첫날", age=28, z=1), content("이전 마지막", age=55, z=3),
        content("집계 이전", age=56, z=0),
    ])
    item, = result["ranked"]
    assert (item["recent_count"], item["previous_count"]) == (2, 2)
    assert (item["recent_mean_z"], item["previous_mean_z"]) == (-1, 2)
    assert item["trend_z"] == -3
    assert item["score"] == pytest.approx(item["expected_z"] - 1.5)


def test_top_ten_and_three_actions_follow_rank_and_match_format():
    rows = [
        content(f"문서{i}", z=float(i), tags=(f"주제{i:02}",), fmt="코드", channel="github")
        for i in range(12)
    ]
    report = prioritize(rows)
    assert [c["topic"] for c in report["ranked"]] == [f"주제{i:02}" for i in range(11, 1, -1)]
    assert [c["rank"] for c in report["ranked"]] == list(range(1, 11))
    assert [p["rank"] for p in report["weekly_plan"]] == [1, 2, 3]
    for plan, candidate in zip(report["weekly_plan"], report["ranked"]):
        assert (plan["topic"], plan["format"], plan["score"]) == (
            candidate["topic"], "코드", candidate["score"]
        )
        assert plan["channel"] == "github"
        assert plan["topic"] in plan["action"]
        assert "실행 예제" in plan["action"]


def test_ties_and_multi_tag_membership_are_deterministic():
    rows = [
        content("b", age=2, tags=("가", "나", "가")),
        content("c", age=1, tags=("가",)),
        content("a", age=1, tags=("가",)),
        content("d", tags=("다",)),
    ]
    result = prioritize(rows)
    assert result == prioritize(list(reversed(rows)))
    assert [(c["topic"], c["sample_count"]) for c in result["ranked"]] == [
        ("가", 3), ("나", 1), ("다", 1)
    ]
    assert result["ranked"][0]["evidence"]["content_id"] == "a"


def test_old_groups_empty_input_and_single_content():
    assert prioritize([]) == {"schema_version": 1, "as_of": None, "ranked": [], "weekly_plan": []}
    row = content("1", age=45000, z=1.5)
    result = prioritize([row])
    assert len(result["weekly_plan"]) == 1
    item, = result["ranked"]
    assert (item["trend_z"], item["previous_mean_z"]) == (None, None)
    assert item["score"] == 1.5

    # The age gap is large enough to underflow a naive exponential weight.
    result = prioritize([row, content("2", tags=("다른 주제",))])
    old = next(item for item in result["ranked"] if item["topic"] == "배포")
    assert (old["recent_count"], old["previous_count"]) == (0, 0)
    assert (old["expected_z"], old["trend_z"], old["score"]) == (1.5, None, 1.5)
