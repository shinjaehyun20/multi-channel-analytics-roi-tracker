# Multi-Channel Analytics ROI Tracker (`roi`)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-2563eb)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/pytest-67%20passed-16a34a)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-0f172a)](LICENSE)

블로그·유튜브·소셜·코드 저장소 등 서로 다른 지표 체계를 가진 채널별 내보내기 파일(CSV·JSON)을 오프라인에서 통합 정규화해 **채널 내 상대 성과(Z-Score), 최근 28일 모멘텀 추세, 채널 간 유입 흐름, 차주 발행 우선순위 액션(`priorities.json` / `priorities.csv`)**을 산출하는 콘텐츠 ROI 분석 도구입니다.

![Multi-Channel ROI Dashboard](assets/dashboard-preview.png)

## 핵심 기능

- **이종 채널 공정 비교**: 단순 조회수 합산의 왜곡을 막기 위해 채널별 기준선 대비 상대 성과(Z-Score)와 28일 지수 감쇠 가중치로 주제×포맷 조합의 기대 성과를 계산합니다.
- **원자적 리포트 발행 및 롤백**: 스테이징 디렉터리에서 모든 산출물을 검증한 뒤 교체하므로 기존 리포트가 열려 있거나 오류가 발생해도 불완전 파일이 남지 않습니다.
- **인터랙티브 HTML 대시보드 & 엑셀 CSV**: `dashboard.html`, `summary.md`, `priorities.json` 기본 3종과 스프레드시트 공유용 UTF-8-BOM `priorities.csv`(`--csv`)를 생성합니다.

## 분석 구조

```mermaid
flowchart LR
  A["채널별 CSV · JSON 스냅샷 폴더"] --> B["스키마 검증 & 정규화 Ingest"]
  B --> C["채널별 Z-Score & 28일 추세 분석"]
  B --> D["채널 간 유입·전환 흐름 매핑"]
  C --> E["dashboard.html / summary.md / priorities.json"]
  D --> E
  C --> F["priorities.csv (--csv 주간 실행표)"]
```

## 빠른 시작

```bash
pip install -e .

# 샘플 스냅샷 데이터로 대시보드 + 요약서 + 엑셀 호환 CSV 생성
python -m roi report --input samples --out out/weekly --csv
```

## 테스트

```bash
pytest
```

## 라이선스

[MIT License](LICENSE)
