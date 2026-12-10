"""실제 상품 검색 표(pension_market) 시험. 임시 폴더·임시 DB(market_test)만 쓰고 끝나면 지움. 실제 hrdb·data/pension 은 건드리지 않음.
실행: .venv/bin/python pension/test_market_pipeline.py
가짜 API 응답 → market_build → market_load → 검증 규칙이 막는지 → 같은 DB 의 pension 스키마가 그대로인지
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "db"))
from db_setup import connect, get_server  # noqa: E402

PY = sys.executable
DB = "market_test"


def run(env, script, *args, expect=0):
    r = subprocess.run([PY, str(ROOT / "pension" / script), *args], env=env, capture_output=True, text=True, cwd=ROOT)
    out = (r.stdout + r.stderr).strip()
    assert r.returncode == expect, f"{script} 종료코드 {r.returncode}: {out[-500:]}"
    return out


def q(srv, sql):
    with connect(srv, DB) as c:
        return c.execute(sql).fetchone()[0]


def fake_api(tmp):
    (tmp / "api").mkdir(exist_ok=True)
    days = [f"2025{m:02d}15" for m in range(1, 13)] + ["20261110", "20261111", "20261112"]
    with open(tmp / "api/fund_rows.jsonl", "w", encoding="utf-8") as f:
        for code, name in (("F001", "시험채권펀드"), ("F002", "시험주식펀드"), ("F003", "시험TDF 2040")):
            for i, d in enumerate(days):
                f.write(json.dumps(dict(cmpyCd="C1", cmpyNm="시험운용", fndCd=code, fndNm=name, basDt=d, basprc=f"{1000 + i * 3:,}",
                                        nPptAmt="1,000,000", ofrInstNm="시험협회"), ensure_ascii=False) + "\n")
        # 같은 펀드·같은 날 중복 행은 하나로
        f.write(json.dumps(dict(cmpyCd="C1", cmpyNm="시험운용", fndCd="F001", fndNm="시험채권펀드", basDt=days[-1], basprc="1042",
                                nPptAmt="1", ofrInstNm="시험협회"), ensure_ascii=False) + "\n")
    with open(tmp / "api/kdb_rows.jsonl", "w", encoding="utf-8") as f:
        for term in ("1년", "3년"):
            f.write(json.dumps(dict(bseYm="202611", irtAlySttDt="20261101", irtAlyEndDt="20261130", prdNm="시험예금", prdJinTrmCone=term,
                                    set1Irt="3.1", set2Irt="3.2", set3Irt="3.3", set4Irt="3.4"), ensure_ascii=False) + "\n")


def main():
    srv = get_server()
    with connect(srv, "postgres") as c:
        c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
        c.execute(f"CREATE DATABASE {DB}")
    tmp = Path(tempfile.mkdtemp(prefix="market_test_"))
    env = {**os.environ, "PENSION_DATA_DIR": str(tmp), "PENSION_DB_NAME": DB}
    try:
        # 같은 DB 에 가상 pension 스키마가 있다고 치고, 끝까지 그대로인지 본다
        with connect(srv, DB) as c:
            c.execute("CREATE SCHEMA pension; CREATE TABLE pension.pension_products (fund_code text); INSERT INTO pension.pension_products VALUES ('P1'),('P2')")
        print(" 1)", run(env, "market_build.py"))
        print("    ", run(env, "market_load.py"))
        assert not (tmp / "market_build").exists(), "데이터 없을 때 파일을 쓰면 안 됨"
        fake_api(tmp)
        print(" 2)", run(env, "market_build.py"))
        print("    ", run(env, "market_load.py"))
        assert q(srv, "SELECT count(*) FROM pension_market.market_funds") == 3
        assert q(srv, "SELECT count(*) FROM pension_market.market_fund_prices") == 45
        assert q(srv, "SELECT count(*) FROM pension_market.market_rates") == 2
        assert q(srv, "SELECT last_nav FROM pension_market.market_funds WHERE fund_code='F001'") == 1042   # 같은 날 중복은 나중 행
        assert q(srv, "SELECT count(*) FROM pension_market.market_funds WHERE ret_1y IS NULL OR ret_1m IS NULL") == 0
        assert q(srv, "SELECT count(*) FROM pension_market.market_funds WHERE risk_grade IS NOT NULL") == 0
        print(" 3) 펀드 3개·기준가 45행·금리 2행, 수익률 계산됨 (통과)")
        pr = tmp / "market_build/market_fund_prices.csv"
        base = pr.read_text(encoding="utf-8-sig")
        for label, bad in (("기준가 0", base.replace("F002,2026-11-11,1039.0", "F002,2026-11-11,0")),
                           ("없는 펀드의 기준가", base + "F999,2026-11-12,1000,\n")):
            assert bad != base, label
            pr.write_text(bad, encoding="utf-8-sig")
            out = run(env, "market_load.py", expect=1)
            assert "검증 실패" in out, out
            assert q(srv, "SELECT count(*) FROM pension_market.market_fund_prices") == 45, "실패 시 이전 표가 유지돼야 함"
            print(f" 4) 주입({label}) → 적재 막힘, 이전 표 유지 (통과)")
        pr.write_text(base, encoding="utf-8-sig")
        (tmp / "api/fund_rows.jsonl").write_text("")
        (tmp / "api/kdb_rows.jsonl").write_text("")
        print(" 5)", run(env, "market_build.py"), "/", run(env, "market_load.py"))
        assert q(srv, "SELECT count(*) FROM pension_market.market_funds") == 3
        assert q(srv, "SELECT count(*) FROM pension.pension_products") == 2, "pension 스키마가 바뀜"
        assert q(srv, "SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '%staging%'") == 0
        print(" 6) 받은 데이터가 비어도 기존 표 유지, pension 스키마 그대로, staging 남지 않음 (통과)")
        print("전체 통과")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        with connect(srv, "postgres") as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")


if __name__ == "__main__":
    main()
