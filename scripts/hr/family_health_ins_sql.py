r"""가족 건강보험 자격 칸을 이미 띄운 hrdb에 넣는 패치 SQL 만들기 → deploy/initdb/11_family_health_ins.sql

01 덤프(01_hrdb.sql.gz)를 다시 만들지 않고 칸만 더해요 (덤프에는 rag 임베딩까지 들어 있어 통째로 다시 뜨면 무거움).
값은 generate.py 가 만든 data/hr/family.csv 의 health_ins_type (규칙은 common.health_ins_type).

  .venv\Scripts\python scripts/hr/family_health_ins_sql.py
  psql -d hrdb -f deploy/initdb/11_family_health_ins.sql   (local_db.py 는 load 때 initdb 순서대로 자동 실행)
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]   # 저장소 맨 위 폴더
SRC = HERE / "data" / "hr" / "family.csv"
OUT = HERE / "deploy" / "initdb" / "11_family_health_ins.sql"


def lit(v: str) -> str:
    return "NULL" if not v else "'" + v.replace("'", "''") + "'"


def main():
    with open(SRC, encoding="utf-8-sig") as f:
        rows = [(r["family_id"], r["health_ins_type"]) for r in csv.DictReader(f)]
    values = ",\n".join(f"({lit(fid)}, {lit(t)})" for fid, t in rows)
    sql = f"""-- 가족 건강보험 자격 (직장가입자 / 지역가입자 / 피부양자, 사망·출생 전은 NULL). scripts/hr/family_health_ins_sql.py 가 만듦 (손으로 고치지 말 것)
-- 피부양자 = 이 직원의 건강보험 피부양자. 가족수당 부양가족(is_dependent=Y)은 모두 피부양자 (보수규정 시행세칙 제24조②). 나머지는 시연용 가정값
SET client_encoding = 'UTF8';   -- Windows psql 기본(CP949)으로 읽어도 깨지지 않게
BEGIN;
ALTER TABLE erp."가족" ADD COLUMN IF NOT EXISTS "건강보험자격" text;
ALTER TABLE hr.family ADD COLUMN IF NOT EXISTS health_ins_type text;
COMMENT ON COLUMN hr.family.health_ins_type IS '건강보험 자격: 직장가입자 / 지역가입자 / 피부양자(이 직원의 피부양자). 사망·출생 전은 NULL';
-- 커넥터가 읽는 읽기 전용 뷰에도 칸 추가 (connector.setup_readonly 와 같은 모양)
CREATE OR REPLACE VIEW erp_ro."가족" AS SELECT "가족번호", "사원번호", "관계", "가족성명", "생년월일", "성별코드", "자녀순위",
    "부양여부", "학력구분", "장애여부", "사망일자", "등록일자", "건강보험자격" FROM erp."가족";
CREATE TEMP TABLE _health_ins (family_id text PRIMARY KEY, health_ins_type text) ON COMMIT DROP;
INSERT INTO _health_ins VALUES
{values};
UPDATE erp."가족" g SET "건강보험자격" = h.health_ins_type FROM _health_ins h WHERE g."가족번호" = h.family_id;
UPDATE hr.family f SET health_ins_type = h.health_ins_type FROM _health_ins h WHERE f.family_id = h.family_id;
COMMIT;
"""
    OUT.write_text(sql, encoding="utf-8")
    print(f"{OUT.relative_to(HERE)}: 가족 {len(rows)}명")


if __name__ == "__main__":
    main()
