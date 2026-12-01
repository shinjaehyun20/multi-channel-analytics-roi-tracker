"""Map measured content referrals and infer publication sequences from shared tags."""

from collections import defaultdict
from itertools import groupby
from operator import attrgetter

from .model import Snapshot, latest_snapshots


def _reference(item: Snapshot) -> str:
    return f"{item.channel}/{item.content_id}"


def _referral_edges(items: dict[str, Snapshot]) -> tuple[list[dict], list[dict]]:
    edges, unresolved = [], []
    for target, destination in sorted(items.items()):
        for source, visits in sorted(destination.referrals.items()):
            if visits == 0:
                continue
            row = {"source": source, "target": target, "visits": visits}
            origin = items.get(source)
            if origin is None:
                reason = "입력에 출발 콘텐츠가 없음"
            elif origin.channel == destination.channel:
                reason = "동일 채널 내부 유입"
            elif origin.published > destination.observed:
                reason = "출발 콘텐츠가 도착 콘텐츠 관측일 이후 발행됨"
            else:
                edges.append({
                    **row,
                    "source_title": origin.title,
                    "target_title": destination.title,
                    "tags": sorted(set(origin.tags).intersection(destination.tags)),
                })
                continue
            unresolved.append({**row, "reason": reason})
    return edges, unresolved


def _measured_paths(edges: list[dict], items: dict[str, Snapshot]) -> list[dict]:
    blog_links = defaultdict(list)
    repo_links = defaultdict(list)
    for edge in edges:
        source, target = items[edge["source"]], items[edge["target"]]
        if source.published > target.published or not edge["tags"]:
            continue
        if source.channel.startswith("blog_") and target.channel == "youtube":
            blog_links[edge["target"]].append(edge)
        elif source.channel == "youtube" and target.channel == "github":
            repo_links[edge["source"]].append(edge)

    paths = []
    for video in sorted(blog_links.keys() & repo_links.keys()):
        for incoming in blog_links[video]:
            for outgoing in repo_links[video]:
                tags = sorted(set(incoming["tags"]).intersection(outgoing["tags"]))
                if tags:
                    paths.append({
                        "blog": incoming["source"], "youtube": video, "github": outgoing["target"],
                        "tags": tags, "blog_to_youtube": incoming["visits"],
                        "youtube_to_github": outgoing["visits"],
                    })
    return paths


def _topic_candidates(items: dict[str, Snapshot], measured: set[tuple]) -> list[dict]:
    # Resolve each date against earlier dates only. Lexical ordering breaks ties
    # between equally recent sources without manufacturing a same-day chronology.
    ordered = sorted(items.values(), key=lambda s: (s.published, _reference(s)))
    latest_blog = {}
    latest_video_chain = {}
    candidates = defaultdict(set)
    for _, day in groupby(ordered, key=attrgetter("published")):
        blogs_today, video_chains_today = {}, {}
        for item in day:
            ref = _reference(item)
            for tag in item.tags:
                if item.channel.startswith("blog_"):
                    blogs_today.setdefault(tag, ref)
                elif item.channel == "youtube" and tag in latest_blog:
                    video_chains_today.setdefault(tag, (latest_blog[tag], ref))
                elif item.channel == "github" and tag in latest_video_chain:
                    chain = (*latest_video_chain[tag], ref)
                    if chain not in measured:
                        candidates[chain].add(tag)
        latest_blog.update(blogs_today)
        latest_video_chain.update(video_chains_today)

    return [
        {"blog": blog, "youtube": video, "github": repo, "tags": sorted(tags)}
        for (blog, video, repo), tags in sorted(candidates.items())
    ]


def map_flows(snapshots: list[Snapshot]) -> dict:
    """Use latest cumulative counts per destination and retain distinct kinds of evidence."""
    items = {_reference(item): item for item in latest_snapshots(snapshots).values()}
    edges, unresolved = _referral_edges(items)
    paths = _measured_paths(edges, items)
    measured = {(p["blog"], p["youtube"], p["github"]) for p in paths}
    return {
        "edges": edges,
        "paths": paths,
        "candidates": _topic_candidates(items, measured),
        "unresolved": unresolved,
    }
