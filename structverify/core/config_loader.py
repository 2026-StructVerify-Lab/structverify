from __future__ import annotations
import os
from pathlib import Path

# .env 자동 로드 — 문서가 약속한 동작. 실행 위치(cwd)의 .env를 읽으며,
# 이미 설정된 환경변수는 덮어쓰지 않는다(override=False 기본).
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover — python-dotenv는 코어 의존성이지만 방어
    pass

# 패키지에 번들된 기본 설정 — pip 설치 후에도 항상 존재한다.
_PACKAGED_DEFAULT = Path(__file__).parent.parent / "config" / "default.yaml"
# 개발 체크아웃(backend/config/default.yaml) 오버라이드 — 있으면 우선.
_REPO_DEFAULT = Path(__file__).parent.parent.parent / "config" / "default.yaml"
_REPO_ENV = Path(__file__).parent.parent.parent / ".env"


def load_config(path: str | None = None) -> dict:
    """설정을 로드한다.

    우선순위: 명시 ``path`` → 개발 체크아웃(backend/config/default.yaml) →
    패키지 번들(structverify/config/default.yaml). 어느 것도 없으면 ``{}``.
    이 폴백 덕분에 ``pip install`` 후에도(리포 밖에서도) 기본 설정으로 동작한다.
    """
    from dotenv import load_dotenv
    # 개발 체크아웃이면 .env 자동 로드 — 없으면 조용히 무시된다.
    if _REPO_ENV.exists():
        load_dotenv(_REPO_ENV)

    import yaml
    if path is None:
        path = str(_REPO_DEFAULT if _REPO_DEFAULT.exists() else _PACKAGED_DEFAULT)
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
