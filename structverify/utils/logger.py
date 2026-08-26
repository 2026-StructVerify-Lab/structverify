"""
utils/logger.py — 로깅 + 중앙 설정(configure_logging)

기본(설정 안 함): 각 모듈 로거가 stdout 핸들러로 INFO 출력.
`configure_logging(...)` 호출 시: 콘솔(+선택적 파일)에 깔끔한 포맷으로 출력하고,
verbose=False면 내부 상세 로그는 숨기고 검증/에이전트 핵심 로그만 남긴다.
"""
import logging
import sys

logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

_DEFAULT_FMT = logging.Formatter(
    "[%(asctime)s] %(levelname)s %(name)s — %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

# verbose=False일 때 조용히 할 내부 모듈 (핵심 결과 로그만 남긴다)
_NOISY = (
    "structverify.utils", "structverify.retrieval", "structverify.graph",
    "structverify.storage", "structverify.preprocessing", "structverify.memory",
)

# 중앙 로깅 설정 상태
_CONF: dict = {"on": False, "level": logging.INFO, "verbose": False,
               "file": None, "handlers": []}


def _apply(logger: logging.Logger, name: str) -> None:
    """중앙 설정을 한 로거에 적용."""
    logger.handlers = list(_CONF["handlers"])
    logger.propagate = False
    # 핵심(agent/verification/core 등)은 설정 레벨, 내부 소음 모듈은 ERROR로 침묵.
    quiet = (not _CONF["verbose"]) and name.startswith(_NOISY)
    logger.setLevel(logging.ERROR if quiet else _CONF["level"])


def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger(name)
    if _CONF["on"]:
        # 중앙 설정 활성 — 새로 만들어진 로거도 동일 정책 적용
        _apply(logger, name)
        return logger
    if not logger.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(_DEFAULT_FMT)
        logger.addHandler(h)
        logger.propagate = False
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger


def configure_logging(file: str | None = None, *, level: str = "INFO",
                      verbose: bool = False) -> None:
    """StructVerify 로깅을 설정한다.

    콘솔에 로그를 출력하고, ``file`` 을 주면 그 파일에도 함께 저장한다.
    이후 생성되는 로거에도 자동 적용된다.

    Args:
        file: 로그를 함께 저장할 파일 경로 (예: ``"verification.log"``). None이면 콘솔만.
        level: 로그 레벨 — ``"INFO"`` | ``"DEBUG"`` | ``"WARNING"``.
        verbose: False(기본)면 검증·에이전트 등 **핵심 로그만**, True면 내부 상세까지.

    Example:
        >>> import structverify as sv
        >>> sv.configure_logging("verification.log")   # 콘솔 + 파일 저장
        >>> rules = sv.Ruleset.from_file("rules.pdf", provider="upstage", agent=True)
        >>> rules.check("...")   # 에이전트 검색·판정 로그가 콘솔·파일에 남는다
    """
    lvl = getattr(logging, level.upper(), logging.INFO)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    handlers: list[logging.Handler] = [console]
    if file:
        fh = logging.FileHandler(file, mode="w", encoding="utf-8")
        fh.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
        handlers.append(fh)
    _CONF.update(on=True, level=lvl, verbose=verbose, file=file, handlers=handlers)
    # 이미 생성된 structverify 로거에 즉시 적용
    for name, lg in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(lg, logging.Logger) and name.startswith("structverify"):
            _apply(lg, name)
