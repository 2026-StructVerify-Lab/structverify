# -*- coding: utf-8 -*-
"""실 Snowflake 집계값(corpus_facts.json)으로 검증용 PDF 코퍼스 대량 생성.

각 PDF는 실제 수치 + 일부 의도된 오류로 구성되고, claim별 정답 라벨을 manifest.jsonl에 남긴다.
→ 검증 벤치마크 · EvalGate eval셋 · (실제 런 시) 학습데이터 회수용. 합성 텍스트 생성 아님.

    python gen_corpus.py --facts /tmp/sv_demo/corpus_facts.json --out ./corpus --n 30
"""
import argparse, json, os, random
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont

pdfmetrics.registerFont(UnicodeCIDFont("HYSMyeongJo-Medium")); F = "HYSMyeongJo-Medium"

COMPANIES = ["글로벌무역상사", "한빛물류", "대양상사", "코리아리테일", "신성테크", "동방교역",
             "미래유통", "한강상사", "세방무역", "제일상선", "우주물산", "삼정교역"]
TITLES = ["연차보고서", "경영실적 보고서", "분기 실적 요약", "사업보고서", "재무 하이라이트", "실적 발표 자료"]


def kmoney(v_eok):
    """억 단위 값 → 표기 랜덤(억달러 / 조억)."""
    v = int(round(v_eok))
    if random.random() < 0.4 and v >= 10000:
        jo, eok = divmod(v, 10000)
        return f"{jo}조 {eok:,}억 달러" if eok else f"{jo}조 달러"
    return f"{v:,}억 달러"


def kcount(v):
    """정수 카운트 → 표기 랜덤(만/천 or 콤마)."""
    v = int(v)
    r = random.random()
    if r < 0.45 and v >= 10000:
        man = v // 10000
        rem = v % 10000
        return f"{man:,}만 {rem:,}명" if rem and random.random() < 0.3 else f"{man:,}만 명"
    return f"{v:,}명"


def kcnt_gen(v, unit):
    v = int(v)
    if random.random() < 0.4 and v >= 10000:
        return f"{v//10000:,}만 {unit}"
    return f"{v:,} {unit}"


def perturb_money(v_eok):
    return int(v_eok * random.choice([1.4, 1.6, 0.6, 1.9, 2.2]))


def perturb_count(v):
    return int(v * random.choice([1.5, 0.5, 2.0, 0.7, 1.8]))


def build_report(facts, idx, err_rate=0.22):
    """한 리포트 = (elements, claims[])  — claims는 정답 라벨 포함."""
    random.seed(1000 + idx)
    company = random.choice(COMPANIES)
    title = random.choice(TITLES)
    year = random.choice(["2021", "2022", "2023", "2024"])
    claims = []  # {section, indicator, unit, true, stated, is_error, expected, text}

    st = lambda s, l, **k: ParagraphStyle("s", fontName=F, fontSize=s, leading=l, **k)
    E = [Paragraph(company, st(20, 26, alignment=TA_CENTER)),
         Paragraph(f"{year} {title}", st(11, 15, alignment=TA_CENTER, textColor="#666")),
         Spacer(1, 14)]
    body = st(10.5, 17, alignment=TA_JUSTIFY, spaceAfter=8)
    head = st(13, 17, textColor="#1a3d6d", spaceBefore=10, spaceAfter=5)

    def claim(section, indicator, unit, true_val, render, kind):
        """render(value)→표기 문자열. 확률적으로 오류 심음."""
        is_err = random.random() < err_rate
        if is_err:
            stated = perturb_money(true_val) if kind == "money" else perturb_count(true_val)
        else:
            stated = true_val
        text = render(stated)
        claims.append(dict(section=section, indicator=indicator, unit=unit,
                           true=true_val, stated=stated, is_error=is_err,
                           expected="mismatch" if is_err else "match", text=text))
        return f"<b>{text}</b>"

    tot = facts["총괄"]
    # 섹션 후보 중 2~4개 랜덤
    sections = random.sample(["총괄", "지역", "세그먼트", "연도", "운영", "물류", "반품"],
                             k=random.randint(3, 5))

    if "총괄" in sections:
        E.append(Paragraph("1. 경영 총괄", head))
        c1 = claim("총괄", "순매출", "억 달러", tot["순매출_억"], lambda v: f"누적 순매출은 {kmoney(v)}", "money")
        c2 = claim("총괄", "고객수", "명", tot["고객수"], lambda v: f"누적 고객은 {kcount(v)}", "count")
        c3 = claim("총괄", "평균주문금액", "달러", tot["평균주문금액"], lambda v: f"건당 평균 주문금액은 {v:,}달러", "count")
        E.append(Paragraph(f"당사의 {c1}에 이르렀으며, {c2}에 달합니다. {c3}입니다.", body))
    if "지역" in sections:
        E.append(Paragraph("2. 지역별 실적", head))
        reg = random.sample(list(facts["지역"].items()), k=random.randint(2, 4))
        parts = [claim("지역", f"{name} 순매출", "억 달러", d["순매출_억"],
                       lambda v, n=name: f"{n} 순매출 {kmoney(v)}", "money") for name, d in reg]
        E.append(Paragraph("권역별로는 " + ", ".join(parts) + "를 기록했습니다.", body))
    if "세그먼트" in sections:
        E.append(Paragraph("3. 부문별 실적", head))
        seg = random.sample(list(facts["세그먼트"].items()), k=random.randint(2, 3))
        parts = [claim("세그먼트", f"{name} 순매출", "억 달러", d["순매출_억"],
                       lambda v, n=name: f"{n} 부문 {kmoney(v)}", "money") for name, d in seg]
        E.append(Paragraph("부문별 순매출은 " + ", ".join(parts) + " 입니다.", body))
    if "연도" in sections:
        E.append(Paragraph("4. 연도별 추이", head))
        yrs = random.sample(list(facts["연도"].items()), k=random.randint(2, 3))
        parts = [claim("연도", f"{y}년 순매출", "억 달러", d["순매출_억"],
                       lambda v, yy=y: f"{yy}년 {kmoney(v)}", "money") for y, d in yrs]
        E.append(Paragraph("연도별로 " + ", ".join(parts) + "를 기록했습니다.", body))
    if "운영" in sections:
        E.append(Paragraph("5. 주문 운영", head))
        st_ = facts["주문상태"]
        c = claim("운영", "완료 주문수", "건", st_.get("F", 0), lambda v: f"완료 주문은 {kcnt_gen(v,'건')}", "count")
        E.append(Paragraph(f"주문 처리 현황에서 {c}으로 집계되었습니다.", body))
    if "물류" in sections:
        E.append(Paragraph("6. 물류·배송", head))
        sm = random.choice(list(facts["배송모드"].items()))
        c = claim("물류", f"{sm[0]} 배송건수", "건", sm[1], lambda v: f"{sm[0]} 배송이 {kcnt_gen(v,'건')}", "count")
        E.append(Paragraph(f"배송 모드별로 {c}으로 가장 많이 이용되었습니다.", body))
    if "반품" in sections:
        E.append(Paragraph("7. 반품 관리", head))
        rf = facts["반품"]
        c = claim("반품", "미반품 건수", "건", rf.get("N", 0), lambda v: f"미반품 거래는 {kcnt_gen(v,'건')}", "count")
        E.append(Paragraph(f"품질 지표로 {c}으로 확인됩니다.", body))

    E.append(Spacer(1, 8))
    E.append(Paragraph("본 수치는 전사 데이터 웨어하우스에서 산출되었습니다.",
                       st(8.5, 12, textColor="#999")))
    return E, claims, company, year, title


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts", default="/tmp/sv_demo/corpus_facts.json")
    ap.add_argument("--out", default="docs/테스트자료/corpus")
    ap.add_argument("--n", type=int, default=30)
    args = ap.parse_args()
    facts = json.load(open(args.facts, encoding="utf-8"))
    os.makedirs(args.out, exist_ok=True)
    manifest = []
    total_claims = total_err = 0
    for i in range(args.n):
        E, claims, company, year, title = build_report(facts, i)
        fname = f"report_{i:02d}_{company}_{year}.pdf"
        path = os.path.join(args.out, fname)
        SimpleDocTemplate(path, pagesize=A4, topMargin=20*mm, bottomMargin=18*mm,
                          leftMargin=22*mm, rightMargin=22*mm).build(E)
        for c in claims:
            manifest.append({"pdf": fname, **c})
        total_claims += len(claims)
        total_err += sum(1 for c in claims if c["is_error"])
    with open(os.path.join(args.out, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for m in manifest:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    print(f"생성: PDF {args.n}개 → {args.out}/")
    print(f"  claim {total_claims}개 (정답 {total_claims-total_err} · 의도된 오류 {total_err})")
    print(f"  라벨: {args.out}/manifest.jsonl")


if __name__ == "__main__":
    main()
