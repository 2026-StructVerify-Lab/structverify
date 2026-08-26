"""StructVerify Lab v2.0 — 도메인 독립형 LLM 기반 사실검증 플랫폼

Graph + JSON 하이브리드 저장 · 2-Agent 아키텍처 · 도메인 적응형 학습 루프

공개 API:
    verify_text(text, config)                      — 텍스트 일회성 검증
    verify_document(source, source_type, config)   — URL/PDF/DOCX/TEXT 일회성 검증
    VerificationEngine(config)                     — config를 주입해 두고 재사용 (객체형)
    VerificationPipeline(config)                   — 저수준 파이프라인

[DONE] 김예슬
- 외부 사용자에게 보여줄 진입점 먼저 고정하고, 내부 모듈은 점진적으로 구현
- verify_text() / verify_document() → 내부에서 VerificationPipeline 호출
- VerificationEngine: 같은 config로 여러 번 검증하는 객체형 진입점
- 확인 사항: (1) import 가능 (2) verify_text() 실행 시 VerificationPipeline.run() 호출

[v2 - 김예슬] 지연 로딩(PEP 562):
    `import structverify` 시점에는 무거운 pipeline/deps(trafilatura·httpx·bs4 등)를
    끌어오지 않는다. 실제로 verify_text 등을 *사용*할 때 처음 로드된다.
    → import/패키지 탐지가 가볍고, 선택적 deps 없이도 import 자체는 성공.
"""

# .env 자동 로드 — `import structverify` 시점에 실행 위치의 .env를 읽는다.
# (이미 설정된 환경변수는 덮어쓰지 않음. dotenv 부재 시 조용히 스킵.)
try:
    from dotenv import load_dotenv as _load_dotenv

    _load_dotenv()
except ImportError:  # pragma: no cover
    pass


# High-level ergonomic API (structverify.api) — the "point-and-call" surface.
_API_SYMBOLS = frozenset({
    "verify",       # one-shot fact verification → Report
    "Verifier",     # reusable fact-verification engine
    "Ruleset",      # bring-your-own rulebook → conformance checking
    "DataSource",   # company data (CSV/docs) as ground truth
    "Report",       # document-level result (iterable of Result)
    "Result",       # single verified claim
    "Verdict",      # single conformance decision
    "build_config", # provider/key → full engine config
    "configure_logging",  # console/file logging setup
})

# Low-level entry points (structverify.core.pipeline).
_PIPELINE_SYMBOLS = frozenset({
    "verify_text",
    "verify_document",
    "VerificationEngine",
    "VerificationPipeline",
})

# Live progress (structverify.progress) — local web dashboard + terminal bar.
_PROGRESS_SYMBOLS = frozenset({
    "progress_dashboard",
})

# Supervised learning loop (structverify.training) — light core (no torch);
# actual QLoRA training is delegated to the [training] extra / recipe.
_TRAINING_SYMBOLS = frozenset({
    "LearningLoop", "DataCurator", "TrainDoctor", "EvalGate",
    "build_seed_dataset", "export_dataset",
})

__all__ = sorted(_API_SYMBOLS | _PIPELINE_SYMBOLS | _PROGRESS_SYMBOLS | _TRAINING_SYMBOLS)
__version__ = "0.3.4"


def __getattr__(name: str):
    # PEP 562 — resolve public symbols lazily so ``import structverify`` stays
    # light (no heavy pipeline/deps pulled until a symbol is actually used).
    if name in _API_SYMBOLS:
        from structverify import api

        return getattr(api, name)
    if name in _PIPELINE_SYMBOLS:
        from structverify.core import pipeline

        return getattr(pipeline, name)
    if name in _PROGRESS_SYMBOLS:
        from structverify import progress

        return getattr(progress, name)
    if name in _TRAINING_SYMBOLS:
        from structverify import training

        return getattr(training, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(__all__)
