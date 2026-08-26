# custom_csv 의미검색(임베딩) 도입 계획

> 회사 데이터(custom_csv)에 **키워드 매칭 → 의미검색(임베딩)** 을 붙인다.
> 현재 임베딩 스택은 **HCX-EMB-V2(1024-dim) · KOSIS 26만 pgvector** 기준이라, 회사 데이터의
> *규모·성격·provider* 가 제각각인 점을 고려해 **데이터 특성별 전략**을 정한다.
> 상태: ✅ 됨 · 🚧 부분 · 📋 할 일

---

## 0. 지금 상태 (출발점)

| 항목 | 현재 |
|---|---|
| custom_csv 검색 | **키워드 매칭** (indicator 문자열). 임베딩 없음 |
| 임베딩 스택 | `EmbeddingClient`(hcx/openai/upstage) ✅ — provider 전환 버그 수정 완료 |
| 임베딩 기준(기본) | **HCX-EMB-V2, 1024-dim** (`config.embedding`) |
| 벡터 저장 | KOSIS만 pgvector `vector(1024)`. `EMBEDDING_DIM=1024` **하드코딩** |
| provider별 차원 | HCX=1024 · Upstage(embedding-query/passage)=4096 · OpenAI=가변(1024~3072) |

→ 문제: **차원이 provider마다 다른데 pgvector 컬럼·상수는 1024 고정.** 회사 데이터를 그냥 KOSIS
방식으로 밀면 provider·차원·규모가 안 맞는다. **특성별로 저장/색인 방식을 나눠야 한다.**

---

## 1. 핵심 결정축 (이걸로 전략이 갈림)

| 축 | 값 | 전략에 미치는 영향 |
|---|---|---|
| **규모** | 소(≤ 수천 행) / 대(수만+) | in-memory vs pgvector |
| **성격** | 표형(지표·값) / 문서형(텍스트·조항) | 행 임베딩 vs 청킹(chunking) |
| **갱신** | 정적(규칙·한도) / 동적(거래·로그) | 1회 색인 vs 증분 재색인 |
| **provider** | hcx(1024) / upstage(4096) / openai(가변) | 차원·키·query/passage |
| **격리** | 단일 / 멀티테넌트 | 저장 분리(tenant_id) |

---

## 2. 데이터 특성별 전략 ★ (핵심)

| 데이터 유형 | 예 | 규모 | 색인 방식 | 저장 | 임베딩 |
|---|---|---|---|---|---|
| **① 규칙/기준** | 예산 한도·수당률·정책 기준 | 소(수십~수백) | 행 임베딩 | **in-memory** | provider 자유(upstage OK), **차원 무관** |
| **② 표형 통계** | 사내 KOSIS류 지표표 | 중~대(수천~수십만) | 행 임베딩 | **pgvector** | provider 고정 + 차원 컬럼 |
| **③ 문서형 규정** | 사규·계약 조항(자연어) | 가변 | **청킹 후** 임베딩 | pgvector/memory | 의미검색 필수 |
| **④ 거래/로그** | 지출·매출 이력 | 대·동적 | 증분 색인 | pgvector | 증분 재임베딩 |

**핵심 인사이트**
- **① 규칙류(우리 예산/컴플라이언스 데모)는 소규모 정적** → **in-memory 임베딩이 정답.**
  pgvector·재색인·HCX 전부 불필요, 차원도 self-consistent(색인·질의 같은 client)라 **무관**.
  → HCX 키 없이 upstage로 바로 됨. **1순위 구현 대상.**
- **②④ 대규모/동적**은 pgvector 필요 → `EMBEDDING_DIM` 하드코딩부터 provider별 차원으로 일반화해야.
- **③ 문서형**은 표가 아니라 **청킹**이 선행(별도 파이프라인).

---

## 3. 아키텍처 (custom_csv 확장)

```
config.data_sources.custom_csv:
  search_mode: keyword | embedding | hybrid     # 기본 keyword(현행 보존)
  index_backend: memory | pgvector              # embedding 모드일 때. 기본 memory
  embed_fields: [indicator, region]             # 임베딩할 텍스트 조합
# 임베딩 provider·model은 config.embedding 공용 (upstage 등)
```

- **색인(build)**: 각 행의 `embed_fields` 텍스트 → `EmbeddingClient(config.embedding)` → 벡터.
  memory면 프로세스 내 numpy 배열, pgvector면 테이블 저장.
- **질의(search)**: claim indicator → 같은 client → **코사인 top-k**.
- **hybrid**: 키워드 1차 후보 → 임베딩 재정렬(rerank), 또는 두 결과 union.
- **fallback**: 임베딩 실패/키 없음 → 키워드로 자동 폴백 (현행 동작 보존).

---

## 4. 차원 / provider 정합 (HCX 종속 해소)

| 백엔드 | 차원 처리 |
|---|---|
| **in-memory** | **차원 무관** — 색인·질의가 같은 client라 self-consistent. (①에 적합) |
| **pgvector** | `EMBEDDING_DIM=1024` 하드코딩 → **provider별 차원**으로 일반화 필요. 데이터소스별 컬럼/테이블 분리(`vector(1024)` vs `vector(4096)`) |

- **query/passage 비대칭**(upstage/openai): 색인=`embedding-passage`, 질의=`embedding-query`.
  → `EmbeddingClient.embed(text, role="query"|"passage")` 인자 추가 필요(현재 단일 모델).
- **KOSIS(기존 HCX 1024) 카탈로그는 그대로 유지** — 회사 데이터는 *별도 인덱스*로 분리(섞지 않음).

---

## 5. 단계 (권장 순서)

| Phase | 내용 | HCX 필요 | 상태 |
|---|---|---|---|
| **P1** | **in-memory 임베딩 모드** (①규칙류 소규모) — 색인·질의 코사인, 키워드 폴백 | ❌(upstage) | 📋 ← 지금 구현 |
| P2 | **hybrid**(키워드+임베딩 rerank) | ❌ | 📋 |
| P3 | `EMBEDDING_DIM` 일반화 + **pgvector 백엔드**(②④ 대규모) + 데이터소스별 차원 | 선택 | 📋 |
| P4 | **query/passage 비대칭** + 멀티테넌트 격리(tenant_id) | 선택 | 🚧 (query/passage ✅) |
| P5 | **문서형(③) 청킹** 파이프라인 | ❌ | ✅ in-memory (아래) |

### ✅ 구현됨 — 문서형 청킹 임베딩 (P5 in-memory + P4 query/passage)
- `retrieval/chunking.py` — 조항/문단 단위 청킹 (+ 긴 조각 overlap 슬라이딩)
- `retrieval/custom_docs_source.py` — `@register_datasource("custom_docs")`. 청킹 → 임베딩(passage)
  → in-memory 코사인 의미검색(query). fetch_evidence = 검색된 조항 텍스트.
- `utils/embedding_client.py` — `embed(text, role="query"|"passage")` — upstage 비대칭 모델.
- 검증: `examples/demo/run_docs.py` — 사규 8조항, 의역 질의 5개 **5/5 정확 매칭**(키워드론 0%).
- 남은 것: (a) 대규모 → pgvector 백엔드(P3), (b) **검색 조항 텍스트 → 신청서 수치 준수판정**
  (텍스트에서 값 추출 or LLM conformance — 문서형은 결정론 수치비교가 아니라 LLM 판단).

---

## 6. 권장 시작점

> **P1 (in-memory · upstage 임베딩)** 부터.

- 우리 데모(예산 규칙·컴플라이언스)는 **소규모 정적 규칙** → in-memory에 정확히 부합.
- **재색인·pgvector·HCX·차원세팅 전부 불필요**, 지금 있는 `EmbeddingClient`(upstage 수정 완료)로 바로.
- 효과: "출장비" ↔ "출장 경비", "예산 한도" ↔ "예산 상한" 같은 **동의어 매칭** 가능(키워드로는 실패).
- 검증: 예산 데모 문서의 표현을 규칙 CSV와 *다르게* 써도 매칭되는지로 확인.

이후 회사 데이터가 커지면 P3(pgvector)로 확장.

---

## 7. 열린 결정 사항

| # | 결정 | 비고 |
|---|---|---|
| a | in-memory 임베딩 캐시 위치 | 프로세스 메모리(휘발) vs 디스크 캐시(재기동 보존) |
| b | 임베딩 텍스트 구성 | indicator만 vs indicator+region+context |
| c | hybrid 병합 방식 | 키워드 후보 rerank vs union |
| d | 대규모 전환 임계 | 몇 행부터 memory→pgvector |
