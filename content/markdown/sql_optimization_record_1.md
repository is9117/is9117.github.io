Title: 무거운 SQL 쿼리 최적화: 5초 -> 300ms 개선과정
Date: 2026-03-12 16:52
Modified: 2026-03-12 16:52
Categroy: sql
Tags: sql, optimization, profile
Author: Isaac Park
Summary: 5초 넘게 걸리던 관리자 목록 조회를 프로파일링으로 쪼개 보고, 불필요한 JOIN과 ORM 로딩, N+1 쿼리를 걷어내 300ms대로 줄인 기록이다.

---

> 이 글에 나오는 코드와 데이터는 기밀 유지를 위해 일부 이름과 용어를 익명화했다.

## 1. 현재 상황과 아키텍처

내부 관리 플랫폼에 ChangeRequest(변경 요청) 기능이 있다. 사용자가 리소스 배포, 중지, 재배포 같은 걸 요청하면 권한 있는 관리자가 승인하거나 반려한다.

이 목록 화면이 관리자 계정으로 열면 5초 넘게 걸렸다. 처음엔 느린 쿼리 하나를 찾으면 될 줄 알았는데, 열어 보니 여러 단계의 쿼리에 ORM 로딩 비용까지 겹쳐 있었다.

### 데이터 모델

```text
ChangeRequest
  ├─ target_type (SERVICE, WORKFLOW, DASHBOARD, ...)
  ├─ target_version_id ──→ Version (ServiceVersion, WorkflowVersion, ...)
  ├─ submitter_id ──→ User
  └─ reviewer_id  ──→ User

Version ──→ Parent (Service, Workflow, Dashboard, ...)
Parent  ──→ TargetMeta ──→ ProjectSpace
```

### `change_request_tb` 스키마

| 컬럼                  | 타입               | 설명                                |
| ------------------- | ---------------- | --------------------------------- |
| `id`                | INT PK           |                                   |
| `target_type`       | VARCHAR          | SERVICE, WORKFLOW, DASHBOARD 등 6종 |
| `target_version_id` | INT              | Version/Deployment 테이블의 FK        |
| `submitter_id`      | INT FK → user_tb | 요청자                               |
| `reviewer_id`       | INT FK → user_tb | 승인자                               |
| `requested_action`  | VARCHAR          | Activate, Deactivate, Reactivate  |
| `review_status`     | VARCHAR          | NULL(대기), Approved, Denied        |
| `comment`           | TEXT             | 코멘트                               |

### 3-Phase 쿼리 구조

목록 조회는 3단계로 실행된다.

1. **Phase 1 (COUNT)**: `base_query`를 서브쿼리로 두고 바깥에서 `SELECT count(*)`
2. **Phase 2 (PAGE IDs)**: `base_query`에서 `ORDER BY` + `OFFSET/LIMIT`으로 현재 페이지 ID 추출
3. **Phase 3 (DETAIL)**: `WHERE id IN (page_ids)`로 상세 데이터 조회

구조 자체는 흔한 패턴인데, 실제로 돌려 보니 꽤 무거웠다.

* **Admin 사용자 기준**: 144개 쿼리, 5,807ms
* **Non-admin 사용자 기준**: 110개 쿼리, 1,692ms

쿼리가 144개다. COUNT, 페이지 조회, 상세 조회, ORM 추가 로딩이 전부 시간을 나눠 먹고 있었다.

---

## 2. SQL 프로파일러

SQLAlchemy를 쓰면 ORM이 실제로 어떤 SQL을 만드는지, bind parameter에 뭐가 들어가는지, 쿼리마다 몇 ms가 걸리는지 한눈에 보기 어렵다. 그래서 프로파일러를 직접 만들었다.

* 실제 실행 SQL 확인
* 파라미터 인라인
* 쿼리별 실행 시간 측정
* `SQL_NO_CACHE` 자동 주입

### SQLAlchemy 이벤트 훅

```python
@event.listens_for(engine.sync_engine, "before_cursor_execute")
def _before_execute(conn, cursor, statement, parameters, context, executemany):
    conn.info.setdefault("_query_start", []).append(time.perf_counter())

@event.listens_for(engine.sync_engine, "after_cursor_execute")
def _after_execute(conn, cursor, statement, parameters, context, executemany):
    elapsed_ms = round(
        (time.perf_counter() - conn.info["_query_start"].pop()) * 1000, 3
    )
    _sql_profiles.append({
        "ms": elapsed_ms,
        "sql": _inline_params(statement, parameters),
    })
```

### 파라미터 인라인 헬퍼

```python
def _inline_params(stmt: str, params) -> str:
    """바인드 파라미터를 SQL에 직접 삽입하여 실행 가능한 쿼리 생성."""
    if isinstance(params, dict):
        escaped = {k: _escape(v) for k, v in params.items()}
        return re.sub(r"%\((\w+)\)s", lambda m: escaped.get(m.group(1), "NULL"), stmt)
    # ... tuple/list 처리
```

### `SQL_NO_CACHE` 컨텍스트 매니저

MySQL 쿼리 캐시 영향을 줄이고 실행 시간만 보려고 `SQL_NO_CACHE`를 넣었다.

```python
@contextmanager
def mysql_sql_no_cache(engine):
    def _inject(conn, cursor, statement, parameters, context, executemany):
        stripped = statement.lstrip()
        if not stripped.upper().startswith("SELECT "):
            return statement, parameters
        return f"SELECT SQL_NO_CACHE {stripped[7:]}", parameters

    event.listen(sync_engine, "before_cursor_execute", _inject, retval=True)
    try:
        yield
    finally:
        event.remove(sync_engine, "before_cursor_execute", _inject)
```

### 프로파일 출력 예시

```text
======================================================================
  SQL PROFILE REPORT — 144 queries, 5807.37ms total
======================================================================

  [10] 🐢 SLOW  1677.123ms
  ------------------------------------------------------------------
  SELECT SQL_NO_CACHE count(*) FROM (SELECT ... ) AS anon_1

  [11] 🐢 SLOW  1666.456ms
  ------------------------------------------------------------------
  SELECT SQL_NO_CACHE anon_1.approval_id FROM (SELECT ... ) AS anon_1 ...
```

---

## 3. 프로파일 결과 분석

### 최적화 전 (Admin, 144 쿼리, 5,807ms)

| 쿼리 번호      | 소요시간         | 내용                                 |
| ---------- | ------------ | ---------------------------------- |
| [1]–[9]    | ~156ms       | 사전 설정 (statements, writable IDs 등) |
| [10]       | **1,677ms**  | Phase 1: COUNT                    |
| [11]       | **1,666ms**  | Phase 2: PAGE IDs                 |
| [12]       | 150ms        | Phase 3: DETAIL                   |
| [13]–[144] | **~2,145ms** | ORM selectin cascade (132쿼리)       |

표만 봐도 두 군데가 눈에 띈다.

1. Phase 1, 2가 비정상적으로 무겁다.
2. Phase 3 뒤로 ORM 추가 쿼리가 132개나 나간다.

### 3가지 병목 식별

**병목 1**: Phase 1, 2의 `target_meta_tb` BNL join

`base_query`에 `target_meta_tb`가 6-arm OR 조건으로 outer join돼 있었다.

```python
base_query = (
    select(
        ChangeRequest.id.label('request_id'),
        # ...
        ProjectSpace.name.label('project_space_name'),  # ← 이것 때문에 join 필요
    )
    # ... 12개 revision/parent outerjoin ...
    .outerjoin(
        TargetMeta,
        or_(
            and_(TargetMeta.target_type == 'SERVICE',
                 TargetMeta.target_version_id == ServiceVersion.service_id),
            and_(TargetMeta.target_type == 'WORKFLOW',
                 TargetMeta.target_version_id == WorkflowVersion.workflow_id),
            # ... 4개 더
        )
    )
    .outerjoin(ProjectSpace, ProjectSpace.id == TargetMeta.project_space_id)
)
```

이 join이 COUNT와 PAGE IDs 단계에도 그대로 들어가 있었다. `project_space_name`은 상세 조회에서나 쓰는 값인데, 건수만 세는 단계에서도 무거운 join 비용을 매번 내고 있었다.

**병목 2**: Phase 3에서 ORM 객체 전체 SELECT → selectin cascade

```python
query = select(
    ChangeRequest,
    # ...
    ServiceVersion,          # ← ORM 객체
    AutomationRelease,       # ← ORM 객체
    Automation,              # ← ORM 객체
)
```

ORM 객체를 통째로 SELECT하면 SQLAlchemy가 결과를 돌려준 뒤 `lazy='selectin'` 관계를 따라 추가로 로딩할 수 있다. 여기서는 그게 쿼리 132개였다.

**병목 3**: Non-admin N+1 `get_user_statements()`

```python
for request, ..., project_space_name in rows:
    if not is_admin:
        # 캐시 미스마다 DB 조회 발생
        updatable = await permission_service.can_user_create_resource(
            resource_type=request.target_type,
            project_space_name=project_space_name,
            ...
        )
```

권한 체크는 필요하다. 다만 같은 데이터를 row마다 다시 조회하면서 N+1이 됐다.

---

## 4. EXPLAIN ANALYZE로 쿼리 분석

Phase 1 COUNT 쿼리에 `ANALYZE SQL_NO_CACHE`를 돌렸다.

| table              | type    | rows      | r_rows    | Extra                     |
| ------------------ | ------- | --------- | --------- | ------------------------- |
| change_request_tb  | ALL     | 6,428     | 6,293     | Using where               |
| service_version_tb | eq_ref  | 1         | 0.24      | Using where               |
| service_tb         | eq_ref  | 1         | 0.20      | Using where               |
| ...                | eq_ref  | 1         | ...       | ...                       |
| **target_meta_tb** | **ALL** | **5,173** | **5,177** | **Using where; BNL join** |

`change_request_tb` 6,293행과 `target_meta_tb` 5,177행을 맞대 보느라 비교를 3,260만 번쯤 하고 있었다.

`OR`로 엮은 join 조건은 인덱스를 타기 어렵다. 그래서 `target_meta_tb`를 BNL(Block Nested Loop)로 풀 스캔했다.

---

## 5. 근본 원인 분석

병목은 세 가지였다.

| # | 근본 원인                                                 | 영향 범위     | 소요시간               |
| - | ----------------------------------------------------- | --------- | ------------------ |
| 1 | Phase 1,2의 `target_meta_tb` + `project_space_tb` join | Phase 1+2 | 3,343ms (58%)      |
| 2 | Phase 3 ORM selectin cascade                          | 132 쿼리    | ~2,145ms (37%)     |
| 3 | N+1 `get_user_statements()`                           | ~14 쿼리    | ~170ms (non-admin) |

---

## 6. 수정 전략

병목마다 하나씩, 세 가지를 고치기로 했다.

1. **Fix 1**: `base_query`에서 `target_meta_tb` / `project_space_tb` join 제거, Phase 3에서만 유지
2. **Fix 2**: Phase 3 SELECT에서 ORM 객체를 스칼라 컬럼으로 교체
3. **Fix 3**: `user_statements`를 사전 조회하여 동기 헬퍼에 전달

---

## 7. 테스트 먼저: 회귀 방지

최적화하다 보면 빨라졌는데 기능이 깨져 있는 경우가 종종 있다. 그래서 코드를 건드리기 전에 성능 회귀 테스트와 기능 회귀 테스트부터 썼다.

### QueryCounter

```python
class QueryCounter:
    """SQLAlchemy 엔진의 쿼리 수와 총 소요시간을 측정하는 컨텍스트 매니저."""

    def __init__(self, engine):
        self.engine = engine.sync_engine
        self.queries = []

    def _before_execute(self, conn, cursor, stmt, params, context, executemany):
        conn.info.setdefault("_qc_start", []).append(time.perf_counter())

    def _after_execute(self, conn, cursor, stmt, params, context, executemany):
        start = conn.info["_qc_start"].pop()
        self.queries.append({'time': (time.perf_counter() - start) * 1000})

    def __enter__(self):
        self.queries.clear()
        event.listen(self.engine, "before_cursor_execute", self._before_execute)
        event.listen(self.engine, "after_cursor_execute", self._after_execute)
        return self

    def __exit__(self, *args):
        event.remove(self.engine, "before_cursor_execute", self._before_execute)
        event.remove(self.engine, "after_cursor_execute", self._after_execute)

    @property
    def count(self): return len(self.queries)

    @property
    def total_time_ms(self): return sum(q['time'] for q in self.queries)
```

### 성능 회귀 테스트

```python
async def test_admin_default_query_count(self, ...):
    with QueryCounter(engine) as qc:
        total, approvals = await list_change_requests(user=admin, pg=1, pg_size=10)

    assert total == 1000
    assert qc.count <= 25      # 쿼리 수 상한
    assert qc.total_time_ms < 500  # 시간 상한 (ms)

async def test_non_admin_default_query_count(self, ...):
    with QueryCounter(engine) as qc:
        total, _ = await list_change_requests(user=non_admin, pg=1, pg_size=10)

    assert total == 500
    assert qc.count <= 35
    assert qc.total_time_ms < 500
```

### 기능 회귀 테스트

정렬, 필터 같은 기존 기능도 같이 확인한다. `base_query`의 join을 바꾸면 ORDER BY 동작이 달라질 수 있어서 정렬 테스트를 미리 써 뒀다.

```python
async def test_order_by_id_desc(self, ...):
    """ID 내림차순 정렬이 올바르게 동작하는지 검증."""
    await create_multiple_change_requests(
        session, admin, project_space, base_resources,
        count=10, prefix='order-test'
    )

    total, responses = await list_change_requests(
        user=admin, pg=1, pg_size=10,
        order_field=OrderField.id, order_type=OrderType.desc,
        session=session,
    )

    ids = [r.id for r in responses]
    assert ids == sorted(ids, reverse=True), "IDs should be in descending order"

async def test_order_by_target_type(self, ...):
    """target_type 정렬: asc와 desc가 서로 역순인지 검증."""
    await create_multiple_change_requests(
        session, admin, project_space, base_resources,
        count=12, prefix='order-test'
    )

    _, responses_asc = await list_change_requests(
        user=admin, pg=1, pg_size=20,
        order_field=OrderField.target_type, order_type=OrderType.asc,
        session=session,
    )
    _, responses_desc = await list_change_requests(
        user=admin, pg=1, pg_size=20,
        order_field=OrderField.target_type, order_type=OrderType.desc,
        session=session,
    )

    types_asc = [r.target_type for r in responses_asc]
    types_desc = [r.target_type for r in responses_desc]
    assert types_asc == list(reversed(types_desc))
```

이 테스트가 있으면 join을 빼거나 SELECT 컬럼을 바꾼 뒤에 정렬과 필터가 그대로인지 바로 알 수 있다.

### 테스트 데이터

* 1,000개 ChangeRequest (10개 ProjectSpace × 6개 target_type)
* `SQL_NO_CACHE` 자동 주입으로 MySQL 캐시 제거
* Admin / Non-admin 각각 검증
* 검색, 정렬, 필터 조합별 파라미터화 테스트

상한을 테스트에 박아 두었으니 나중에 다시 느려지면 테스트가 먼저 깨진다.

---

## 8. 코드 수정 적용

### Fix 1: `base_query`에서 `target_meta_tb` join 제거

**Before**: Phase 1, 2 모두 `target_meta_tb` BNL join 포함

```python
base_query = (
    select(
        ChangeRequest.id.label('request_id'),
        # ...
        ProjectSpace.name.label('project_space_name'),
    )
    # ... revision/parent outerjoins ...
    .outerjoin(
        TargetMeta,
        or_(
            and_(TargetMeta.target_type == 'SERVICE',
                 TargetMeta.target_version_id == ServiceVersion.service_id),
            # ... 5개 더
        )
    )
    .outerjoin(ProjectSpace, ProjectSpace.id == TargetMeta.project_space_id)
    .where(...)
)
```

**After**: `target_meta_tb` / `project_space_tb` join 제거, Phase 3에서만 유지

```python
base_query = (
    select(
        ChangeRequest.id.label('request_id'),
        # ...
        # project_space_name 제거됨 — Phase 3에서만 필요
    )
    # ... revision/parent outerjoins 유지 ...
    # target_meta_tb, project_space_tb는 Phase 3에서만 사용
    .where(...)
)
```

COUNT와 PAGE IDs 단계에서 쓰지 않는 join은 뺐다.

### Fix 2: Phase 3 ORM 객체 → 스칼라 컬럼

**Before**

```python
query = select(
    ChangeRequest,
    # ...
    ServiceVersion,          # ORM 객체 전체 → selectin cascade 유발
    AutomationRelease,       # ORM 객체 전체
    Automation,              # ORM 객체 전체
)

for request, ..., svc_version, auto_release, automation in rows:
    if request.target_type == 'AUTOMATION':
        parent_id = auto_release.automation_id
        parent_name = automation.name
    # ...
    if svc_version is None:
        raise ...
    data.update(is_external=svc_version.is_external)
```

**After**

```python
query = select(
    ChangeRequest,
    # ...
    # 스칼라 컬럼만 조회 — ORM 로딩 방지
    ServiceVersion.is_external.label('is_external'),
    AutomationRelease.automation_id.label('auto_parent_id'),
    Automation.name.label('auto_name'),
)

for request, ..., is_external, auto_parent_id, auto_name in rows:
    if request.target_type == 'AUTOMATION':
        parent_id = auto_parent_id
        parent_name = auto_name
    # ...
    if is_external is None:
        raise ...
    data.update(is_external=is_external)
```

실제로 쓰는 값은 `is_external`, `automation_id`, `name` 세 개뿐이었다. 이럴 땐 ORM 객체를 통째로 읽을 이유가 없다. 필요한 컬럼만 가져오면 추가 쿼리가 나갈 틈이 없다.

### Fix 3: N+1 → 사전 조회 statements 전달

**Before**

```python
# 각 고유 (target_type, project_space_name) 쌍마다 DB 조회
updatable = await permission_service.can_user_create_resource(
    resource_type=request.target_type,
    user=user,
    project_space_name=project_space_name,
    session=session     # ← 내부에서 get_user_statements() DB 호출
)
```

**After**

```python
# 함수 시작 시 이미 조회한 user_statements 재사용
updatable = permission_service.can_user_create_resource_from_statements(
    statements=user_statements,   # ← 사전 조회된 데이터
    resource_type=request.target_type,
    project_space_name=project_space_name,
)
```

row마다 DB를 다시 보던 걸, 함수 시작할 때 읽어 둔 값을 재사용하도록 바꿨다.

---

## 9. 최적화 후 프로파일 비교

### After (Admin, 19 쿼리, 337ms)

| 쿼리 번호     | 소요시간     | 내용                                         |
| --------- | -------- | ------------------------------------------ |
| [1]–[9]   | ~156ms   | 사전 설정 (statements, writable IDs)           |
| [10]      | **12ms** | Phase 1: COUNT (target_meta join 제거)      |
| [11]      | **18ms** | Phase 2: PAGE IDs (target_meta join 제거)   |
| [12]      | **45ms** | Phase 3: DETAIL (target_meta BNL, 10행 입력) |
| [13]–[19] | ~106ms   | User → Role → Policy 관계 eager-load         |

### 전후 비교

| 항목                 | Admin 전        | Admin 후         | Non-admin 전 | Non-admin 후      |
| ------------------ | -------------- | --------------- | ----------- | ---------------- |
| 총 쿼리 수             | 144            | **19**          | 110         | **28**           |
| 총 소요시간             | 5,807ms        | **337ms (17×)** | 1,692ms     | **543ms (3.1×)** |
| Phase 1 (COUNT)    | 1,677ms        | **12ms**        | 62ms        | **32ms**         |
| Phase 2 (PAGE IDs) | 1,666ms        | **18ms**        | 52ms        | **26ms**         |
| Phase 3 (DETAIL)   | 150ms          | **45ms**        | 131ms       | **121ms**        |
| ORM selectin       | 132쿼리, 2,145ms | **0쿼리**         | 75쿼리, 900ms | **0쿼리**          |
| N+1 statements     | —              | —               | 14쿼리, 170ms | **0쿼리**          |

### 현재 병목 분포 (Admin 337ms)

```text
사전 설정 (46%) ████████████████████████
Phase 1+2  (9%) █████
Phase 3   (13%) ███████
User 관계 로딩 (31%) ████████████████
```

Fix 2로 리소스 객체의 selectin cascade(132쿼리)는 다 없어졌다. 남은 31%는 `ChangeRequest`의 `submitter`, `reviewer`에서 `User`, `Role`, `Policy`로 이어지는 eager-load다. 이번에 손댄 쿼리와는 별개다.

---

## 10. 결론

세 군데를 고치고 나니 이렇게 됐다.

* **Admin**: 5.8초 → 337ms (17배)
* **Non-admin**: 1.7초 → 543ms (3.1배)

| Fix | 내용                                   | 효과             |
| --- | ------------------------------------ | -------------- |
| 1   | Phase 1,2에서 `target_meta_tb` join 제거 | 3,343ms → 30ms |
| 2   | ORM 객체 → 스칼라 컬럼                      | 132쿼리 제거       |
| 3   | `user_statements` 사전 조회 전달           | 14쿼리 제거        |

### 핵심 교훈

* **ORM의 숨겨진 비용**
  `select(OrmModel)` 한 줄이 쿼리 132개로 불어날 수 있다. 필요한 컬럼만 가져오는 게 안전하다.

* **프로파일러의 중요성**
  SQLAlchemy event hook으로 파라미터를 채운 SQL과 실행 시간을 모으면 ORM 뒤에 가려진 실제 비용이 보인다.

* **EXPLAIN이 보여주는 것**
  느리다는 것만으로는 부족하다. 어떤 join 전략을 썼고 왜 비용이 커졌는지까지 봐야 고칠 곳이 나온다.

* **테스트 먼저**
  쿼리 수와 실행 시간 상한을 테스트로 고정해 두면 나중에 리팩터링하거나 기능을 붙일 때 성능 회귀를 바로 잡는다.

### 향후 개선 여지

* `COUNT(*) OVER ()` 윈도우 함수로 Phase 1+2 병합
* `target_meta_tb`에 `(target_type, target_version_id)` 복합 인덱스 추가
* `change_request_tb` 비정규화 (`parent_name` 컬럼 추가)
