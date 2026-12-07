"""Generate the three offline report files from one validated set of snapshots."""

import argparse
import csv
import io


def _render_priorities_csv(priorities: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["순위", "주제", "포맷", "표본수", "기대성과_Z점수", "최근28일_추세", "대표콘텐츠", "권장발행액션"])
    items = priorities.get("items") or priorities.get("priorities") or priorities.get("recommendations") or []
    for idx, row in enumerate(items, 1):
        writer.writerow([
            row.get("rank", idx),
            row.get("topic", ""),
            row.get("format", row.get("content_format", "")),
            row.get("count", row.get("observations", "")),
            row.get("expected_z", row.get("score", "")),
            row.get("trend", ""),
            row.get("example_title", row.get("example", "")),
            row.get("action", ""),
        ])
    return "\ufeff" + buf.getvalue()
import json
import shutil
import sys
from pathlib import Path

from .flows import map_flows
from .ingest import InputError, load_snapshots
from .performance import analyze
from .priorities import prioritize
from .report import render_dashboard, render_summary


def _publish(documents: dict[str, str], out_dir: Path) -> None:
    out_dir.mkdir(exist_ok=True, parents=True)
    # Exclusive creation prevents writers from interleaving two report generations.
    staging = out_dir / ".roi-publish"
    try:
        staging.mkdir()
    except FileExistsError as exc:
        raise OSError(f"진행 중이거나 중단된 리포트 쓰기 작업이 있습니다: {staging}") from exc

    replaced = []
    try:
        for name, content in documents.items():
            target = out_dir / name
            if target.is_symlink() or target.is_file():
                shutil.copy2(target, staging / (name + ".previous"), follow_symlinks=False)
            elif target.exists():
                raise OSError(f"출력 경로에 일반 파일을 쓸 수 없습니다: {target}")
            (staging / name).write_text(content, encoding="utf-8")
        for name in documents:
            (staging / name).replace(out_dir / name)
            replaced.append(name)
    except BaseException:
        # A later replacement can fail, e.g. when a report is open on Windows.
        for name in reversed(replaced):
            previous = staging / (name + ".previous")
            if previous.exists() or previous.is_symlink():
                previous.replace(out_dir / name)
            else:
                (out_dir / name).unlink()
        # If rollback itself fails, leave the staged backups for recovery.
        shutil.rmtree(staging)
        raise
    shutil.rmtree(staging)


def generate_report(input_dir: Path, out_dir: Path, include_csv: bool = False) -> None:
    if input_dir.resolve() == out_dir.resolve():
        raise InputError("입력과 출력에 서로 다른 디렉터리를 지정해 주세요.")

    snapshots = load_snapshots(input_dir)
    performance = analyze(snapshots)
    priorities = prioritize(performance["contents"])
    flows = map_flows(snapshots)
    documents = {
        "summary.md": render_summary(performance, priorities, flows),
        "dashboard.html": render_dashboard(performance, priorities, flows),
        "priorities.json": json.dumps(
            priorities, ensure_ascii=False, allow_nan=False, indent=2
        ) + "\n",
    }

    if include_csv:
        documents["priorities.csv"] = _render_priorities_csv(priorities)
    _publish(documents, out_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="roi", description="오프라인 멀티채널 콘텐츠 성과 분석")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="한국어 리포트와 발행 우선순위 생성")
    report.add_argument("--input", type=Path, required=True, help="내보낸 CSV·JSON이 있는 폴더")
    report.add_argument("--out", type=Path, required=True, help="리포트 저장 폴더")
    report.add_argument("--csv", action="store_true", help="주간 발행 우선순위를 엑셀 호환 CSV(priorities.csv)로 함께 저장")
    args = parser.parse_args(argv)
    try:
        generate_report(args.input, args.out, include_csv=args.csv)
    except (InputError, OSError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1
    print(f"{args.out}에 summary.md, dashboard.html, priorities.json을 생성했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
