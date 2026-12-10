# DB · 데이터와 검색 자료

**누리철도 HR 챗봇이 읽는 모든 데이터를 만들고 배포하는 저장소예요.**

가상 임직원 800명의 인사 기록, 회사 규정과 법령, 퇴직연금 데이터가 PostgreSQL 하나에 들어 있어요. 챗봇 코드는 [backend](https://github.com/Jaeyong-s-HR-Chatbot/backend), 평가는 [RAG](https://github.com/Jaeyong-s-HR-Chatbot/RAG)에 있어요.

| 데이터 | 규모 | 챗봇이 쓰는 곳 |
| --- | --- | --- |
| **임직원 (가상)** | 800명 · 35개 부서 · 표 16개 | "내 연차 며칠 남았어?" |
| **규정 · 법령** | 문서 46건 · 검색 조각 6,329개 | "결혼하면 휴가 며칠이야?" |
| **퇴직연금 (가상)** | 직원별 가입 정보 · 상품 65개 | "내 퇴직연금 얼마야?" |
| **퇴직연금 상품 (실제)** | 펀드 194개 · 금리 1,451행 | "수익률 높은 펀드 보여줘" |

## 빠른 시작

### Docker로 띄우기

```bash
docker compose up -d
```

처음 켤 때 덤프로 DB를 자동으로 만들어요. 접속 주소는 `postgresql://hr:hrpass@localhost:5432/hrdb`예요.

### Docker 없이 띄우기

Python 3.12만 있으면 돼요. 이미 깔린 PostgreSQL과 겹치지 않게 **5433 포트**를 써요.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python local_db.py load      # 처음 한 번
.venv\Scripts\python local_db.py start     # 컴퓨터를 다시 켠 뒤에는 이것만
```

맥과 리눅스에서는 `.venv/bin/python`을 써요. 접속 주소는 `postgresql://hr:hrpass@localhost:5433/hrdb`예요.

> [!NOTE]
> 실제 퇴직연금 상품은 **덤프 파일**([`11_pension_market.sql.gz`](deploy/initdb/11_pension_market.sql.gz))로 보관해요. `local_db.py`는 이 파일을 넣지 않아요. backend의 상품 검색을 쓸 때만 [배포 안내](deploy/README.md)를 보고 넣어 주세요.

### 규정 검색 자료 바꾸기

덤프에는 규정이 **조 단위**로 들어 있어요. 챗봇의 최종 검색 방식(`SEARCH_MODE=article`)을 쓰려면 **항 단위**로 바꿔야 해요.

```powershell
$env:HRDB_URL = "postgresql://hr:hrpass@localhost:5433/hrdb"   # Docker는 5432
.venv\Scripts\python rag_load_hang.py
```

임베딩도 저장소에 함께 있어서 GPU 없이 넣을 수 있어요.

## 데이터가 만들어지는 과정

```mermaid
flowchart TD
    G["가상 임직원 생성<br/>generate.py"] --> V["정합성 검사 18개<br/>validate.py"]
    V --> E["회사 DB 흉내<br/>erp"]
    E --> C["커넥터<br/>connector.py"]
    R["규정 · 법령 원문"] --> S["조 → 항으로 자르기"]
    S --> M["BGE-M3 임베딩"]
    P1["가상 퇴직연금 생성"] --> P
    P2["공공데이터 API"] --> PM
    C --> H[("hr<br/>인사 데이터")]
    M --> K[("rag<br/>규정 · 법령")]
    P[("pension<br/>가상 가입 정보")]
    PM[("pension_market<br/>실제 공시 상품")]
    H --> B["HR 챗봇"]
    K --> B
    P --> B
    PM --> B
    classDef db fill:#bfe8fb,stroke:#2b7fa8,color:#22304a
    classDef bot fill:#ffc93d,stroke:#b98a00,color:#22304a
    class E,H,K,P,PM db
    class B bot
```

| 스키마 | 내용 |
| --- | --- |
| `hr` | 우리 표준 형식의 인사 데이터. 챗봇은 여기서 조회해요 |
| `erp` · `erp_ro` | 고객사 DB를 흉내 낸 원본과 읽기 전용 뷰 |
| `rag` | 규정·법령 조각과 임베딩, 조문 사이의 연결 |
| `pension` | 가상 퇴직연금 |
| `pension_market` | 실제 공시된 퇴직연금 상품 |
| `app` | 동기화 기록, 기밀문서 역할 |

## 인사 데이터

**고객사마다 DB가 달라도 설정 파일만 바꿔 연결하는 구조예요.**

실제 회사 DB는 열 이름이 `사원번호`이고, 고용형태가 `1`, 날짜가 `20260109`처럼 저장돼 있어요. 그래서 일부러 다르게 만든 `erp`를 두고, 커넥터가 우리 형식인 `hr`로 바꿔요.

```mermaid
flowchart TD
    A[("erp<br/>회사 형식")] --> B["읽기 전용 뷰만 조회"]
    B --> C["연결표로 변환<br/>사원번호 → emp_id<br/>1 → 정규직"]
    C -- "모르는 코드 발견" --> X["중단"]
    C --> D["hr_staging에 먼저 적재"]
    D --> E{"정합성 검사"}
    E -- "통과" --> F[("hr 교체")]
    E -- "실패" --> G["기존 hr 유지"]
    classDef db fill:#bfe8fb,stroke:#2b7fa8,color:#22304a
    classDef stop fill:#f6d5d2,stroke:#b5524a,color:#22304a
    class A,F db
    class X,G stop
```

- **원본 보호:** 커넥터는 읽기 전용 뷰만 볼 수 있어요.
- **다른 회사 연결:** [`nuri.yaml`](mapping/nuri.yaml) 대신 그 회사의 연결표를 쓰면 돼요.
- **기준 통일:** 경조금·수당·연차 같은 규정 숫자는 [`rules.json`](rules/rules.json) 한 곳에서 관리해요.
- **기준일:** 가상 데이터의 오늘은 **2026-11-09**예요.

<details>
<summary><b>hr 표 16개 보기</b></summary>

<br>

| 분야 | 표 |
| --- | --- |
| 직원 | `employees` 임직원 · `departments` 부서 · `family` 가족 · `employee_pii` 개인정보 |
| 근태·휴가 | `attendance` 출퇴근 · `leave_balance` 연차 현황 · `leave_history` 휴가 사용 · `absence_history` 휴직 |
| 급여·복지 | `payroll` 급여 · `welfare_points` 복지포인트 |
| 인사 | `hr_history` 인사 이력 · `training` 교육 · `business_trips` 출장 · `requests` 신청서 |
| 시스템 | `users` 로그인 계정 · `audit_log` 감사 기록 |

주민번호와 계좌 같은 개인정보는 `employee_pii`에만 따로 두고, 값도 모두 가짜 형식이에요. 관계도는 [ERD 요약](docs/erd/erd_hr_summary.png)과 [ERD 전체](docs/erd/erd_hr_full.png)에서 볼 수 있어요.

</details>

## 규정과 법령

| 문서 | 건수 | 출처 |
| --- | --- | --- |
| 회사 규정 | 32 | 공공기관 경영정보 공개시스템(ALIO)의 코레일 규정 |
| 법령 | 13 | 법제처 국가법령정보센터 (2026-11-11 현행) |
| 팀 가정 기준 | 1 | 원문에 없어 팀이 정한 기준. 따로 구분해 표시해요 |

**긴 조문을 항 단위로 잘라요.** 조를 통째로 쓰면 질문과 상관없는 항까지 답에 섞이기 때문이에요. 자른 조각마다 `제N조(제목)`을 붙이고, 조문 원문은 따로 남겨 둬요.

| 만드는 순서 | 하는 일 |
| --- | --- |
| 1. 조문 나누기 | PDF·HWP 규정과 법령을 조 단위로 잘라요 |
| 2. 표 고치기 | 행과 열이 섞인 별표를 마크다운 표로 다시 만들어요 |
| 3. 항 나누기 | 조를 항으로 자르고, 긴 항은 호에서 한 번 더 나눠요 |
| 4. 줄바꿈 고치기 | 낱말 중간에서 끊긴 줄을 이어요 |
| 5. 연결하기 | 조문이 가리키는 다른 조문·별표·서식을 찾아요 |
| 6. 임베딩 | BGE-M3로 1,024차원 벡터를 만들어요 |

### 조문 사이의 연결

답이 여러 조문에 나뉘어 있어도 찾을 수 있게, 글에 적힌 관계를 미리 표로 만들어 둬요.

| 표 | 잇는 것 | 개수 | 예 |
| --- | --- | --- | --- |
| `rag.article_refs` | 조 ↔ 조 | 1,841 | "제12조를 준용한다" |
| `rag.appendix_links` | 조 ↔ 별표 | 296 | "별표 3과 같다" |
| `rag.form_links` | 조 ↔ 서식 | 113 | "별지 제3호 서식에 따라" |

조 ↔ 조 연결 중 검색에는 준용·따른다·예외 **1,256개**를 쓰고, 단순히 언급만 한 나머지는 기록만 해요.

## 퇴직연금

**가상 가입 정보와 실제 상품을 스키마부터 나눠 뒀어요.** 가상 값이 실제 상품 정보와 섞이지 않게 하려는 거예요.

| | `pension` (가상) | `pension_market` (실제) |
| --- | --- | --- |
| **내용** | 직원별 DB형·DC형 가입, 납입, 보유 상품, 퇴직금 추정 | 펀드 194개, 기준가 185,935행, 원리금보장 금리 1,451행 |
| **출처** | 코드로 생성 | 금융위원회·한국산업은행 (공공데이터포털) |
| **기준일** | 2026-11-19 (퇴직금 추정) | 2026-11-30 (펀드) |
| **규모** | 표 10개 + 뷰 1개 | 표 3개 |

- backend의 **퇴직연금 상품 검색**이 `pension_market`을 읽어 펀드와 금리를 찾아 줘요. ([구현](https://github.com/Jaeyong-s-HR-Chatbot/backend/blob/main/app/market_search.py))
- 펀드는 보험사 16곳, 금리는 한국산업은행 상품만 있어요. **시장 전체를 담은 자료가 아니에요.**
- 펀드 유형과 위험등급은 공시에 없어서 비어 있어요.
- 새로 받은 자료는 검증을 통과해야만 기존 표와 바꿔요.

자세한 규칙은 [퇴직연금 데이터 설명](data/pension/README_퇴직연금_데이터.md), 표 구조는 [ERD](docs/erd/erd_pension_market.png)에 있어요.

## 기밀문서

이 저장소는 **누가 어떤 역할인지**(`app.user_roles`)만 담고 있어요. 징계 담당, 노사 담당, 시스템 관리자 세 역할이에요.

문서 본문과 열람 기록 표는 [backend의 SQL](https://github.com/Jaeyong-s-HR-Chatbot/backend/tree/main/scripts)로 만들고, 처리 과정은 [backend README](https://github.com/Jaeyong-s-HR-Chatbot/backend#기밀문서)에 있어요.

## 데이터 다시 만들기

배포된 덤프를 쓰면 **할 필요 없어요.** 데이터를 바꿀 때만 실행해 주세요.

<details>
<summary><b>인사 데이터</b></summary>

<br>

```bash
python generate.py         # 가상 임직원 만들기 (항상 같은 결과)
python validate.py         # 정합성 검사 18개
python test_validate.py    # 일부러 오류를 넣어 검사기 시험
python db_setup.py         # 로컬 DB 준비
python load_erp.py         # 회사 DB 흉내
python connector.py        # hr로 동기화
```

</details>

<details>
<summary><b>규정과 법령</b></summary>

<br>

```bash
# 회사 규정
python rag_fetch.py        # 원문 받기
python rag_build.py        # 조 단위로 자르기
python rag_scans.py        # 스캔 문서 추가

# 법령 (.env에 LAW_OC 인증키 필요)
python law_fetch_api.py
python law_build.py

# 검색 조각
python rag_tables.py       # 별표 표 고치기
python rag_rechunk.py      # 항 단위로 자르기
python rag_unwrap.py       # 줄바꿈 고치기
python rag_appendix_links.py
python rag_article_refs.py

# rag_embed_hang_colab.ipynb를 Colab GPU에서 실행해 data/hang/에 넣은 뒤
python rag_load_hang.py
```

순서를 바꾸면 결과가 달라져요. 규정을 다시 자르면 표 고치기부터 다시 해 주세요.

</details>

<details>
<summary><b>퇴직연금</b></summary>

<br>

```bash
# 가상 가입 정보
python pension/gen_pension.py
python pension/pension_sim.py
python pension/pension_build.py
python pension/pension_load.py
python pension/validate_pension.py

# 실제 상품 (.env에 DATA_GO_KR_KEY 필요)
python pension/pension_fetch_api.py
python pension/market_build.py
python pension/market_load.py
```

</details>

`python db_viewer.py`를 실행하면 http://127.0.0.1:8765 에서 DB를 바로 조회할 수 있어요. (읽기 전용)

## 폴더 구조

```
DB/
├─ generate.py · validate.py · connector.py   인사 데이터
├─ rag_*.py · law_*.py                        규정과 법령
├─ pension/                                   퇴직연금
├─ rules/ · mapping/                          규정 기준값과 회사별 연결표
├─ data/                                      만들어진 데이터
├─ deploy/initdb/                             DB 덤프와 변경 SQL
└─ docs/erd/                                  표 관계도
```

---

<sub>[전체 프로젝트 보기](https://github.com/Jaeyong-s-HR-Chatbot) · 누리철도는 가상 회사이고 임직원 정보도 모두 가상이에요. 규정과 법령, `pension_market`은 실제 공개 자료예요.</sub>
