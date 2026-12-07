from datetime import date

from roi.flows import map_flows
from roi.model import Snapshot


def snapshot(channel, content_id, day, *, tags=("로그",), observed=None, referrals=None):
    return Snapshot(
        channel=channel,
        content_id=content_id,
        title=f"제목 {content_id}",
        published=date(2026, 1, day),
        observed=date(2026, 1, observed or day),
        tags=tags,
        format={"youtube": "영상", "github": "코드", "x": "짧은 글"}.get(channel, "글"),
        metrics={},
        referrals=referrals or {},
    )


def test_latest_snapshot_counts_and_measured_path():
    blog = snapshot("blog_naver", "접속", 1, tags=("로그", "분석"))
    early = snapshot("youtube", "분석", 3, tags=("로그", "분석"),
                     observed=4, referrals={"blog_naver/접속": 3, "x/이전": 2})
    late = snapshot("youtube", "분석", 3, tags=("로그", "분석"),
                    observed=10, referrals={"blog_naver/접속": 15})
    repo = snapshot("github", "example/logs", 5, tags=("배포", "분석"),
                    observed=8, referrals={"youtube/분석": 7})

    result = map_flows([late, repo, early, blog])
    assert result["edges"] == [
        {"source": "youtube/분석", "target": "github/example/logs",
         "source_title": "제목 분석", "target_title": "제목 example/logs",
         "tags": ["분석"], "visits": 7},
        {"source": "blog_naver/접속", "target": "youtube/분석",
         "source_title": "제목 접속", "target_title": "제목 분석",
         "tags": ["로그", "분석"], "visits": 15},
    ]
    assert result["paths"] == [
        {"blog": "blog_naver/접속", "youtube": "youtube/분석", "github": "github/example/logs",
         "tags": ["분석"], "blog_to_youtube": 15, "youtube_to_github": 7},
    ]
    assert result["candidates"] == []
    assert result["unresolved"] == []


def test_referral_exclusions_and_link_to_older_content():
    post = snapshot("blog_medium", "기존", 2, observed=9, referrals={
        "x/무관한 글": 8, "blog_medium/같은 채널": 3,
        "x/결측": 2, "x/미래": 1, "x/0건": 0,
    })
    result = map_flows([
        post, snapshot("x", "무관한 글", 7, tags=("다른 태그",)),
        snapshot("blog_medium", "같은 채널", 1), snapshot("x", "미래", 10),
    ])
    assert result["edges"] == [
        {"target": "blog_medium/기존", "source": "x/무관한 글", "visits": 8,
         "source_title": "제목 무관한 글", "target_title": "제목 기존", "tags": []},
    ]
    assert result["unresolved"] == [
        {"source": "blog_medium/같은 채널", "target": "blog_medium/기존",
         "visits": 3, "reason": "동일 채널 내부 유입"},
        {"source": "x/결측", "target": "blog_medium/기존",
         "visits": 2, "reason": "입력에 출발 콘텐츠가 없음"},
        {"source": "x/미래", "target": "blog_medium/기존",
         "visits": 1, "reason": "출발 콘텐츠가 도착 콘텐츠 관측일 이후 발행됨"},
    ]
    assert result["paths"] == []


def test_nearest_topic_candidates_and_tie_breaks_are_input_order_independent():
    tags = ("배포", "자동화")
    rows = [
        snapshot("blog_naver", "old", 1, tags=tags),
        snapshot("blog_medium", "a", 3, tags=tags),
        snapshot("blog_medium", "b", 3, tags=tags),
        snapshot("youtube", "old", 2, tags=tags),
        snapshot("youtube", "b", 6, tags=tags),
        snapshot("youtube", "a", 6, tags=tags, referrals={"blog_medium/a": 5}),
        snapshot("blog_velog", "same-as-video", 6, tags=tags),
        snapshot("youtube", "same-as-repo", 8, tags=tags),
        snapshot("github", "r", 8, tags=tags),
    ]
    result = map_flows(rows)
    assert result["candidates"] == [
        {"blog": "blog_medium/a", "youtube": "youtube/a", "github": "github/r",
         "tags": ["배포", "자동화"]},
    ]
    assert result["paths"] == []
    assert map_flows(list(reversed(rows))) == result


def test_adjacent_evidence_needs_a_tag_common_to_all_three_for_a_path():
    rows = [
        snapshot("blog_velog", "b", 1, tags=("모델",)),
        snapshot("youtube", "v", 2, tags=("모델", "배포"), referrals={"blog_velog/b": 4}),
        snapshot("github", "g", 3, tags=("배포",), referrals={"youtube/v": 3}),
    ]
    result = map_flows(rows)
    assert len(result["edges"]) == 2
    assert result["paths"] == []
    assert result["candidates"] == []


def test_evidenced_same_day_chain_can_be_reported():
    rows = [
        snapshot("blog_tistory", "b", 1),
        snapshot("youtube", "v", 1, referrals={"blog_tistory/b": 4}),
        snapshot("github", "g", 1, referrals={"youtube/v": 3}),
    ]
    result = map_flows(rows)
    assert result["paths"] == [
        {"blog": "blog_tistory/b", "youtube": "youtube/v", "github": "github/g",
         "tags": ["로그"], "blog_to_youtube": 4, "youtube_to_github": 3},
    ]
    assert not result["candidates"]


def test_empty_and_isolated_content():
    empty = {"edges": [], "paths": [], "candidates": [], "unresolved": []}
    assert map_flows([]) == empty
    assert map_flows([snapshot("github", "g", 1)]) == empty
