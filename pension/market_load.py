"""실제 퇴직연금 상품 검색 표 적재: data/pension/market_build/*.csv → hrdb 의 pension_market 스키마. 검증을 통과해야만 교체.

실행: .venv/bin/python pension/market_load.py
  1) pension_market_staging 에 표 3개를 새로 만들고 적재 → 2) 행 수·기준가·연결 검증 → 3) 통과하면 한 트랜잭션에서 교체
가상 퇴직연금(pension 스키마)·다른 스키마는 건드리지 않음. 입력이 없거나 비어 있으면 아무것도 하지 않고 끝냄(기존 표 유지)
환경변수 PENSION_DB_NAME 로 다른 DB 에 적재 가능(시험용), PENSION_DATA_DIR 로 입력 폴더 변경
"""
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "db"))
from db_setup import connect, get_server  # noqa: E402

DATA = Path(os.environ.get("PENSION_DATA_DIR") or ROOT / "data" / "pension")
BUILD = DATA / "market_build"
DB = os.environ.get("PENSION_DB_NAME") or "hrdb"
SCHEMA = "pension_market"

TABLES = {  # 표: (설명, DDL 열, CSV 열 순서)
    "market_funds": ("실제 퇴직연금 펀드 (금융위원회 공시, 공공데이터포털). 수익률(ret_*)·변동성·최대낙폭은 기준가 이력에서 계산. 유형·위험등급·위험자산은 API 에 없어 비어 있음. 추천·평가 아님",
        "fund_code text PRIMARY KEY, fund_name text, company_code text, company_name text, source_org text, product_type text, risk_grade integer, "
        "risky_asset text, first_price_date date, last_price_date date, last_nav numeric, net_asset numeric, "
        "ret_1m numeric, ret_3m numeric, ret_1y numeric, ret_3y numeric, vol_1y numeric, mdd_1y numeric, source text",
        ["fund_code", "fund_name", "company_code", "company_name", "source_org", "product_type", "risk_grade", "risky_asset",
         "first_price_date", "last_price_date", "last_nav", "net_asset", "ret_1m", "ret_3m", "ret_1y", "ret_3y", "vol_1y", "mdd_1y", "source"]),
    "market_fund_prices": ("실제 퇴직연금 펀드 기준일별 기준가·순자산 (받은 날짜 전부 누적)",
        "fund_code text NOT NULL, price_date date NOT NULL, nav numeric NOT NULL, net_asset numeric, PRIMARY KEY (fund_code, price_date)",
        ["fund_code", "price_date", "nav", "net_asset"]),
    "market_rates": ("원리금보장 상품 금리 (한국산업은행 공시, 연 %). set1~4 의 뜻은 실제 응답으로 확인 필요",
        "base_ym text NOT NULL, rate_start date, rate_end date, product_name text NOT NULL, term text, "
        "set1_rate numeric, set2_rate numeric, set3_rate numeric, set4_rate numeric, source text",
        ["base_ym", "rate_start", "rate_end", "product_name", "term", "set1_rate", "set2_rate", "set3_rate", "set4_rate", "source"]),
}
CHECKS = [  # (이름, 위반 행을 세는 SQL — 0 이어야 통과)
    ("기준가 <= 0", "SELECT count(*) FROM {s}.market_fund_prices WHERE nav <= 0"),
    ("기준가의 펀드가 펀드 표에 없음", "SELECT count(*) FROM {s}.market_fund_prices x LEFT JOIN {s}.market_funds p USING (fund_code) WHERE p.fund_code IS NULL"),
    ("펀드에 기준가가 없음", "SELECT count(*) FROM {s}.market_funds p WHERE NOT EXISTS (SELECT 1 FROM {s}.market_fund_prices x WHERE x.fund_code = p.fund_code)"),
    # 실제 데이터는 몇 달씩 빠진 구간이 있어(현대해상 1~2월 등) 7일 이내로 이어진 가격끼리만 비교
    ("기준가 일일 변동 30% 초과", "SELECT count(*) FROM (SELECT nav / nullif(lag(nav) OVER w, 0) - 1 AS r, price_date - lag(price_date) OVER w AS gap "
                                "FROM {s}.market_fund_prices WINDOW w AS (PARTITION BY fund_code ORDER BY price_date)) q WHERE gap <= 7 AND abs(r) > 0.30"),
    ("금리 행 중복", "SELECT count(*) FROM (SELECT 1 FROM {s}.market_rates GROUP BY base_ym, product_name, term, rate_start HAVING count(*) > 1) q"),
    ("금리가 0~20% 밖", "SELECT count(*) FROM {s}.market_rates WHERE least(set1_rate, set2_rate, set3_rate, set4_rate) < 0 OR greatest(set1_rate, set2_rate, set3_rate, set4_rate) > 20"),
]


def nrows(p):
    with open(p, encoding="utf-8-sig") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def main():
    need = [BUILD / f"{t}.csv" for t in TABLES]
    if any(not p.exists() for p in need) or nrows(BUILD / "market_funds.csv") + nrows(BUILD / "market_rates.csv") <= 0:
        print(f"market_load: 실제 상품 데이터 없음 → 건너뜀 ({SCHEMA} 그대로)")
        return
    S = f"{SCHEMA}_staging"
    with connect(get_server(), DB) as con:
        con.execute(f"DROP SCHEMA IF EXISTS {S} CASCADE")
        con.execute(f"CREATE SCHEMA {S}")
        for t, (desc, ddl, cols) in TABLES.items():
            con.execute(f"CREATE TABLE {S}.{t} ({ddl})")
            con.execute(f"COMMENT ON TABLE {S}.{t} IS '{desc.replace(chr(39), chr(39) * 2)}'")  # COMMENT 는 값 자리표시자를 못 씀
            with con.cursor() as cur, open(BUILD / f"{t}.csv", encoding="utf-8-sig") as f:
                next(f)  # 머리글
                with cur.copy(f"COPY {S}.{t} ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
                    while chunk := f.read(1 << 20):
                        cp.write(chunk)
        errs = []
        for t in TABLES:
            got, want = con.execute(f"SELECT count(*) FROM {S}.{t}").fetchone()[0], nrows(BUILD / f"{t}.csv")
            if got != want:
                errs.append(f"{t}: 적재 {got} != 파일 {want}")
        for name, sql in CHECKS:
            n = con.execute(sql.format(s=S)).fetchone()[0]
            if n:
                errs.append(f"{name}: {n}건")
        if errs:
            con.execute(f"DROP SCHEMA {S} CASCADE")
            print(f"market_load: 검증 실패 → 이전 {SCHEMA} 유지\n  - " + "\n  - ".join(errs))
            sys.exit(1)
        with con.transaction():
            con.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
            con.execute(f"ALTER SCHEMA {S} RENAME TO {SCHEMA}")
            con.execute(f"COMMENT ON SCHEMA {SCHEMA} IS '실제 퇴직연금 상품 검색용 공시 데이터(금융위원회·한국산업은행). 가상 퇴직연금(pension)과 별개 (market_load.py)'")
        cnt = {t: con.execute(f"SELECT count(*) FROM {SCHEMA}.{t}").fetchone()[0] for t in TABLES}
    print("market_load: " + ", ".join(f"{t.replace('market_', '')} {n}" for t, n in cnt.items()))


if __name__ == "__main__":
    main()
