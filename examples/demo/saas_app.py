"""로컬 SaaS 데모 — 규정(기준) PDF 업로드 → 검증 문서 업로드 → 준수/위반 결과.

우리가 만든 엔진 재사용: custom_docs(청킹+Upstage 임베딩) + conformance(준수판정).
sv_platform 의 /verify 패턴을 참고하되, DB·인증 없이 로컬에서 바로 뜨는 자립형.

실행:
    cd backend && PYTHONPATH=. python3 -m uvicorn examples.demo.saas_app:app --port 8000
    브라우저 → http://localhost:8000
"""
import os
import re
import tempfile

from dotenv import load_dotenv
from fastapi import FastAPI, Form, UploadFile
from fastapi.responses import HTMLResponse

load_dotenv()

from structverify.retrieval.chunking import read_document
from structverify.retrieval.custom_docs_source import CustomDocsDataSource
from structverify.verification.conformance import judge_conformance

CFG = {"llm": {"provider": "upstage"}}
UP_DIR = os.path.join(tempfile.gettempdir(), "sv_saas_uploads")
os.makedirs(UP_DIR, exist_ok=True)

app = FastAPI(title="StructVerify 규정 준수 검사 (로컬 데모)")

# 서버 메모리 상태 (데모용 — 단일 규정 세트)
STATE: dict = {"ds": None, "name": None, "chunks": 0}


def _page(rules_status: str = "", results_html: str = "") -> str:
    verify_disabled = "" if STATE["ds"] else "disabled"
    return f"""<!doctype html><html lang=ko><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>규정 준수 검사</title><style>
body{{font-family:system-ui,sans-serif;max-width:820px;margin:24px auto;padding:0 16px;color:#1a1a2e}}
h1{{font-size:20px}} h2{{font-size:15px;margin-top:28px;border-left:3px solid #5b5be0;padding-left:8px}}
.card{{border:1px solid #e0e0ec;border-radius:10px;padding:16px;margin:10px 0;background:#fafaff}}
button{{background:#5b5be0;color:#fff;border:0;border-radius:8px;padding:9px 16px;cursor:pointer;font-size:14px}}
button:disabled{{background:#bbb;cursor:not-allowed}}
textarea{{width:100%;box-sizing:border-box;min-height:110px;font-family:ui-monospace,monospace;font-size:13px}}
input[type=file]{{font-size:13px}} .status{{color:#2a8c4a;font-size:13px}}
table{{border-collapse:collapse;width:100%;font-size:13px;margin-top:8px}}
td,th{{border:1px solid #e0e0ec;padding:7px 9px;text-align:left;vertical-align:top}}
.ok{{color:#2a8c4a;font-weight:600}} .bad{{color:#d13438;font-weight:600}} .unk{{color:#888}}
small{{color:#888}}</style></head><body>
<h1>🔍 규정 준수 검사 <small>(로컬 데모 · Upstage 임베딩)</small></h1>

<h2>① 기준 규정 업로드 (정답 데이터)</h2>
<div class=card>
  <form action=/upload_rules method=post enctype=multipart/form-data>
    <p><small>규정/기준 문서 (PDF · txt · md) — 조항·수치 한도가 담긴 파일</small></p>
    <input type=file name=file accept=".pdf,.txt,.md" required>
    <button type=submit>업로드 + 임베딩 색인</button>
  </form>
  <p class=status>{rules_status}</p>
</div>

<h2>② 검증 문서 제출 (시험성적서·신청서)</h2>
<div class=card>
  <form action=/verify method=post enctype=multipart/form-data>
    <p><small>측정/신청 내용을 붙여넣거나 파일 업로드 (한 줄 = 한 항목)</small></p>
    <textarea name=text placeholder="예)&#10;본 제품 납(Pb) 검출량 25㎍/g&#10;총호기성생균수 1500 CFU/g" {verify_disabled}></textarea>
    <p><small>또는 파일:</small> <input type=file name=file accept=".pdf,.txt,.md" {verify_disabled}></p>
    <button type=submit {verify_disabled}>검증 실행</button>
  </form>
</div>
{results_html}
</body></html>"""


@app.get("/", response_class=HTMLResponse)
async def home():
    status = (f"현재 기준: <b>{STATE['name']}</b> · {STATE['chunks']}개 조항 색인됨 ✅"
              if STATE["ds"] else "아직 기준 규정이 없습니다. 먼저 업로드하세요.")
    return _page(status)


@app.post("/upload_rules", response_class=HTMLResponse)
async def upload_rules(file: UploadFile):
    path = os.path.join(UP_DIR, file.filename)
    with open(path, "wb") as f:
        f.write(await file.read())
    ds = CustomDocsDataSource(docs_path=path, chunk_size=120, embedding={"provider": "upstage"})
    n = await ds.build_index()
    STATE.update(ds=ds, name=file.filename, chunks=n)
    return _page(f"'{file.filename}' 색인 완료 — <b>{n}개 조항</b> Upstage 임베딩 ✅")


@app.post("/verify", response_class=HTMLResponse)
async def verify(text: str = Form(""), file: UploadFile | None = None):
    ds = STATE["ds"]
    if ds is None:
        return _page("먼저 기준 규정을 업로드하세요.")
    # 검증 대상 텍스트 확보 (파일 우선)
    doc = text or ""
    if file is not None and file.filename:
        p = os.path.join(UP_DIR, "verify_" + file.filename)
        with open(p, "wb") as f:
            f.write(await file.read())
        doc = read_document(p)
    # 한 줄 = 한 항목 — 숫자 + 측정단위가 있는 줄만 (성적서 번호·날짜 등 헤더는 건너뜀)
    _unit = re.compile(r"㎍/?g|μg/?g|mg/?kg|CFU|개/?g|ppm|㎎|㎍|㎖|%|℃")
    lines = [
        ln.strip() for ln in doc.splitlines()
        if ln.strip() and any(c.isdigit() for c in ln) and _unit.search(ln)
    ]

    rows = []
    for ln in lines:
        cands = await ds.search_catalog(ln, top_k=5)
        arts = []
        for c in cands:
            ev = await ds.fetch_evidence(c["id"])
            if ev and ev.get("text"):
                arts.append(ev["text"])
        r = await judge_conformance(ln, "\n---\n".join(arts), CFG)
        v = r.get("verdict")
        cls, label = {"compliant": ("ok", "✅ 적합"),
                      "violation": ("bad", "⛔ 부적합")}.get(v, ("unk", "❓ 판단불가"))
        rv, cv, u = r.get("rule_value"), r.get("claim_value"), r.get("unit") or ""
        cmp = f"측정 {cv}{u} vs 기준 {rv}{u}" if rv is not None and cv is not None else "-"
        rows.append(f"<tr><td>{ln}</td><td class={cls}>{label}</td>"
                    f"<td>{r.get('applicable_article') or '-'}<br><small>{cmp}</small></td>"
                    f"<td><small>{(r.get('explanation') or '')[:120]}</small></td></tr>")

    n_bad = sum("bad" in row for row in rows)
    results = (f"<h2>검증 결과 <small>(기준: {STATE['name']})</small></h2>"
               f"<p>총 {len(rows)}항목 · <span class=bad>부적합 {n_bad}</span></p>"
               "<table><tr><th>항목</th><th>판정</th><th>근거 조항</th><th>사유</th></tr>"
               + "".join(rows) + "</table>") if rows else "<p>검증할 항목(숫자 포함 줄)이 없습니다.</p>"
    status = f"현재 기준: <b>{STATE['name']}</b> · {STATE['chunks']}개 조항 ✅"
    return _page(status, results)
