"""Rank observed topic/format pairs using relative performance and recent change."""

from collections import defaultdict
from datetime import date
from math import fsum
from statistics import fmean


WINDOW_DAYS = 28
TREND_FACTOR = 0.5
PUBLISH_ACTIONS = {
    "글": "활용 과정을 단계별 글로 발행하고 7일 뒤 조회 수와 스크롤 도달률을 기록하세요.",
    "영상": "핵심 과정을 시연하는 영상을 발행하고 7일 뒤 시청시간과 구독 전환을 기록하세요.",
    "짧은 글": "핵심 팁과 예시 하나를 짧은 글로 발행하고 7일 뒤 리포스트와 프로필 클릭을 기록하세요.",
    "코드": "실행 예제와 사용법을 저장소에 공개하고 7일 뒤 클론과 스타를 기록하세요.",
}


def _candidate(topic: str, content_format: str, observations: list) -> dict:
    # Shifting all ages by the same value preserves their weight ratios. This
    # also keeps the newest weight at 1 for groups with only very old data.
    newest_age = min(age for age, _ in observations)
    weights = [2.0 ** (-(age - newest_age) / WINDOW_DAYS) for age, _ in observations]
    expected = fsum(
        weight * content["z_score"]
        for weight, (_, content) in zip(weights, observations)
    ) / fsum(weights)
    recent = [content["z_score"] for age, content in observations if age < WINDOW_DAYS]
    previous = [
        content["z_score"] for age, content in observations
        if WINDOW_DAYS <= age < 2 * WINDOW_DAYS
    ]
    recent_mean = fmean(recent) if recent else None
    previous_mean = fmean(previous) if previous else None
    trend = None
    if recent_mean is not None and previous_mean is not None:
        trend = recent_mean - previous_mean
    _, example = min(
        observations,
        key=lambda item: (-item[1]["z_score"], item[0], item[1]["channel"], item[1]["content_id"]),
    )
    return {
        "topic": topic,
        "format": content_format,
        "score": expected + TREND_FACTOR * (trend or 0.0),
        "expected_z": expected,
        "trend_z": trend,
        "sample_count": len(observations),
        "recent_count": len(recent),
        "previous_count": len(previous),
        "recent_mean_z": recent_mean,
        "previous_mean_z": previous_mean,
        "evidence": {key: example[key] for key in (
            "channel", "content_id", "title", "published", "z_score", "metrics"
        )},
    }


def prioritize(contents: list[dict]) -> dict:
    """Use one latest observation per content, as supplied by performance.analyze."""
    ranked = []
    plan = []
    as_of = max((date.fromisoformat(c["published"]) for c in contents), default=None)
    if as_of is not None:
        groups = defaultdict(list)
        for content in contents:
            age = (as_of - date.fromisoformat(content["published"])).days
            for topic in set(content["tags"]):
                groups[topic, content["format"]].append((age, content))

        candidates = [_candidate(*pair, records) for pair, records in groups.items()]
        candidates.sort(key=lambda c: (-c["score"], -c["sample_count"], c["topic"], c["format"]))
        for rank, candidate in enumerate(candidates[:10], start=1):
            ranked.append({"rank": rank, **candidate})
            if rank <= 3:
                topic = candidate["topic"]
                content_format = candidate["format"]
                plan.append({
                    "rank": rank,
                    "topic": topic,
                    "format": content_format,
                    "channel": candidate["evidence"]["channel"],
                    "score": candidate["score"],
                    "action": f"‘{topic}’ {PUBLISH_ACTIONS[content_format]}",
                })
    return {
        "schema_version": 1,
        "as_of": as_of.isoformat() if as_of else None,
        "ranked": ranked,
        "weekly_plan": plan,
    }
