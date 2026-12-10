# DB 배포 (누리철도 HR DB)

내 컴퓨터에서 만든 hrdb(가상 임직원 데이터 + 규정·법령 조문 조각 + 임베딩)를 팀원 누구나 같은 상태로 띄우는 방법입니다.

## 방법 1. Docker (추천)

```bash
docker compose up -d                 # 저장소 맨 위 폴더에서. 처음 켤 때 initdb 덤프로 hrdb 생성 (1~2분)
docker compose logs -f hrdb          # "database system is ready" 나오면 완료
```

- 접속: `postgresql://hr:hrpass@localhost:5432/hrdb` (DBeaver·psql·파이썬 어디서든)
- 처음부터 다시: `docker compose down -v && docker compose up -d`
- 저장소 스크립트를 이 DB에 붙이기: `export HRDB_URL=postgresql://hr:hrpass@localhost:5432/hrdb` 후 `connector.py`, `db_viewer.py` 등 실행

> 이미 띄워 둔 DB에 퇴직연금만 추가: `gunzip -c deploy/initdb/04_pension.sql.gz | docker exec -i nuri-hrdb psql -U hr -d hrdb` (이미 있으면 `DROP SCHEMA pension CASCADE;` 후)

> 이미 띄워 둔 DB에 실제 퇴직연금 상품 표만 추가: `gunzip -c deploy/initdb/11_pension_market.sql.gz | docker exec -i nuri-hrdb psql -U hr -d hrdb` (이미 있으면 `DROP SCHEMA pension_market CASCADE;` 후)

> 이미 띄워 둔 DB에 기밀문서 역할만 추가: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/05_user_roles.sql`

> 이미 띄워 둔 DB가 있으면 카테고리 변경만 적용: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/03_categories.sql`
> (initdb 폴더는 DB를 처음 만들 때만 실행돼요. 처음부터 다시 만들어도 돼요: `docker compose down -v && docker compose up -d`)

## 방법 2. 이미 있는 PostgreSQL 16 + pgvector에 직접

```bash
createdb hrdb
psql -d hrdb -f deploy/initdb/00_extensions.sql
gunzip -c deploy/initdb/01_hrdb.sql.gz | psql -d hrdb
psql -d hrdb -f deploy/initdb/02_grants.sql
psql -d hrdb -f deploy/initdb/03_categories.sql
gunzip -c deploy/initdb/04_pension.sql.gz | psql -d hrdb      # 퇴직연금(가상) 데이터
psql -d hrdb -f deploy/initdb/05_user_roles.sql
gunzip -c deploy/initdb/11_pension_market.sql.gz | psql -d hrdb   # 실제 퇴직연금 공시 펀드 (상품 검색)
```

## 들어 있는 것 (deploy/initdb)

| 파일 | 내용 |
| --- | --- |
| 00_extensions.sql | pgvector 확장, 커넥터 역할 hr_connector |
| 01_hrdb.sql.gz | 스키마 erp(회사 DB 흉내)·erp_ro(읽기 전용 뷰)·hr(표준 형식)·rag(규정 조각+임베딩)·app(동기화 기록) 전체 |
| 02_grants.sql | hr_connector는 erp_ro 뷰 SELECT만 |
| 03_categories.sql | `rag.chunks.category`(1개) → `categories`(여러 개). `rag_categories.py`가 만듦 |
| 04_pension.sql.gz | 퇴직연금(가상) 스키마 `pension`: 테이블 10개(가입 800명, 납입, 보유 상품, 거래, 상품·운용사·기준가 등) + 뷰 1개(`v_db_severance_estimate`, DB형 퇴직금 추정, **기준일 2026-11-19 고정**). 01 뒤에 실행돼야 해요(뷰가 `hr.payroll`을 씀). Docker는 파일 이름순으로 자동 실행. 자세한 규칙은 `data/pension/README_퇴직연금_데이터.md` |
| 07_appendix_links.sql | 조 ↔ 별표 `rag.appendix_links`(article_id, appendix_id, evidence) · 조 ↔ 별지 서식 `rag.form_links`(article_id, form_id, evidence). `rag_appendix_links.py`가 만듦. 조로 찾은 뒤 `rag.chunks.article_id = appendix_id / form_id`이고 `searchable`인 별표·서식안내 조각을 리랭크 후보에 붙일 때 사용. 이미 띄운 DB: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/07_appendix_links.sql` |
| 08_hide_r32_broken_tables.sql | 위임전결규정 별표 1(본사 전결사항)이 부칙으로 잘렸던 r32-0014~0033 → `별표 1` 조각(제8조와 연결). 검색 대상(searchable)은 건드리지 않음 — #23에서 20조각 모두 마크다운 표로 복원돼 데이터 파일에서 검색 대상 (예전 버전은 `ㅇ`만 남은 15조각을 숨겼음). 이미 띄운 DB: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/08_hide_r32_broken_tables.sql` |
| 09_r27_contract_form.sql | 전문직직원 운영 세칙 별지 1 근로계약서 안의 제1조~제10조(10조각)가 조문으로 검색되던 것 → 별지 1 서식 조각, `searchable = false`, `rag.articles`의 `r27:제N조#2` 삭제. 이미 띄운 DB: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/09_r27_contract_form.sql` |
| 10_article_refs.sql | 조 ↔ 조 인용 `rag.article_refs`(from_article, to_article, kind). `rag_article_refs.py`가 만듦. kind 준용·따른다: 1차로 찾은 조(from)가 가리키는 조(to)를 후보에 더함(한 단계만) / 예외: 반대로 기본 조(to)가 뽑히면 예외 조(from)를 더함 / 기타: 검색에 안 씀. 이미 띄운 DB: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/10_article_refs.sql` |
| 11_family_health_ins.sql | 가족 건강보험 자격 칸 `hr.family.health_ins_type`(회사 DB `erp.가족.건강보험자격`, 커넥터 뷰 `erp_ro.가족`까지): 직장가입자 / 지역가입자 / 피부양자(이 직원의 피부양자), 사망·출생 전은 NULL. 가족수당 부양가족(`is_dependent=Y`)은 모두 피부양자, 나머지는 시연용 가정값. `scripts/hr/family_health_ins_sql.py`가 `data/hr/family.csv`로 만듦. 이미 띄운 DB: `docker exec -i nuri-hrdb psql -U hr -d hrdb < deploy/initdb/11_family_health_ins.sql` |
| 11_pension_market.sql.gz | 실제 퇴직연금 상품 검색 스키마 `pension_market` (가상 `pension`과 별개): `market_funds`(펀드 194개, 보험사 특별계정 16곳, 기준일 2026-11-30, 기간 수익률 포함) · `market_fund_prices`(기준가 이력 185,935행) · `market_rates`(원리금보장 금리 1,451행, 한국산업은행 자체 상품 19개, 2021-04~2026-12). 출처 금융위원회 퇴직연금기본정보·한국산업은행 퇴직연금(원리금보장)상품 금리정보(공공데이터포털). 백엔드 `pension_market` 도구(실제 상품 검색)가 `market_funds`를 읽어요. 만든 방법: `pension/pension_fetch_api.py`(키 필요) → `market_build.py` → `market_load.py` → 덤프. 다른 스키마에 의존하지 않음 |

- 테이블 35개, 약 49만 행, 규정·법령 조각 임베딩(BGE-M3, 1024차원) 2,583개, 문서 46건(규정 33 + 법령 13), 조각 2,915개
- 만든 방법: `.venv/bin/python scripts/db/db_export.py` — 덤프 후 새 DB에 되살려 모든 테이블 건수가 같은지 자동 확인
- 챗봇 조회 도구는 **hr**, 규정 검색은 **rag.chunks** (`embedding <=> 질문벡터`, `WHERE searchable AND categories && ARRAY['근태관리','공통']`)만 읽으면 됩니다
- 모든 인물·값은 가상 데이터입니다. 비밀번호 hrpass는 로컬 개발용입니다
