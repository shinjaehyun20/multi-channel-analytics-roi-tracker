"""Render the same analysis as a Korean Markdown report and a standalone dashboard."""

import re
from math import ceil, floor, log10
from collections import Counter
from dataclasses import dataclass
from html import escape
from importlib.resources import files


CHANNELS = {
    "blog_naver": "네이버 블로그", "blog_tistory": "티스토리", "blog_velog": "벨로그",
    "blog_medium": "미디엄", "youtube": "유튜브", "x": "X", "github": "GitHub",
}
METRICS = {
    "views": ("조회", "회"), "avg_dwell_seconds": ("평균 체류", "초"),
    "scroll_pct": ("스크롤 도달률", "%"), "watch_hours": ("시청시간", "시간"),
    "ctr_pct": ("노출 클릭률", "%"), "subscribers_gained": ("구독 전환", "명"),
    "impressions": ("노출", "회"), "likes": ("좋아요", "회"), "reposts": ("리포스트", "회"),
    "profile_clicks": ("프로필 클릭", "회"), "clones": ("클론", "회"), "stars": ("스타", "개"),
    "issue_reactions": ("이슈 반응", "회"), "pr_reactions": ("PR 반응", "회"),
}


def _number(value):
    if value is None:
        return "—"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _z(value):
    if value is None:
        return "자료 부족"
    return f"{value:+.2f}" if abs(value) >= 0.005 else "0.00"


def _metrics(raw):
    return " · ".join(f"{name} {_number(raw[key])}{unit}" for key, (name, unit) in METRICS.items() if key in raw)


def _ref(reference):
    channel, _, content_id = reference.partition("/")
    return f"{CHANNELS.get(channel, channel)} / {content_id}"


def _tags(tags):
    return ", ".join(tags) or "공통 태그 없음"


@dataclass
class Table:
    caption: str
    columns: tuple[str, ...]
    rows: list
    numeric: tuple[int, ...] = ()
    empty: str = "집계할 데이터가 없습니다."


@dataclass
class Section:
    anchor: str
    title: str
    note: str
    tables: list[Table]


def _weekly_plan(priorities):
    return Table("이번 주 발행 계획", ("순서", "채널", "포맷", "실행 항목", "점수"), [
        (p["rank"], CHANNELS[p["channel"]], p["format"], p["action"], _z(p["score"]))
        for p in priorities["weekly_plan"]
    ], (0, 4), "발행 이력이 쌓이면 최대 3개 실행 항목을 제안합니다.")


def _priorities(priorities):
    rows = []
    for p in priorities["ranked"]:
        example = p["evidence"]
        rows.append((p["rank"], p["topic"], p["format"], _z(p["score"]), _z(p["expected_z"]),
                     _z(p["trend_z"]), p["sample_count"], f'{p["recent_count"]} / {p["previous_count"]}',
                     f'{example["title"]} (z {_z(example["z_score"])})'))
    return Table("주제 × 포맷 우선순위", ("순위", "주제", "포맷", "점수", "기대 z", "추세 Δz", "전체 건수",
                 "최근 / 직전 건수", "근거 콘텐츠"), rows, (0, 3, 4, 5, 6, 7), "추천할 주제와 포맷이 없습니다.")


def _channels(performance):
    return Table("시간당 반응 순위", ("채널", "콘텐츠", "반응점수", "기여도", "투입 시간", "수동 / 추정 건수", "점/시간"), [
        (CHANNELS[c["channel"]], c["count"], _number(c["points"]), f'{_number(c["share_pct"])}%',
         _number(c["hours"]), f'{c["manual_count"]} / {c["estimated_count"]}', _number(c["points_per_hour"]))
        for c in performance["channels"]
    ], (1, 2, 3, 4, 5, 6))


def _curves(performance):
    by_channel = {}
    for c in performance["curves"]:
        channel = c["channel"]
        by_channel.setdefault(channel, {})[c["day"]] = f'{_number(c["mean_points"])} ({c["observed"]}/{c["eligible"]})'
    rows = [(CHANNELS[channel] if channel else "전체", *(values[d] for d in (1, 7, 28)))
            for channel, values in by_channel.items()]
    return Table("시점별 평균 누적 반응점수 (관측 / 대상 건수)", ("채널", "1일 후", "7일 후", "28일 후"), rows, (1, 2, 3))


def _groups(performance, key, label):
    benchmark = "채널 내 지표 z" if key == "tag" else "전체 반응점수 z"
    return Table(f"{label}별 성과", (label, "콘텐츠", benchmark, "반응점수"), [
        (r[key], r["count"], _z(r["mean_z"]), _number(r["points"])) for r in performance[f"by_{key}"]
    ], (1, 2, 3))


def _content_evidence(performance):
    return Table("기여도 상위 콘텐츠", ("채널", "콘텐츠", "관측일", "원본 지표", "평균 z", "반응점수", "기여도"), [
        (CHANNELS[c["channel"]], f'{c["title"]} ({c["content_id"]})', c["observed"], _metrics(c["metrics"]),
         _z(c["z_score"]), _number(c["points"]), f'{_number(c["share_pct"])}%') for c in performance["top_content"]
    ], (4, 5, 6))


def _search_terms(performance):
    terms = Counter(t for c in performance["contents"] for t in set(c["search_terms"]))
    return Table("블로그 유입검색어 상위 10개", ("검색어", "검색어가 기록된 콘텐츠 수"),
                 sorted(terms.items(), key=lambda pair: (-pair[1], pair[0]))[:10], (1,), "기록된 유입검색어가 없습니다.")


def _flow_tables(flows):
    edges = Table("기록된 채널 간 유입", ("출발 콘텐츠", "도착 콘텐츠", "공통 주제", "유입 수"), [
        (f'{e["source_title"]} ({_ref(e["source"])})', f'{e["target_title"]} ({_ref(e["target"])})',
         _tags(e["tags"]), _number(e["visits"])) for e in flows["edges"]
    ], (3,), "관측된 채널 간 유입이 없습니다.")
    paths = Table("두 구간의 유입이 기록된 경로", ("공통 주제", "블로그", "유튜브", "GitHub", "블로그 → 유튜브", "유튜브 → GitHub"), [
        (_tags(p["tags"]), _ref(p["blog"]), _ref(p["youtube"]), _ref(p["github"]),
         _number(p["blog_to_youtube"]), _number(p["youtube_to_github"])) for p in flows["paths"]
    ], (4, 5), "두 구간 모두 유입 기록이 있는 경로가 없습니다.")
    candidates = Table("주제·발행 순서로 추정한 경로 후보", ("공통 주제", "블로그", "유튜브", "GitHub"), [
        (_tags(p["tags"]), _ref(p["blog"]), _ref(p["youtube"]), _ref(p["github"])) for p in flows["candidates"]
    ], empty="추가로 검토할 추정 경로가 없습니다.")
    tables = [paths, edges, candidates]
    if flows["unresolved"]:
        tables.append(Table("집계에서 제외된 유입 기록", ("출발", "도착", "유입 수", "사유"), [
            (_ref(e["source"]), _ref(e["target"]), _number(e["visits"]), e["reason"]) for e in flows["unresolved"]
        ], (2,)))
    return tables


def _sections(performance, priorities, flows):
    return [
        Section("plan", "다음 발행 우선순위",
                f'최근 발행일 {priorities["as_of"] or "—"} 기준. 기대 z는 28일마다 가중치가 절반이 되는 평균입니다. '
                "추세 Δz는 최근 28일과 직전 28일의 평균 z 차이이며, 점수는 기대 z에 추세의 절반을 더한 값입니다. "
                "한 구간에 관측이 없으면 기대 z만 사용합니다.", [_weekly_plan(priorities), _priorities(priorities)]),
        Section("roi", "채널 기여도와 시간당 효율",
                "기여도는 전체 반응점수 중 채널이 차지하는 비율입니다. 투입 시간은 콘텐츠별 수동 입력을 우선하며, "
                "누락 시 글 3시간, 영상 8시간, 짧은 글 0.5시간, 코드 5시간을 적용합니다. "
                "시간당 효율은 반응점수를 총 투입 시간으로 나눈 값입니다.", [_channels(performance)]),
        Section("curves", "발행 후 반응 곡선",
                "발행일부터 정확히 1·7·28일 뒤에 기록한 누적값을 사용합니다. 괄호는 해당 시점에 실제 관측한 건수와 "
                "전체 관측 기준일까지 그 시점에 도달한 건수입니다. —는 관측 누락이며 시점별 표본 구성은 다를 수 있습니다.",
                [_curves(performance)]),
        Section("groups", "주제와 포맷별 성과",
                "주제별 z는 같은 채널 안에서 표준화한 원본 지표들의 평균입니다. 복수 태그 콘텐츠는 각 주제에 한 번씩 포함됩니다. "
                "포맷별 z는 전체 콘텐츠의 반응점수를 표준화한 뒤 포맷별로 평균을 낸 값입니다.", [_groups(performance, "tag", "주제"), _groups(performance, "format", "포맷")]),
        Section("evidence", "상위 기여 콘텐츠와 유입검색어",
                "콘텐츠별 최신 관측에서 반응점수가 큰 순서로 최대 10개를 표시합니다. 검색어 순위는 해당 검색어를 보고한 블로그 콘텐츠 수 기준입니다.",
                [_content_evidence(performance), _search_terms(performance)]),
        Section("flows", "콘텐츠 간 교차 유입",
                "유입 수는 도착 콘텐츠가 기록한 출발 콘텐츠별 누적 횟수입니다. 두 구간의 수치는 각각의 이동을 나타내며 "
                "개별 방문자의 연속 이동 여부는 알 수 없습니다. 추정 후보는 공통 태그와 발행 순서로 연결했습니다.", _flow_tables(flows)),
    ]


POINTS_NOTE = ("블로그는 조회 수 × 스크롤 도달률, 유튜브는 시청시간(시간) × 12 + 구독 전환 수, "
               "X는 좋아요 + 리포스트 + 프로필 클릭, GitHub는 클론 + 스타 + 이슈·PR 반응 수를 사용합니다. "
               "스크롤 도달률은 본문의 75%까지 읽은 조회의 비율이며, 0~1로 환산합니다. 채널 간 비교는 이 환산 기준에 따라 달라집니다.")


def _kpis(performance):
    return [("콘텐츠", _number(performance["content_count"])), ("채널", _number(len(performance["channels"]))),
            ("관측 기록", _number(performance["snapshot_count"])), ("총 반응점수", _number(performance["total_points"]))]


def _md(value):
    value = escape(" ".join(str(value).splitlines()), quote=False)
    return re.sub(r'([\\`*_\[\]~!])', r'\\\1', value).replace("|", "&#124;")


def _md_table(table):
    if not table.rows:
        return table.empty
    lines = ["| " + " | ".join(table.columns) + " |",
             "| " + " | ".join("---:" if i in table.numeric else "---" for i in range(len(table.columns))) + " |"]
    lines.extend("| " + " | ".join(_md(value) for value in row) + " |" for row in table.rows)
    return "\n".join(lines)


def render_summary(performance, priorities, flows):
    parts = ["# 멀티채널 콘텐츠 성과 리포트", f'최종 관측일 {performance["as_of"] or "—"}',
             " · ".join(f"{k} **{v}**" for k, v in _kpis(performance))]
    for section in _sections(performance, priorities, flows):
        parts.extend([f"## {section.title}", section.note])
        for table in section.tables:
            parts.extend([f"### {table.caption}", _md_table(table)])
    parts.extend(["## 반응점수 산식", POINTS_NOTE])
    return "\n\n".join(parts) + "\n"


def _html_table(table):
    caption = escape(table.caption)
    if not table.rows:
        return f'<div class="empty"><h3>{caption}</h3><p>{escape(table.empty)}</p></div>'
    heads = ''.join(f'<th scope="col">{escape(h)}</th>' for h in table.columns)
    body = []
    for row in table.rows:
        cells = []
        for i, value in enumerate(row):
            attr = ' class="num"' if i in table.numeric else ''
            cells.append(f'<td{attr}>{escape(str(value))}</td>')
        body.append(f'<tr>{"".join(cells)}</tr>')
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{caption}"><table>'
            f'<caption>{caption}</caption><thead><tr>{heads}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def _contribution_chart(channels):
    if not channels:
        return ''
    bars = []
    for row in sorted(channels, key=lambda c: -c["share_pct"]):
        share = row["share_pct"]
        bars.append(
            f'<li><span>{CHANNELS[row["channel"]]}</span><span class="track" aria-hidden="true">'
            f'<span style="width:{share:.3f}%"></span></span><strong>{_number(share)}%</strong></li>'
        )
    return f'<article class="chart"><h3>전체 반응점수에서 차지하는 비율</h3><ul>{"".join(bars)}</ul></article>'


def _curve_chart(curves):
    milestones = [c for c in curves if c["channel"] is None]
    maximum = max((c["mean_points"] or 0 for c in milestones), default=0)
    # Scale the axis to an easy multiple of a power of ten.
    scale = 10 ** floor(log10(maximum)) if maximum else 1
    ceiling = ceil(maximum / scale) * scale if maximum else 1
    plot = []
    for fraction in (0, 0.5, 1):
        y = 125 - 105 * fraction
        plot.append(f'<line class="grid" x1="65" y1="{y}" x2="435" y2="{y}"/>'
                    f'<text x="57" y="{y + 4}" text-anchor="end">{_number(ceiling * fraction)}</text>')

    previous = None
    dots = []
    details = []
    for row in milestones:
        day = row["day"]
        x = 65 + 370 * (day - 1) / 27
        plot.append(f'<text x="{x:.2f}" y="146" text-anchor="middle">{day}일 후</text>')
        value = row["mean_points"]
        if value is None:
            previous = None
            label = '관측 누락' if row["eligible"] else '아직 미도달'
        else:
            y = 125 - 105 * (value / ceiling)
            if previous:
                plot.append(f'<line class="trend" x1="{previous[0]:.2f}" y1="{previous[1]:.2f}" '
                            f'x2="{x:.2f}" y2="{y:.2f}"/>')
            dots.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4"/>')
            previous = (x, y)
            label = f'{_number(value)}점'
        details.append(f'<div><dt>{day}일 후</dt><dd>{label}</dd>'
                       f'<dd class="coverage">{row["observed"]}/{row["eligible"]}건 관측</dd></div>')

    return ('<article class="chart"><h3>발행 후 시점별 평균 누적 반응점수</h3>'
            '<svg class="curve" viewBox="0 0 460 155" aria-hidden="true" focusable="false">'
            f'{"".join(plot)}{"".join(dots)}</svg><dl class="readings">{"".join(details)}</dl></article>')


def render_dashboard(performance, priorities, flows):
    sections = _sections(performance, priorities, flows)
    nav = ''.join(f'<a href="#{s.anchor}">{s.title}</a>' for s in sections)
    kpis = ''.join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in _kpis(performance))
    charts = _contribution_chart(performance["channels"])
    if performance["content_count"]:
        charts += _curve_chart(performance["curves"])
    articles = []
    for section in sections:
        tables = ''.join(_html_table(t) for t in section.tables)
        if section.anchor == "groups":
            tables = f'<div class="pair">{tables}</div>'
        articles.append(f'<section id="{section.anchor}"><h2>{section.title}</h2><p>{escape(section.note)}</p>{tables}</section>')
    style = files(__package__).joinpath("dashboard.css").read_text(encoding="utf-8")
    observed = escape(performance["as_of"] or '—')
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>멀티채널 콘텐츠 성과 리포트</title><style>{style}</style></head>
<body><a class="skip" href="#main">본문으로 이동</a><header><div class="wrap"><h1>멀티채널 콘텐츠 성과 리포트</h1>
<p>최종 관측일 {observed}</p><dl class="kpis">{kpis}</dl></div></header><nav aria-label="리포트 목차"><div class="wrap">{nav}</div></nav>
<main class="wrap" id="main"><div class="charts">{charts}</div>{''.join(articles)}</main>
<footer><div class="wrap"><h2>반응점수 산식</h2><p>{POINTS_NOTE}</p></div></footer></body></html>
'''
