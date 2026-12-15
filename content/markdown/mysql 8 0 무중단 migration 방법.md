Title: mysql 8.0 무중단 migration 방법
Date: 2024-07-22 18:55
Modified: 2024-09-23 15:46
Tags: backend, database, django, migration
Author: 박이삭
Category: database
Summary: MySQL 8.0에서 서비스를 멈추지 않고 스키마를 바꾸는 방법을 정리했다. table-copy와 in-place DDL의 차이, Online DDL이 거는 lock의 범위를 보고, DML과 DDL을 동시에 돌려 무중단인지 검증했다.



## 배경

배포에 DB migration이 끼어 있으면 서비스에 장애가 날지 미리 알기 어려워서 중단 배포를 할 때가 있다.

migration 중에 table lock이 걸려 조회나 insert / update / delete 같은 DML이 멈추면 그대로 서비스 장애가 된다.

그런데 요즘 RDBMS는 무중단 migration을 지원한다.

실서비스 중인 케어의 MySQL 8.0을 기준으로 무중단 migration이 어떻게 동작하는지, 중단·무중단 migration을 어떻게 구분하는지 정리하고 직접 검증해 봤다.

## 배경기술

### SQL

`DDL(Data Definition Language)`은 DB 스키마를 만들고 고치고 지우는 SQL이다. table 관련으로는 `CREATE`, `ALTER`, `DROP`, `TRUNCATE`가 있다.

`DML(Data Manipulation Language)`은 table의 row를 조회·추가·수정·삭제하는 SQL이다. `SELECT`, `INSERT`, `UPDATE`, `DELETE`가 있다.

DCL, TCL은 이번 범위가 아니라서 넘어간다.

### Table-Copy algorithm

예전 MySQL은 모든 DDL에 table-copy algorithm을 썼다. table 전체에 lock이 걸리고, 데이터 크기에 따라 몇 시간씩 걸리기도 한다.

동작은 이렇다. DML을 전부 막도록 table lock을 걸고, 데이터를 새 table에 복사하면서 DDL을 적용한다. 그다음 새 table의 데이터를 기존 table에 복사한다.

중단 배포를 하게 되는 가장 큰 원인이 이 경우다. 이걸 줄이거나 없앨 수 있으면 무중단 배포가 된다.

### Online DDL

MySQL 8.0의 InnoDB storage engine은 Online DDL을 지원한다.

Online DDL은 table을 `instance`, `in-place`로 변경할 수 있고 그동안 `Concurrent DML`을 허용한다.

https://dev.mysql.com/doc/refman/8.0/en/innodb-online-ddl.html

공식 문서는 Online DDL의 장점을 이렇게 적고 있다.

- table을 몇 분, 몇 시간씩 못 쓰게 둘 수 없는 트래픽 많은 production 환경에서 응답성과 가용성이 좋아진다.
- in-place 작업이면 LOCK 절로 DDL 중에 동시성을 얼마나 허용할지 정해 성능과 맞바꿀 수 있다. 자세한 내용은 문서의 LOCK 절 설명에 있다.
- copy-table 방식보다 디스크 공간과 I/O overhead가 적다.

### DDL Algorithm

`instance:`

instance DDL algorithm은 metadata만 바꾼다. 일부 SQL이나 조건이 맞을 때만 쓸 수 있다.

실제 데이터를 건드리지 않으니 말 그대로 “바로” DDL이 끝난다.

어떤 SQL과 조건에서 되는지는 아래에서 다시 본다.

`in-place:`

in-place DDL algorithm은 table copy 없이 lock을 최소한으로만 걸고, 기존 구조를 유지한 채 데이터를 고친다.

LOCK=NONE이면(아래 참고) concurrent DML을 허용한다. 필요한 데이터(row 하나, metadata)에만 lock을 걸고, DML이 끝나면 lock을 푼다.

`copy:`

앞에서 본 table-copy algorithm이다.

### in-place DDL Lock

LOCK 절은 `in-place` 작업에 쓸 수 있고, 작업 중에 table에 동시 접근을 얼마나 허용할지 조절한다.

`instance` 작업에는 LOCK=DEFAULT만 된다. ALGORITHM 절은 주로 성능을 비교할 때, 그리고 문제가 생겼을 때 예전 table-copy 방식으로 돌아가는 용도로 쓴다.

in-place ALTER TABLE 중에 실수로 table 읽기나 쓰기를 막지 않으려면 ALTER TABLE 문에 LOCK=NONE(읽기·쓰기 허용)이나 LOCK=SHARED(읽기만 허용)를 명시하면 된다. 요청한 수준의 동시성을 지원하지 못하는 작업이면 바로 실패한다.

### 목표

무중단 배포, 즉 lock free DDL을 하려면 아래 둘 중 하나여야 한다.

- instance DDL algorithm 사용
- in-place DDL algorithm && LOCK=NONE 사용

## 확인방법

Online DDL을 켜려고 따로 할 일은 없다. MySQL은 기본적으로 가능한 한 가장 약한 `LOCK`으로, `instance`나 `in-place`로 작업한다.

직접 정하고 싶으면 ALTER TABLE 문에 ALGORITHM, LOCK 절을 붙인다. 문장 끝에 table·column 지정과 쉼표로 구분해서 넣는다.

```sql
ALTER TABLE tbl_name ADD PRIMARY KEY (column), ALGORITHM=INPLACE, LOCK=NONE;
```

서비스 영향을 최소화하면서 어떤 algorithm이 되는지 확인하려면 아래 순서로 시도한다.

1. ALGORITHM=INSTANT로 스키마 변경을 시도한다.
2. 실패하면 ALGORITHM=INPLACE, LOCK=NONE로 시도한다.
3. 실패하면 ALGORITHM=INPLACE, LOCK=SHARED로 시도한다.
4. 실패하면 ALGORITHM=COPY, LOCK=SHARED로 시도한다.
5. 실패하면 ALGORITHM=COPY, LOCK=EXCLUSIVE로 시도한다.

1, 2번으로 안 되면 DML을 멈추고 스키마를 바꿔야 하는 작업이다.

[[blog.bespinglobal.com/post/mysql-online-ddl-별-적용-가능한-알고리즘-8-0-이상]](https://blog.bespinglobal.com/post/mysql-online-ddl-%EB%B3%84-%EC%A0%81%EC%9A%A9-%EA%B0%80%EB%8A%A5%ED%95%9C-%EC%95%8C%EA%B3%A0%EB%A6%AC%EC%A6%98-8-0-%EC%9D%B4%EC%83%81/)

공식 문서에 작업별로 정리된 표도 있다.

https://dev.mysql.com/doc/refman/8.0/en/innodb-online-ddl-operations.html

![Untitled](../images/mysql_8_migration/Untitled.png)

예를 들어 adding column DDL은 최악이어도 `in-place`, `lock=NONE(permits concurrent DML)`이다.

다만 adding column DDL도 아래 경우에는 table을 rebuild한다.

- **Changing the Data Type**: If the column addition involves a data type change that affects the physical storage format.
- **Column Position**: If the column is added at a specific position other than the end, especially in older versions before MySQL 8.0.29.
- **Row Format**: If the table uses `ROW_FORMAT=COMPRESSED`.
- **Space Limitations**: If the addition exceeds the maximum row size limits.

첫 항목에서 말하는 physical storage format은 아래 네 가지다.

- **Compact**: Stores data compactly, minimizing storage usage.
- **Redundant**: Legacy format, uses more storage.
- **Dynamic**: Stores variable-length columns efficiently.
- **Compressed**: Compresses data for storage efficiency.

## django단 확인

Django의 `sqlmigration` 명령으로 migration 때 실행될 SQL을 볼 수 있다.

```bash
(venv) isaacpark@Isaacui-MacBookPro memo-service-backend % ./manage.py sqlmigrate ecg 0059
Invalid line: LOG_LEVEL = DEBUG

[*] Current Secret ID: [********-env]
[*] Current ENV file: [.env.isaacpark]
[*] AWS ENV: prod | IAM: isaac.park+prod@*****.com

--
-- Alter field cloud_status on ecgtest
--
ALTER TABLE `******` MODIFY `*****` integer NOT NULL;
```

## 검증 테스트

prod와 같은 MySQL 8.0.32를 docker compose로 띄운다.

```yaml
# Docker compose file of mysql 8.0.32
version: '3.8'
services:
  mysql:
    image: mysql:8.0.32
    ports:
      - 3306:3306
    environment:
      - MYSQL_ROOT_PASSWORD=secret
      - MYSQL_DATABASE=mydb
      - MYSQL_USER=myuser
      - MYSQL_PASSWORD=mypassword
```

기본 table을 만든다.

```sql
-- create a table named TEST, with column A, B, C all int dafault 0
-- on database mydb
USE mydb;
CREATE TABLE TEST (
    id INT PRIMARY KEY AUTO_INCREMENT,
    A INT DEFAULT 0,
    B INT DEFAULT 0,
    C INT DEFAULT 0
);
```

테스트 데이터를 넣는다.

```bash
#!/bin/bash

# Insert 200,000 rows into the TEST table
for n in {1..200000}; do 
    printf "INSERT INTO TEST (A, B, C) VALUES (%d, %d, %d);\n" $n $n $n; 
done | mysql -h 127.0.0.1 -P 3306 -u root -p --init-command="USE mydb; SET sql_log_bin=off; SET GLOBAL innodb_flush_log_at_trx_commit=0;"
```

DML 테스트 코드. DML thread 5개를 돌리는 중에 `ADD COLUMN`을 `ALGORITHM=INPLACE, LOCK=NONE`으로 실행한다.

```python
import mysql.connector
import random
import threading
import time

# Database configuration
config = {
    'user': 'root',
    'password': 'secret',
    'host': '127.0.0.1',
    'database': 'mydb',
}

# Function to perform random DML operations
def perform_dml_operations():
    conn = mysql.connector.connect(**config)
    cursor = conn.cursor()
    while True:
        try:
            operation = random.choice(['insert', 'update'])
            if operation == 'insert':
                cursor.execute("INSERT INTO TEST (A, B, C, D, E) VALUES (%s, %s, %s, %s, %s)", 
                               (random.randint(1, 100), random.randint(1, 100), random.randint(1, 100), random.randint(1, 100), random.randint(1, 100)))
            elif operation == 'update':
                cursor.execute("UPDATE TEST SET A = %s, B = %s, C = %s, D = %s, E = %s WHERE id = %s", 
                            (random.randint(1, 100), random.randint(1, 100), random.randint(1, 100), random.randint(1, 100), random.randint(1, 100), random.randint(1, 800_000)))
            conn.commit()
            print(f'{operation} operation completed')
        except Exception as e:
            print(f'Error: {e}')
        time.sleep(0.1)
    cursor.close()
    conn.close()

# Function to perform the DDL operation
def perform_ddl_operation():
    conn = mysql.connector.connect(**config)
    cursor = conn.cursor()
    cursor.execute("ALTER TABLE TEST ADD COLUMN D INT DEFAULT 0, ALGORITHM=INPLACE, LOCK=NONE")
    conn.commit()
    cursor.close()
    conn.close()

# Create threads for DML operations
dml_threads = []
for _ in range(5):  # Number of concurrent DML threads
    thread = threading.Thread(target=perform_dml_operations)
    thread.start()
    dml_threads.append(thread)

# Perform the DDL operation
perform_ddl_operation()

# Wait for DML threads to complete (optional)
for thread in dml_threads:
    thread.join()

```

테스트 데이터 개수

![Untitled](../images/mysql_8_migration/Untitled%201.png)

DDL 실행 시 소요시간

![Untitled](../images/mysql_8_migration/Untitled%202.png)

DDL 실행 중 DML 스크립트 로그

![Untitled](../images/mysql_8_migration/Untitled%203.png)

## 한계 및 대안

https://medium.com/daangn/mysql-online-ddl-faf47439084c 에서도 말하듯, 간단한 DDL은 Online DDL로 되지만 foreign key, index, primary key처럼 변경이 큰 DDL은 안 될 때가 있다. 이럴 때는 Percona의 migration 툴인 `pt-online-schema-change`를 쓰는 방법이 있다.

`pt-online-schema-change`는 Percona Toolkit에 들어 있는 도구로, table을 막지 않고 스키마를 바꾼다. 변경을 적용한 새 table을 만들고, 원본 table의 데이터를 chunk 단위로 복사한 뒤 table 이름을 바꿔 원본과 교체한다. chunk 크기를 부하에 맞춰 조절하고, 동시 접근과 부하를 관리하는 옵션도 있다. downtime을 줄이면서 스키마를 바꿀 수 있다.

## Reference

- https://dev.mysql.com/doc/refman/8.0/en/innodb-online-ddl-operations.html
- https://dev.mysql.com/doc/refman/8.0/en/innodb-online-ddl.html
- https://medium.com/daangn/mysql-online-ddl-faf47439084c
- https://medium.com/practo-engineering/mysql-zero-downtime-schema-update-without-algorithm-inplace-fd427ec5b681
- https://blog.bespinglobal.com/post/mysql-online-ddl-별-적용-가능한-알고리즘-8-0-이상/