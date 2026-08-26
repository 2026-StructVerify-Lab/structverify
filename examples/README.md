# StructVerify Examples

파일 하나 = 시나리오 하나. 전부 저장소 루트(`backend/`)에서 바로 실행됩니다.

```bash
pip install structverify
export UPSTAGE_API_KEY=up_...        # 또는 .env (provider 바꾸면 OPENAI_API_KEY 등)
python examples/01_quickstart_conformance.py
```

| 예제 | 보여주는 것 | 필요한 것 |
|---|---|---|
| [01_quickstart_conformance.py](01_quickstart_conformance.py) | 규정집 색인 → `check()`/`check_file()` → Verdict 읽기 | API 키 |
| [02_factcheck_csv.py](02_factcheck_csv.py) | CSV 정답 데이터 + `Verifier` → Report/mismatches | API 키 |
| [03_database_agentic.py](03_database_agentic.py) | DB 연결 — 정돈 표(컬럼 매핑) & 에이전틱(text-to-SQL) | API 키 + `[db]` |
| [04_config_logging_progress.py](04_config_logging_progress.py) | `build_config` 세부 조정 · 로깅 · 진행상황 대시보드 | API 키 |
| [05_training_loop.py](05_training_loop.py) | 감독 학습 루프 — 데이터 생성 → 🕵 큐레이션 → 학습 핸드오프 | **없음 (GPU·키 불필요)** |
| [06_custom_model_injection.py](06_custom_model_injection.py) | 학습 어댑터 서빙 → 티어별 부분 주입 → 🚦 EvalGate 채택 | 어댑터 서빙 |

시연 데이터(규정집·성적서·참조 CSV)는 [`demo/`](demo/)에 있습니다.
전체 API·옵션·설정값은 레퍼런스 매뉴얼, 개념 설명은 README 본문 참조.
