from datetime import date, timedelta

import pytest

from roi.model import Snapshot
from roi.performance import analyze, reaction_points


def blog(content_id, published, age, views, dwell=60, tags=("개발",), hours=None):
    return Snapshot(
        channel="blog_naver", content_id=content_id, title=content_id, published=published,
        observed=published + timedelta(days=age), tags=tags, format="글",
        metrics={"views": views, "avg_dwell_seconds": dwell, "scroll_pct": 50},
        hours=hours, search_terms=("분석 도구",),
    )


def test_latest_scores_contribution_groups_and_hourly_efficiency():
    first = date(2026, 1, 1)
    snapshots = [
        blog("a", first, 7, 100, 60, hours=1),
        blog("a", first, 1, 20, 45, hours=1),
        blog("b", first, 7, 300, 120, tags=("개발", "분석")),
        Snapshot(
            channel="x", content_id="a", title="글타래", published=first,
            observed=first + timedelta(days=7), tags=("분석",), format="짧은 글",
            metrics={"impressions": 2000, "likes": 30, "reposts": 8, "profile_clicks": 2},
        ),
    ]
    data = analyze(snapshots)
    assert (data["snapshot_count"], data["content_count"], data["as_of"]) == (4, 3, "2026-01-08")
    assert data["total_points"] == 240
    a, b, tweet = data["contents"]
    assert a["metric_z"] == {"views": -1.0, "avg_dwell_seconds": -1.0, "scroll_pct": 0.0}
    assert [row["z_score"] for row in [a, b, tweet]] == pytest.approx([-2/3, 2/3, 0])
    assert [item["content_id"] for item in data["top_content"]] == ["b", "a", "a"]
    assert data["top_content"][0]["metrics"]["views"] == 300
    assert b["share_pct"] == 62.5
    assert b["search_terms"] == ["분석 도구"]
    social, articles = data["channels"]
    assert [social["points_per_hour"], articles["points_per_hour"]] == [80, 50]
    assert articles["share_pct"] == pytest.approx(83.3333333333)
    assert (articles["hours"], articles["manual_count"], articles["estimated_count"]) == (4, 1, 1)
    assert [row["hours_source"] for row in [a, b, tweet]] == ["manual", "estimated", "estimated"]
    assert data["by_tag"][0] == {"tag": "분석", "count": 2, "mean_z": pytest.approx(1/3), "points": 190}
    assert [row["points_z"] for row in [a, b, tweet]] == pytest.approx(
        [-0.6040404497, 1.4094277159, -0.8053872663]
    )
    assert data["by_format"] == [
        {"format": "글", "count": 2, "mean_z": pytest.approx(0.4026936331), "points": 200},
        {"format": "짧은 글", "count": 1, "mean_z": pytest.approx(-0.8053872663), "points": 40},
    ]


def test_exact_milestones_ignore_missing_snapshots_and_immature_content():
    first = date(2026, 1, 1)
    snapshots = [
        blog("a", first, 1, 40), blog("a", first, 7, 100), blog("a", first, 28, 200),
        blog("b", first, 2, 60), blog("b", first, 7, 120),
        blog("c", date(2026, 1, 27), 1, 10),
    ]
    result = analyze(snapshots)
    for channel in (None, "blog_naver"):
        rows = [r for r in result["curves"] if r["channel"] == channel]
        assert [r["day"] for r in rows] == [1, 7, 28]
        assert [r["eligible"] for r in rows] == [3, 2, 2]
        assert [r["observed"] for r in rows] == [2, 2, 1]
        assert [r["mean_points"] for r in rows] == [12.5, 55, 100]
        assert [r["total_points"] for r in rows] == [25, 110, 100]


@pytest.mark.parametrize(
    "channel,format_,metrics,points", [
        ("youtube", "영상", {"views": 120, "watch_hours": 3.5, "ctr_pct": 6.1, "subscribers_gained": 3}, 45),
        ("github", "코드", {"views": 150, "clones": 11, "stars": 5, "issue_reactions": 8, "pr_reactions": 13}, 37),
    ],
)
def test_reaction_points_use_channel_specific_actions(channel, format_, metrics, points):
    first = date(2026, 1, 1)
    assert reaction_points(Snapshot(
        channel=channel, content_id="a", title="분석", published=first,
        observed=first, tags=("분석",), format=format_, metrics=metrics,
    )) == points


def test_single_zero_content_and_unobserved_milestones():
    data = analyze([blog("a", date(2026, 1, 1), 1, 0, 0)])
    single = data["contents"][0]
    assert single["z_score"] == single["points_z"] == single["share_pct"] == 0
    assert data["channels"][0]["points_per_hour"] == 0
    assert data["curves"][0]["mean_points"] == 0
    assert data["curves"][1]["mean_points"] is None
    assert data["curves"][2]["total_points"] is None


def test_empty_analysis():
    data = analyze([])
    assert data["as_of"] is None
    assert data["total_points"] == data["content_count"] == data["snapshot_count"] == 0
    for key in ("contents", "channels", "by_tag", "by_format", "top_content"):
        assert data[key] == []
    assert [r["observed"] for r in data["curves"]] == [0, 0, 0]
