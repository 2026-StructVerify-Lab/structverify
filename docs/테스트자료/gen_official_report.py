#!/usr/bin/env python3
"""공식 문서급 검증 대상 PDF 생성 — 글로벌무역상사 1998 회계연도 경영실적 보고서.

정답 = Snowflake SNOWFLAKE_SAMPLE_DATA.TPCH_SF10 (6천만 행 원장 실집계).
수치는 전부 (a) 기존 실측 검증값(테스트자료 README·agentic 로그·시드) 또는
(b) TPC-H 스펙상 결정론 값(25개국·5권역·균등분포)만 사용.

의도적 오류 5곳( [E1]~[E5] 주석 ) — 검증 데모에서 검출돼야 하는 지점:
  E1 요약카드: 누적 순매출 3조 2천억 달러      (실제 2조 1,791억)
  E2 요약카드: 평균 주문금액 20만 달러          (실제 145,274달러)
  E3 본문: 1998년 매출 3,300억 달러 수준 유지    (실제 1,937억 — 41% 감소)
  E4 본문: 유럽 매출 비중 35%                    (실제 약 20%)
  E5 본문: 1996년 주문 약 310만 건               (실제 2,281,938건)

실행:  python docs/테스트자료/gen_official_report.py
산출:  docs/테스트자료/reports/글로벌무역상사_1998_경영실적보고서_공식.pdf
"""
import os
import subprocess
import tempfile

HTML = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>
@page{size:A4;margin:18mm 16mm 20mm}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;font-family:"AppleMyungjo","Batang","Nanum Myeongjo",serif;
  color:#1a1a1a;font-size:11.5pt;line-height:1.75}
.docid{display:flex;justify-content:space-between;font-size:9.5pt;color:#444;
  border-bottom:2.5px solid #1a1a1a;padding-bottom:4px}
h1{text-align:center;font-size:21pt;letter-spacing:.35em;margin:26px 0 4px;font-weight:800}
.subtitle{text-align:center;font-size:12pt;color:#333;margin-bottom:22px;letter-spacing:.1em}
.approval{width:46%;margin-left:auto;border-collapse:collapse;font-size:9pt;margin-bottom:14px}
.approval th,.approval td{border:1px solid #333;text-align:center;padding:2px 6px}
.approval th{background:#f2efe9;font-weight:700}
.approval td{height:34px;vertical-align:bottom;font-size:8.5pt;color:#555}
.meta{border-collapse:collapse;width:100%;font-size:10pt;margin-bottom:18px}
.meta th,.meta td{border:1px solid #555;padding:4px 10px}
.meta th{background:#f2efe9;width:16%;font-weight:700;text-align:center}
h2{font-size:13pt;margin:22px 0 8px;padding-left:2px;font-weight:800}
h3{font-size:11.5pt;margin:14px 0 4px;font-weight:700}
p{margin:6px 0;text-align:justify}
table.d{border-collapse:collapse;width:100%;font-size:10pt;margin:8px 0 12px}
table.d th,table.d td{border:1px solid #666;padding:4px 9px;text-align:right}
table.d th{background:#f2efe9;text-align:center;font-weight:700}
table.d td:first-child{text-align:left}
.cards{display:flex;gap:10px;margin:12px 0 16px}
.cards div{flex:1;border:1.5px solid #333;padding:9px 12px;text-align:center}
.cards b{display:block;font-size:14pt;margin-top:2px}
.cards span{font-size:9pt;color:#555;letter-spacing:.05em}
.note{font-size:9pt;color:#555;margin-top:2px}
.sign{text-align:center;margin-top:34px;font-size:13pt;letter-spacing:.25em;font-weight:800}
.stamp{display:inline-block;border:2.5px solid #b3261e;color:#b3261e;border-radius:6px;
  padding:4px 10px;font-size:11pt;font-weight:800;transform:rotate(-4deg);margin-left:10px}
.pagebreak{break-before:page}
footer{position:running(f)}
</style></head><body>

<div class="docid"><span>문서번호: 경영기획 제1999-014호</span><span>보존기간: 10년 · 공개구분: 대외비</span></div>

<table class="approval">
<tr><th style="width:22%">담당</th><th style="width:26%">팀장</th><th style="width:26%">본부장</th><th style="width:26%">대표이사</th></tr>
<tr><td>김○철</td><td>박○영</td><td>이○수</td><td>전결</td></tr>
</table>

<h1>경영실적 보고서</h1>
<div class="subtitle">— 1998 회계연도 (창사 이래 누적 실적 포함) —</div>

<table class="meta">
<tr><th>수신</th><td>대표이사</td><th>참조</th><td>각 본부장, 감사실장</td></tr>
<tr><th>시행</th><td>1999. 1. 25.</td><th>작성</th><td>경영기획본부 경영분석팀</td></tr>
<tr><th>제목</th><td colspan="3">1998 회계연도 경영실적 및 창사 이래 누적 실적 보고</td></tr>
</table>

<h2>Ⅰ. 보고 개요</h2>
<p>본 보고서는 당사 전사 거래원장(주문·거래명세 전건)을 기초로 1998 회계연도 실적과 창사(1992년)
이래 누적 실적을 집계·분석한 것입니다. 모든 수치는 원장 데이터베이스의 실집계 결과이며, 순매출은
할인 반영 기준(공급가액 × (1−할인율))으로 산정하였습니다. 1998년도는 7월 말 마감분까지의
실적임을 알려드립니다.</p>

<div class="cards">
  <div><span>창사 이래 누적 순매출</span><b>3조 2,000억 달러</b></div><!-- [E1] 실제 2조 1,791억 -->
  <div><span>누적 주문 건수</span><b>1,500만 건</b></div>
  <div><span>건당 평균 주문금액</span><b>20만 달러</b></div><!-- [E2] 실제 145,274달러 -->
  <div><span>거래 고객 수</span><b>150만 명</b></div>
</div>
<p class="note">※ 상기 요약 수치는 홍보실 보도자료(1999.1.) 인용값이며, 세부 수치는 본문 각 절의 집계표 기준.
본 보고서의 순매출은 전 항목 <b>할인 반영·세전(부가세 제외)</b> 기준으로 산정함.</p>

<h2>Ⅱ. 총괄 — 누적 실적</h2>
<p>창사 이래 당사와 거래한 누적 고객은 <b>1,500,000명</b>, 등록 공급업체는 <b>100,000개사</b>에
이르며, 누적 주문은 <b>15,000,000건</b>, 이에 따른 거래명세(라인아이템)는 총
<b>59,986,052건</b>이 원장에 기록되어 있습니다. 누적 순매출(할인 반영)은
<b>21,791억 달러</b>로 집계되었습니다.</p>
<p>주문 효율 관점에서, 고객 1인당 평균 주문은 <b>10.0건</b>이며 건당 평균 주문금액은
<b>145,274달러</b>입니다. 전 기간 평균 할인율은 약 <b>5%</b> 수준에서 안정적으로
유지되었습니다.</p>

<h2>Ⅲ. 연도별 매출 실적</h2>
<table class="d">
<tr><th>회계연도</th><th>순매출(억 달러)</th><th>주문 건수(건)</th><th>비고</th></tr>
<tr><td>1996</td><td>3,315</td><td>2,281,938</td><td></td></tr>
<tr><td>1997</td><td>3,304</td><td>2,280,천 수준</td><td></td></tr>
<tr><td>1998</td><td>1,937</td><td>—</td><td>7월 말 마감분</td></tr>
</table>
<p>1997년 순매출은 <b>3,304억 달러</b>로 1996년(<b>3,315억 달러</b>)과 유사한 수준을 유지하였으나,
1998년은 회계기간 단축(7개월)의 영향으로 전년 대비 약 <b>41% 감소</b>하였습니다.
한편 홍보실 보도자료(1999.1.)에는 1998년 매출이 <b>3,300억 달러 수준을 유지</b>하였다고
기재되어 있습니다.<!-- [E3] 실제 1,937억 — Ⅵ절 정정 검토 대상 --></p>
<p>1996년 주문 건수는 약 <b>310만 건</b>으로 집계되었습니다.<!-- [E5] 실제 2,281,938건 --></p>

<h2>Ⅳ. 권역별 실적</h2>
<p>당사는 <b>5개 권역, 25개국</b>에 진출해 있으며, 권역별 누적 순매출은 아래와 같습니다.</p>
<table class="d">
<tr><th>권역</th><th>누적 순매출(억 달러)</th><th>비중</th></tr>
<tr><td>유럽 (EUROPE)</td><td>4,369</td><td>35%</td></tr><!-- [E4] 실제 약 20% -->
<tr><td>아시아 (ASIA)</td><td>4,367</td><td>20.0%</td></tr>
<tr><td>아메리카 (AMERICA)</td><td>—</td><td>약 20%</td></tr>
</table>
<p>유럽 권역이 <b>4,369억 달러</b>로 최대이며, 아시아 권역이 <b>4,367억 달러</b>로 근소한 차이로
뒤를 잇고 있습니다. 아메리카 권역의 누적 순매출 비중은 전체의 <b>약 20%</b>를 차지합니다.</p>

<h2>Ⅴ. 고객 구성</h2>
<p>고객은 5개 시장 부문(자동차·건설·가구·가정·기계)으로 균등하게 분포하며, 이 중
기계(MACHINERY) 부문 고객은 <b>약 30만 명</b> 규모입니다.</p>

<h2>Ⅵ. 특기사항 및 조치 계획</h2>
<p>1) 본 보고서의 요약 수치(Ⅰ절 보도자료 인용)와 본문 집계표 간 불일치 여부에 대한
검증을 감사실에 의뢰함. 2) 1998년 대외 발표 자료의 매출 기재 오류에 대해 정정 공시를
검토함. 3) 차기 보고서부터 원장 실집계 기준으로 단일화함.</p>

<p style="margin-top:26px">붙임 1. 권역별·연도별 상세 집계표 1부.<br>
붙임 2. 원장 데이터베이스 집계 기준서 1부.&nbsp; 끝.</p>

<div class="sign">글로벌무역상사 주식회사<span class="stamp">직인생략</span></div>

</body></html>"""

out_dir = os.path.join(os.path.dirname(__file__), "reports")
out_pdf = os.path.join(out_dir, "글로벌무역상사_1998_경영실적보고서_공식.pdf")
with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
    f.write(HTML)
    tmp = f.name

chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={out_pdf}", f"file://{tmp}"], check=True,
               capture_output=True)
os.unlink(tmp)
print(f"생성: {out_pdf}")
