# 색인 전략 에이전트 + 문서형 준수판정 계획서

> **핵심**: 임베딩/색인 방식(keyword·semantic·chunking·provider·backend)을 *사람이 config로 고르지 않는다.*
> **에이전트가 (a) 데이터셋 + (b) 유저 default config 를 분석해 색인 전략을 자동 결정(초안) → 유저 확정.**
> 그 위에 문서형 데이터의 **준수판정(conformance)** 을 붙여 "사규 위반 검사기"를 완성한다.
> 상태: ✅ 됨 · 🚧 부분 · 📋 할 일

---

## 1. 배경 / 문제

지금까지 만든 것:
- 표형(custom_csv, 키워드/operator), 문서형(custom_docs, 청킹+임베딩 의미검색) ✅
- LLM/임베딩 provider 전환 ✅

문제: **어떤 데이터에 어떤 방식을 쓸지 사람이 손으로 골라야 한다.**
- keyword vs semantic? chunk_size? provider? in-memory vs pgvector? verdict를 수치비교로? LLM판정으로?
- 사용자는 자기 데이터 특성을 잘 모르고, 잘못 고르면 검색·판정 품질이 떨어진다.
  (예: 조항 문서를 custom_csv 키워드로 넣으면 동의어를 다 놓침)

→ **데이터가 들어오는 순간, 에이전트가 특성을 파악해 최적 색인 전략을 정하게 한다.**

---

## 2. 핵심 아이디어 (설계 원칙)

```
[유저] 데이터셋 업로드 + default config 작성
          │
          ▼
[색인 전략 에이전트]  ← 데이터 샘플 + 유저 config 를 함께 분석
   · 데이터 성격 파악 (표형/문서형/혼합, 수치밀도, 규모, 구조)
   · 유저 의도 파악 (config의 provider·domain·hints)
   · → 색인 전략(IndexingPlan) 초안 생성 + 근거 설명
          │
          ▼
[유저] 초안 검토 · 수정 · 확정        ← human-in-the-loop (v4 온보딩 패턴)
          │
          ▼
[색인 실행]  확정된 전략대로 custom_csv / custom_docs 색인
          │
          ▼
[검증]  전략의 verdict_mode 대로 (수치비교 or LLM 준수판정)
```

= v4 Onboarding Agent(§5.3)의 **확장** — 기존은 컬럼 매핑만, 여기선 *검색·임베딩·판정 전략 전체* 를 결정.

---

## 3. 색인 전략 에이전트 설계

### 3.1 입력
| 입력 | 내용 |
|---|---|
| 데이터 샘플 | CSV면 헤더+샘플 행 N개 / 문서면 앞부분 텍스트 + 길이 통계 |
| 데이터 메타 | 파일 형식, 행수/글자수, 컬럼 타입 추정 |
| 유저 config | `llm/embedding.provider`, `domain`, hints, (있으면) 원하는 방식 |

### 3.2 분석 항목
- **형태**: 표형(정형 컬럼) vs 문서형(자연어) vs 혼합
- **수치성**: 값 컬럼/숫자 밀도 → 수치검증 가능?
- **규칙성**: "한도/기준/이상/이하" 같은 규정 신호 → operator 필요?
- **구조**: 조항(제N조)·문단 마커 → 청킹 단위
- **규모**: 행수/총길이 → in-memory vs pgvector
- **동의어 필요성**: 지표 표현이 다양할 것 같으면 semantic, 코드/정형이면 keyword
- **유저 의도**: config의 provider·domain으로 힌트

### 3.3 출력 — IndexingPlan (에이전트가 채우는 스키마)
```yaml
datasource:   custom_csv | custom_docs | hybrid
search_mode:  keyword | embedding | hybrid
chunking:     { strategy: article|paragraph|fixed, size, overlap }   # 문서형만
embedding:    { provider, backend: memory|pgvector, query_passage: bool }  # embedding일 때
verdict_mode: numeric | conformance      # 수치비교 vs LLM 준수판정
column_mapping: { indicator, value, unit, time, region, operator }  # 표형만
rationale:    "왜 이렇게 정했는지 (유저가 검토)"
```

### 3.4 결정 로직 (휴리스틱 + LLM)
- 명백한 건 **규칙(휴리스틱)**: 컬럼 있으면 표형, 조항 마커 많으면 문서형, 행수>임계면 pgvector.
- 애매한 건 **LLM 판단**: "이 데이터가 수치 규칙인가/자연어 규정인가", "동의어 매칭이 중요한가",
  "verdict를 수치비교로 할 수 있나 vs 텍스트 준수판정이 필요한가".
- provider는 **유저 config 우선**, 없으면 키 존재 여부로 추천(HCX 키 없으면 upstage).

---

## 4. 문서형 준수판정 (verdict_mode = conformance)

에이전트가 "문서형 + 텍스트 규정"으로 판단하면, 검증은 **결정론 수치비교가 아니라 LLM 준수판정**:

```
[신청서 주장]  "출장비 15만원을 신청했다"
      │  (custom_docs 의미검색)
      ▼
[관련 조항]   "제1조 국내 출장 숙박비 10만원, 식비 3만원 한도"
      │  (LLM conformance judge)
      ▼
[판정]  위반 — 신청 15만원 > 숙박 한도 10만원 (근거 조항 + 초과분 명시)
```

- **conformance judge**: (주장, 검색된 조항) → LLM이 준수/위반 + 근거 + (가능시) 위반 수치 산출.
- 조항에 숫자가 있으면 LLM이 한도를 추출해 비교, 없으면 정성 판정.
- 환각 방지: "조항에 근거 없으면 UNVERIFIABLE" 원칙 유지.

---

## 5. 단계 (Phase)

| Phase | 내용 | 산출물 | 상태 |
|---|---|---|---|
| **P0** | 색인 컴포넌트(표형/문서형) | custom_csv·custom_docs·chunking·EmbeddingClient | ✅ 완료 |
| **P1** | **색인 전략 에이전트** — 데이터+config 분석 → IndexingPlan 초안 | `agent/indexing_planner.py` (+ demo run_planner.py) | ✅ 완료 |
| **P2** | **유저 확정 루프** — 초안 제시 → 수정·확정 → 색인 실행 | onboarding API/CLI | 📋 |
| **P3** | **문서형 준수판정** — conformance judge (조항↔신청서) | `verification/conformance.py` (+ demo run_conformance.py) | ✅ 완료 (self-consistency는 §7c) |
| **P4** | 전략 자동 실행 통합 — 파이프라인이 IndexingPlan 따라 datasource/verdict 선택 | runtime 통합 | 📋 |
| **P5** | 대규모 pgvector 백엔드 + 차원 일반화 | — | 📋 |

권장 순서: **P1(에이전트) → P3(준수판정) → P2(확정루프) → P4(통합)**.
P1+P3만 있어도 "데이터 넣으면 전략 정하고 → 문서형이면 준수판정"이 데모 가능.

---

## 6. 에이전트 재사용 (기존 자산)

- LLM 호출: `LLMClient`(provider 전환 ✅) — 에이전트 추론용.
- 구조화 출력: `generate_structured`(IndexingPlan 스키마 강제).
- 데이터소스 레지스트리: `@register_datasource` — 에이전트가 고른 datasource를 그대로 빌드.
- 온보딩 패턴: v4 §5.3 "에이전트 초안 → 유저 확정".

→ **새로 만드는 건 (1) 분석·결정 에이전트, (2) conformance judge 뿐.** 나머지는 조립.

---

## 7. 열린 결정 사항

| # | 결정 | 비고 |
|---|---|---|
| a | 에이전트 판단 vs 유저 강제 | config에 방식 명시돼 있으면 에이전트 skip? or 항상 초안 제시? |
| b | 샘플 크기 | 대용량 데이터에서 몇 행/몇 글자를 에이전트에 보여줄지 |
| c | conformance 판정의 결정론성 | LLM 판정이라 환각 리스크 → self-consistency(N회 투표)? |
| d | 혼합 데이터 | 표형+문서형 섞인 데이터 → 두 datasource 동시(hybrid)? |

---

## 8. 즉시 다음 (P1 시작 시)

- [ ] `IndexingPlan` 스키마 정의 (structured output)
- [ ] `indexing_planner` 에이전트: 데이터 샘플+config → 분석 → IndexingPlan + rationale
- [ ] 데모: 표형 CSV / 문서형 사규 각각 넣어 에이전트가 다른 전략을 내는지 확인
- [ ] (P3) conformance judge: 조항↔신청서 → 위반 판정 데모
