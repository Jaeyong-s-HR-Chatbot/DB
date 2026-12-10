"""실제 퇴직연금 상품 검색 표 만들기 → data/pension/market_build/*.csv  (market_load.py 가 읽음)

실행: .venv/bin/python pension/market_build.py
입력: data/pension/api/fund_rows.jsonl, kdb_rows.jsonl (pension_fetch_api.py 가 받은 실제 공시 원본, 읽기만 함)
출력: market_funds(펀드별 최신 정보 + 기준가 이력에서 계산한 수익률) / market_fund_prices(기준가 이력) / market_rates(원리금보장 금리)
가상 퇴직연금(pension 스키마, build/) 과는 완전히 따로. 받은 데이터가 없으면 아무것도 쓰지 않고 끝냄(기존 결과 유지)
유형·위험등급·위험자산 여부는 API 에 없어 빈 칸 (나중에 분류해 채울 자리)
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pension_build import API, DATA, date8, jl, num, returns  # noqa: E402

OUT = DATA / "market_build"
FUND_SRC = "금융위원회_퇴직연금기본정보(공공데이터포털)"
RATE_SRC = "한국산업은행_퇴직연금(원리금보장)상품 금리정보(공공데이터포털)"
FUND_COLS = ["fund_code", "fund_name", "company_code", "company_name", "source_org", "product_type", "risk_grade", "risky_asset",
             "first_price_date", "last_price_date", "last_nav", "net_asset", "ret_1m", "ret_3m", "ret_1y", "ret_3y", "vol_1y", "mdd_1y", "source"]
PRICE_COLS = ["fund_code", "price_date", "nav", "net_asset"]
RATE_COLS = ["base_ym", "rate_start", "rate_end", "product_name", "term", "set1_rate", "set2_rate", "set3_rate", "set4_rate", "source"]


def write(name, rows, cols):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main():
    funds, kdb = jl(API / "fund_rows.jsonl"), jl(API / "kdb_rows.jsonl")
    if not funds and not kdb:
        print("market_build: 받은 실제 데이터 없음 → 건너뜀 (기존 결과 유지)")
        return
    prices, latest, dropped = {}, {}, 0
    for r in sorted(funds, key=lambda r: str(r.get("basDt"))):
        d, nav = date8(r.get("basDt")), num(r.get("basprc"))
        if not r.get("fndCd") or not d or nav is None or nav <= 0:   # 기준가 0 은 빈 값으로 봄 (실제 데이터에 MMF 3건)
            dropped += 1
            continue
        prices[(r["fndCd"], d)] = dict(fund_code=r["fndCd"], price_date=d, nav=nav, net_asset=num(r.get("nPptAmt")) or "")
        latest[r["fndCd"]] = r
    by = {}
    for p in sorted(prices.values(), key=lambda x: (x["fund_code"], x["price_date"])):
        by.setdefault(p["fund_code"], []).append(p)
    rows = []
    for c, r in sorted(latest.items()):
        s = by[c]
        rows.append(dict(fund_code=c, fund_name=r.get("fndNm", ""), company_code=r.get("cmpyCd", ""), company_name=r.get("cmpyNm", ""),
                         source_org=r.get("ofrInstNm", ""), product_type="", risk_grade="", risky_asset="",
                         first_price_date=s[0]["price_date"], last_price_date=s[-1]["price_date"], last_nav=s[-1]["nav"],
                         net_asset=s[-1]["net_asset"], source=FUND_SRC, **returns([(x["price_date"], x["nav"]) for x in s])))
    rates = {}
    for r in kdb:
        x = dict(base_ym=r.get("bseYm", ""), rate_start=date8(r.get("irtAlySttDt")), rate_end=date8(r.get("irtAlyEndDt")),
                 product_name=r.get("prdNm", ""), term=r.get("prdJinTrmCone", ""), source=RATE_SRC,
                 **{f"set{i}_rate": ("" if num(r.get(f"set{i}Irt")) is None else num(r.get(f"set{i}Irt"))) for i in range(1, 5)})
        if x["base_ym"] and x["product_name"]:
            rates[(x["base_ym"], x["product_name"], x["term"], x["rate_start"])] = x
    write("market_funds.csv", rows, FUND_COLS)
    write("market_fund_prices.csv", [p for c in sorted(by) for p in by[c]], PRICE_COLS)
    write("market_rates.csv", sorted(rates.values(), key=lambda x: (x["base_ym"], x["product_name"], x["term"])), RATE_COLS)
    print(f"market_build: 실제 펀드 {len(rows)}개, 기준가 {len(prices)}행(빈 값 {dropped}행 제외), 원리금보장 금리 {len(rates)}행")


if __name__ == "__main__":
    main()
