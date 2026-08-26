"""Unit tests for the ergonomic public API (structverify.api).

Pure logic — no network / LLM. Covers the result objects' boolean semantics,
the config builder, and lazy public-symbol resolution.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

import structverify as sv
import structverify.agent.conformance_agent as ca
from structverify.api import DataSource, Report, Result, Verdict, build_config


# ── public surface ───────────────────────────────────────────────────────────

def test_public_symbols_resolve_lazily():
    for name in ["verify", "Verifier", "Ruleset", "Report", "Result", "Verdict", "build_config"]:
        assert hasattr(sv, name), name
    # union of ergonomic + low-level entry points
    assert {"verify", "Ruleset", "verify_text", "VerificationEngine"} <= set(sv.__all__)


# ── Result ───────────────────────────────────────────────────────────────────

def test_result_boolean_semantics():
    m = Result("match", "주장A", "근거", 0.98, 64.2, "KOSIS", "%")
    x = Result("mismatch", "주장B", "틀림", 0.9, 10.0, "KOSIS", "%")
    u = Result("unverifiable", "주장C", None, 0.0, None, None, None)

    assert bool(m) is True and m.ok and m.is_match
    assert bool(x) is False and x.is_mismatch and not x.ok
    assert bool(u) is False and u.is_unverifiable and not u.ok


def test_result_from_schema_like_object():
    res = NS(
        verdict=NS(value="mismatch"),
        explanation="값 불일치",
        confidence=0.87,
        evidence=NS(official_value=100.0, source_name="KOSIS", unit="명"),
    )
    claim = NS(claim_text="출생아 수는 200명이다")
    r = Result._from(res, claim)
    assert r.verdict == "mismatch" and not r.ok
    assert r.claim == "출생아 수는 200명이다"
    assert r.value == 100.0 and r.source == "KOSIS" and r.unit == "명"


# ── Report ───────────────────────────────────────────────────────────────────

def _report():
    return Report([
        Result("match", "A", "", 0.9, 1, "s", "u"),
        Result("mismatch", "B", "", 0.9, 2, "s", "u"),
        Result("unverifiable", "C", "", 0.0, None, None, None),
    ])


def test_report_keeps_all_results_including_mismatch():
    # Regression: a mismatch Result is *falsy*; it must never be filtered out.
    rep = _report()
    assert len(rep) == 3
    assert [r.verdict for r in rep] == ["match", "mismatch", "unverifiable"]


def test_report_boolean_and_buckets():
    rep = _report()
    assert rep.ok is False and bool(rep) is False        # has a mismatch
    assert len(rep.matches) == 1
    assert len(rep.mismatches) == 1
    assert len(rep.unverifiable) == 1

    clean = Report([Result("match", "A", "", 1.0, 1, "s", "u")])
    assert clean.ok and bool(clean) and clean.all_match

    only_unverifiable = Report([Result("unverifiable", "A", "", 0.0, None, None, None)])
    assert only_unverifiable.ok            # no mismatch → ok
    assert not only_unverifiable.all_match  # …but nothing positively confirmed


def test_report_indexing_and_to_dict():
    rep = _report()
    assert rep[0].verdict == "match"
    d = rep.to_dict()
    assert d["total"] == 3 and d["mismatches"] == 1 and d["ok"] is False
    assert len(d["results"]) == 3


# ── Verdict ──────────────────────────────────────────────────────────────────

def test_verdict_boolean_semantics():
    c = Verdict("compliant", "문장", None, 100.0, 80.0, "mg/kg", "ok")
    v = Verdict("violation", "문장", "제3조", 100.0, 120.0, "mg/kg", "초과")
    u = Verdict("unverifiable", "문장", None, None, None, None, "")

    assert bool(c) and c.compliant and c.ok and not c.violated
    assert not bool(v) and v.violated and not v.ok and not v.compliant
    assert u.is_unverifiable and not u.compliant and not u.violated


def test_verdict_from_dict_and_to_dict():
    d = {
        "verdict": "violation", "applicable_article": "제3조 (총납)",
        "rule_value": 100.0, "claim_value": 120.0, "unit": "mg/kg",
        "explanation": "상한 초과",
    }
    v = Verdict._from(d, "총납 120mg/kg")
    assert v.violated and v.article == "제3조 (총납)"
    assert v.rule_value == 100.0 and v.claim_value == 120.0
    out = v.to_dict()
    assert out["compliant"] is False and out["claim"] == "총납 120mg/kg"


# ── ConformanceAgent (ReAct loop) ────────────────────────────────────────────

class _FakeDocsDS:
    """A tiny custom_docs-like source: query → candidate ids → article text."""

    def __init__(self, articles: dict, routing):
        self._articles = articles          # id → text
        self._routing = routing            # fn(query) -> list[id]
        self.queries: list[str] = []

    async def search_catalog(self, query, top_k=5):
        self.queries.append(query)
        return [{"id": i} for i in self._routing(query)[:top_k]]

    async def fetch_evidence(self, cid):
        return {"text": self._articles.get(cid)}


def _run_async(coro):
    return asyncio.run(coro)


def test_conformance_agent_finishes_immediately_when_decisive(monkeypatch):
    async def fake_judge(statement, corpus, config, votes=3):
        return {"verdict": "violation", "applicable_article": "제3조",
                "rule_value": 20, "claim_value": 30, "unit": "㎍/g", "explanation": "초과"}

    monkeypatch.setattr(ca, "judge_conformance", fake_judge)
    ds = _FakeDocsDS({"a": "제3조 …"}, routing=lambda q: ["a"])
    agent = ca.ConformanceAgent(ds, {"llm": {}}, max_iters=3, top_k=1)

    result = _run_async(agent.check("납 30㎍/g"))
    assert result["verdict"] == "violation"
    assert result["iterations"] == 1           # no replan needed
    assert len(ds.queries) == 1


def test_conformance_agent_replans_until_it_finds_the_article(monkeypatch):
    # 1st search retrieves the wrong article → unverifiable; after the query is
    # reformulated to mention 나트륨, the 2nd search finds the right one.
    articles = {"wrong": "제1조 근로시간 40시간", "right": "제14조 나트륨 120mg 이하"}

    def routing(q):
        return ["right"] if "나트륨" in q else ["wrong"]

    async def fake_judge(statement, corpus, config, votes=3):
        if "나트륨" in corpus:
            return {"verdict": "violation", "applicable_article": "제14조",
                    "rule_value": 120, "claim_value": 200, "unit": "mg", "explanation": "초과"}
        return {"verdict": "unverifiable", "explanation": "적용 조항 없음"}

    monkeypatch.setattr(ca, "judge_conformance", fake_judge)
    ds = _FakeDocsDS(articles, routing=routing)
    agent = ca.ConformanceAgent(ds, {"llm": {}}, max_iters=3, top_k=1)

    async def fake_reformulate(statement, tried, snippets):
        return "나트륨 함량 기준"

    monkeypatch.setattr(agent, "_reformulate", fake_reformulate)

    result = _run_async(agent.check("과자의 소금 성분은 200mg이다"))
    assert result["verdict"] == "violation"     # eventually decisive
    assert result["iterations"] == 2            # took a replan to get there
    assert ds.queries[0] != ds.queries[1]       # actually searched differently


def test_conformance_agent_gives_up_after_max_iters(monkeypatch):
    async def fake_judge(statement, corpus, config, votes=3):
        return {"verdict": "unverifiable", "explanation": "못 찾음"}

    monkeypatch.setattr(ca, "judge_conformance", fake_judge)
    ds = _FakeDocsDS({"a": "무관 조항"}, routing=lambda q: ["a"])
    agent = ca.ConformanceAgent(ds, {"llm": {}}, max_iters=2, top_k=1)

    async def fake_reformulate(statement, tried, snippets):
        return f"다른 검색어 {len(tried)}"

    monkeypatch.setattr(agent, "_reformulate", fake_reformulate)

    result = _run_async(agent.check("애매한 문장"))
    assert result["verdict"] == "unverifiable"
    assert result["iterations"] == 2            # bounded by max_iters


# ── build_config ─────────────────────────────────────────────────────────────

def test_build_config_injects_provider_and_key():
    cfg = build_config(provider="upstage", api_key="up_TEST", tolerance=2.0)
    assert cfg["llm"]["provider"] == "upstage"
    assert cfg["llm"]["_direct_api_key"] == "up_TEST"
    assert cfg["embedding"]["provider"] == "upstage"
    assert cfg["embedding"]["_direct_api_key"] == "up_TEST"
    assert cfg["verification"]["tolerance_percent"] == 2.0


def test_build_config_does_not_leak_key_across_providers():
    # Different embedding provider → LLM key must NOT be reused for embeddings.
    cfg = build_config(provider="openai", api_key="sk-1", embedding_provider="upstage")
    assert cfg["embedding"]["provider"] == "upstage"
    assert "_direct_api_key" not in cfg["embedding"]


# ── DataSource (company data) ────────────────────────────────────────────────

def test_datasource_csv_overlay_into_config():
    cfg = build_config(provider="upstage", data=DataSource.csv("budget.csv"))
    ds = cfg["data_sources"]
    assert ds["enabled"] == ["custom_csv"]
    assert ds["default_source"] == "custom_csv"
    assert ds["custom_csv"]["csv_path"] == "budget.csv"


def test_datasource_string_path_is_inferred():
    assert DataSource._coerce("x.csv").name == "custom_csv"
    assert DataSource._coerce("rules.pdf").name == "custom_docs"
    assert DataSource._coerce(None) is None
    with pytest.raises(ValueError):
        DataSource._coerce("mystery.bin")


def test_datasource_docs_inherits_embedding_config():
    cfg = build_config(provider="upstage", api_key="up_K", data=DataSource.docs("policies/"))
    docs_cfg = cfg["data_sources"]["custom_docs"]
    # docs search needs an embedding provider — it should inherit the engine's.
    assert docs_cfg["embedding"]["provider"] == "upstage"
    assert docs_cfg["docs_path"] == "policies/"


def test_datasource_column_mapping():
    ds = DataSource.csv("t.csv", columns={"value": "amount", "operator": "op"})
    assert ds.config["column_mapping"] == {"value": "amount", "operator": "op"}


def test_verifier_accepts_data_kwarg():
    v = sv.Verifier(provider="upstage", api_key="k", data="ref.csv")
    assert v.config["data_sources"]["enabled"] == ["custom_csv"]


def test_build_config_does_not_mutate_datasource_across_calls():
    # Regression: _overlay() must copy the DataSource config, else build_config's
    # setdefault leaks the first call's embedding provider/key into later calls.
    ds = DataSource.docs("company.pdf")
    build_config(provider="upstage", api_key="A", data=ds)
    c2 = build_config(provider="openai", api_key="B", data=ds)
    assert "embedding" not in ds.config                       # user object untouched
    assert c2["data_sources"]["custom_docs"]["embedding"]["provider"] == "openai"


def test_build_config_reuses_key_when_embedding_provider_equals_provider():
    # Regression: passing the same embedding_provider must still inject the key.
    cfg = build_config(provider="upstage", api_key="A", embedding_provider="upstage")
    assert cfg["embedding"]["_direct_api_key"] == "A"


def test_build_config_model_override():
    # A single requested model must reach LLMClient, which resolves per tier
    # from config["llm"]["models"] (heavy/light/structured) — not config["model"].
    cfg = build_config(provider="upstage", model="solar-pro3")
    assert cfg["llm"]["models"] == {
        "heavy": "solar-pro3", "light": "solar-pro3", "structured": "solar-pro3",
    }
