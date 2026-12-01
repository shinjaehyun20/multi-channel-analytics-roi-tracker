"""콘텐츠별 최신 누적 반응과 발행 경과일별 정시 관측치를 집계한다."""

from collections import defaultdict
from datetime import date
from statistics import fmean, pstdev

from .model import Snapshot, latest_snapshots


DEFAULT_HOURS = {"글": 3.0, "영상": 8.0, "짧은 글": 0.5, "코드": 5.0}
MILESTONES = (1, 7, 28)


def reaction_points(snapshot: Snapshot) -> float:
    """가중 반응 지수. 시간·백분율을 원시 횟수와 단순 합산하지 않는다."""
    metrics = snapshot.metrics
    if snapshot.channel.startswith("blog_"):
        return metrics["views"] * (metrics["scroll_pct"] / 100)
    if snapshot.channel == "youtube":
        return 12 * metrics["watch_hours"] + metrics["subscribers_gained"]
    if snapshot.channel == "x":
        return metrics["likes"] + metrics["reposts"] + metrics["profile_clicks"]
    if snapshot.channel == "github":
        return sum(metrics[k] for k in ("clones", "stars", "issue_reactions", "pr_reactions"))
    raise ValueError(f"지원하지 않는 채널: {snapshot.channel}")


def _content_scores(snapshots: list[Snapshot], total_points: float) -> list[dict]:
    """한 채널의 서로 다른 콘텐츠끼리만 지표별 분포를 비교한다."""
    benchmark = {}
    for metric in snapshots[0].metrics:
        values = [s.metrics[metric] for s in snapshots]
        benchmark[metric] = fmean(values), pstdev(values)

    rows = []
    for item in sorted(snapshots, key=lambda s: s.content_id):
        metric_z = {
            key: (item.metrics[key] - mean) / sigma if sigma else 0.0
            for key, (mean, sigma) in benchmark.items()
        }
        points = reaction_points(item)
        manual = item.hours is not None
        rows.append({
            "channel": item.channel,
            "content_id": item.content_id,
            "title": item.title,
            "published": item.published.isoformat(),
            "observed": item.observed.isoformat(),
            "tags": list(item.tags),
            "format": item.format,
            "metrics": dict(item.metrics),
            "metric_z": metric_z,
            "z_score": fmean(metric_z.values()),
            "points": points,
            "share_pct": 100 * (points / total_points) if total_points else 0.0,
            "hours": item.hours if manual else DEFAULT_HOURS[item.format],
            "hours_source": "manual" if manual else "estimated",
            "search_terms": list(item.search_terms),
        })
    return rows


def _channel_result(channel: str, rows: list[dict], total_points: float) -> dict:
    points = sum(row["points"] for row in rows)
    hours = sum(row["hours"] for row in rows)
    manual_count = sum(row["hours_source"] == "manual" for row in rows)
    return {
        "channel": channel, "count": len(rows), "points": points,
        "share_pct": 100 * (points / total_points) if total_points else 0.0,
        "hours": hours, "manual_count": manual_count, "estimated_count": len(rows) - manual_count,
        "points_per_hour": points / hours,
    }


def _group_summary(groups: dict[str, list[dict]], label: str, score: str) -> list[dict]:
    summary = [
        {
            label: key, "count": len(rows),
            "mean_z": fmean(row[score] for row in rows),
            "points": sum(row["points"] for row in rows),
        }
        for key, rows in groups.items()
    ]
    return sorted(summary, key=lambda row: (-row["mean_z"], row[label]))


def _curves(
    snapshots: list[Snapshot], latest: list[Snapshot], as_of: date | None, channels: list[str]
) -> list[dict]:
    # D+7을 넘긴 콘텐츠와 D+7 시점에 실제 관측한 콘텐츠의 수는 다를 수 있다.
    eligible = defaultdict(int)
    measured = defaultdict(list)
    if as_of is not None:
        for item in latest:
            age = (as_of - item.published).days
            for day in MILESTONES:
                if age >= day:
                    eligible[item.channel, day] += 1
                    eligible[None, day] += 1
    for item in snapshots:
        day = (item.observed - item.published).days
        if day in MILESTONES:
            points = reaction_points(item)
            measured[item.channel, day].append(points)
            measured[None, day].append(points)

    curves = []
    for scope in [None, *channels]:
        for day in MILESTONES:
            values = measured[scope, day]
            curves.append({
                "channel": scope, "day": day, "eligible": eligible[scope, day],
                "observed": len(values), "mean_points": fmean(values) if values else None,
                "total_points": sum(values) if values else None,
            })
    return curves


def analyze(snapshots: list[Snapshot]) -> dict:
    """주제는 채널 내 복합 z, 포맷은 전체 콘텐츠의 반응점수 z로 비교한다."""
    latest = list(latest_snapshots(snapshots).values())
    by_channel = defaultdict(list)
    for item in latest:
        by_channel[item.channel].append(item)
    total_points = sum(map(reaction_points, latest))
    as_of = max((item.observed for item in latest), default=None)

    contents = []
    channels = []
    for channel in sorted(by_channel):
        rows = _content_scores(by_channel[channel], total_points)
        contents.extend(rows)
        channels.append(_channel_result(channel, rows, total_points))

    by_tag, by_format = defaultdict(list), defaultdict(list)
    points = [row["points"] for row in contents]
    mean, sigma = (fmean(points), pstdev(points)) if points else (0.0, 0.0)
    for row in contents:
        row["points_z"] = (row["points"] - mean) / sigma if sigma else 0.0
        for tag in row["tags"]:
            by_tag[tag].append(row)
        by_format[row["format"]].append(row)

    return {
        "as_of": as_of.isoformat() if as_of else None,
        "snapshot_count": len(snapshots),
        "content_count": len(contents),
        "total_points": total_points,
        "contents": contents,
        "channels": sorted(channels, key=lambda r: (-r["points_per_hour"], r["channel"])),
        "by_tag": _group_summary(by_tag, "tag", "z_score"),
        "by_format": _group_summary(by_format, "format", "points_z"),
        "curves": _curves(snapshots, latest, as_of, sorted(by_channel)),
        "top_content": sorted(contents, key=lambda r: (-r["points"], r["channel"], r["content_id"]))[:10],
    }
