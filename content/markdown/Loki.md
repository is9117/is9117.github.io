Title: Loki 소개 및 로그시스템 구축
Date: 2024-08-08 14:56
Modified: 2024-08-19 17:13
Tags: backend, infra, log
Author: 박이삭
Category: infra
Summary: Grafana Loki로 로그 시스템을 구축한 기록이다. Kafka를 끼운 수집 구조와 컴포넌트 구성, log query·metric query·parser 중심의 LogQL 기본, 문자열 검색을 빠르게 하는 bloom filter를 정리했다.

## Introduction

Loki로 로그 시스템을 구축했다. 그때 잡은 구조와 LogQL, bloom filter 사용법을 정리해 둔다.


## Loki

Loki는 Grafana Labs가 만든 로그 집계 시스템이고 구조는 Prometheus와 비슷하다. 로그 본문은 인덱싱하지 않고 label(metadata)만 인덱싱하기 때문에 저장소를 적게 쓴다. 로그는 텍스트 그대로 저장하고, 검색은 label로 대상 스트림을 좁힌 다음 한다.
보통 Grafana와 같이 쓰고, Grafana에서 Loki를 데이터 소스로 대시보드를 만든다. 저장소로 Amazon S3, Google Cloud Storage 같은 object storage를 붙일 수 있고, Kubernetes 위에서 돌리기 쉽다. 노드를 추가해 scale-out할 수 있고, 오픈소스다.

![Typical Loki architecture](../images/loki/image.png)

Typical Loki architecture

**장점:**

- 비용: label만 인덱싱하니 로그가 많아도 저장 비용이 적게 든다.
- scale-out: 노드를 추가해서 성능을 올린다.
- object storage: Amazon S3, Google Cloud Storage 같은 저장소를 바로 붙인다.
- Kubernetes: Kubernetes 위에서 돌리기 쉽다.
- 오픈소스: 커뮤니티가 있고 업데이트가 계속 나온다.
- Grafana: 같은 회사 제품이라 시각화와 모니터링이 바로 붙는다.

**단점:**

- 검색 성능: label 인덱스만으로는 로그가 많을 때 본문 검색이 느릴 수 있다.
- 데이터 중복: 로그가 중복 저장될 수 있다.
- 설정: 처음 설정과 구성이 복잡하다.
- 기본 기능: 일부 고급 기능은 플러그인이나 추가 도구가 있어야 쓸 수 있다.


## Architecture

구조를 잡을 때 고려한 것은 이렇다.

- 비용 최적화를 위해 ingester replica count는 1개만 쓴다.
- 로그 손실 방지와 buffering을 위해 Kafka를 event broker로 둔다.
- write path와 read path를 분리해서 배포하고, 필요에 따라 양쪽을 따로 scale-in, out한다.
- bloom filter로 문자열 색인 검색을 지원한다.

[my-log-system-architecture.drawio](../images/loki/memo-log-system-architecture.drawio)

![my-log-system-architecture.jpg](../images/loki/memo-log-system-architecture.jpg)

### 컴포넌트

**Application, Lambda(Cloudwatch)**: 로그를 만드는 쪽이다. gunicorn(Django), nginx, AWS Lambda 등이 있다. Lambda 로그는 CloudWatch에 쌓이고, k8s 위에서 도는 app 로그는 k8s log(node fs)로 남는다.

**Log collector**: fluent-bit와 fluentd로 로그를 수집한다. fluent-bit은 pod 로그를, fluentd는 Lambda(CloudWatch) 로그를 맡는다. 수집한 로그는 Kafka로 보낸다. 필요하면 pod, namespace, HW 정보 같은 추가 정보를 로그 metadata로 붙인다.

**Kafka(MSK)**: 로그가 저장되기 전까지 buffer 역할을 한다. Loki나 log forwarder에 장애가 나도 로그를 잃지 않는다. AWS managed service를 쓴다. Loki ingester replica를 1개만 쓰는 대신 Kafka로 HA를 해결했다.

**Log Forwarder**: Kafka에서 로그를 consume한다. log collector가 보낸 로그와 metadata를 Loki 인터페이스에 맞춰 Loki로 넘긴다.

**Loki**: 로그 수집, 인덱싱, 압축, 업로드, 쿼리, 캐싱, API 서버를 맡는다. 스토리지는 S3를 쓴다.

**S3**: 로그 chunk와 index 파일을 영구 저장한다. 관리는 Loki가 한다.

**Grafana**: Loki의 GUI 역할을 한다. Loki 소스 기반 alert와 rule도 여기서 건다.


## LogQL 기본 사용법

### 기본 쿼리

LogQL은 Loki의 쿼리 언어다. 로그를 검색·필터링하고, 로그에서 metric을 뽑는다. 쿼리는 log query와 metric query 두 종류로 나뉜다.

### 1. LogQL 쿼리의 기본 구조

기본 구조는 이렇다.

```
{selector} | filter | parser | ... | metric_function
```

- `{selector}`: 로그 스트림을 고르는 label selector
- `filter`: 로그 라인에서 특정 텍스트 패턴을 찾는 필터
- `parser`: 로그 라인을 파싱해서 구조화된 필드를 뽑는 parser
- `metric_function`: 로그 라인으로 metric을 계산하는 함수

### 2. 로그 쿼리

log query는 로그 스트림을 고르고 거른다.

**label selector**

label selector는 중괄호 `{}` 안에 key-value 쌍으로 쓴다.

```
{container_name="gunicorn"}
```

`container_name` label이 `gunicorn`인 스트림을 고른다.

**필터링**

파이프 `|` 뒤에 필터를 붙여 로그 라인에서 특정 문자열을 찾는다.

```
{container_name="gunicorn"} |= "error"
```

위 스트림에서 `"error"`가 들어간 로그 라인만 남긴다.

**네거티브 필터**

특정 문자열이 없는 로그 라인을 찾을 때는 `!=`를 쓴다.

```
{container_name="gunicorn"} != "info"
```

`"info"`가 들어간 로그 라인을 뺀다.

### 3. 메트릭 쿼리

metric query는 로그 라인으로 metric을 계산한다. log query 결과에 `rate` 같은 함수를 적용한다.

**카운트 메트릭**

로그 라인 수를 센다.

```
count_over_time({container_name="gunicorn"}[5m])
```

`gunicorn` 스트림에서 최근 5분 동안 쌓인 로그 라인 수다.

**속도 계산**

로그가 쌓이는 속도는 `rate`로 본다.

```
rate({container_name="gunicorn"}[1m])
```

`gunicorn` 스트림의 로그 생성 속도를 1분 구간으로 계산한다.

### 4. 로그 라인 파싱

`| json`이나 `| logfmt` 같은 parser로 로그 라인을 파싱해서 필드를 뽑을 수 있다.

**JSON 파서**

```
{container_name="gunicorn"} | json
```

`gunicorn` 스트림의 로그 라인을 JSON으로 파싱해서 key-value로 바꾼다.

**Logfmt 파서**

```
{container_name="nginx"} | logfmt
```

`nginx` 스트림의 로그 라인을 logfmt로 파싱해서 key-value로 바꾼다.

### 5. 정리

label selector로 스트림을 고르고, filter와 parser로 좁히고, 필요하면 metric 함수로 집계한다. 그 밖의 문법은 아래 공식 문서에 있다.

**Reference:**

- https://grafana.com/docs/loki/latest/query/
- https://sbcode.net/grafana/logql/

## Bloom filters 사용법

Bloom filter는 어떤 값이 집합에 들어 있는지 확인하는 hash 기반 확률적 자료구조다. 값을 hash해서 나온 위치의 bit를 bit 배열(bitmask)에서 1로 바꿔 두고, 이 배열을 인덱스로 쓴다.

특징은 세 가지다.

1. False Negative가 없다: Bloom filter가 없다고 하면 그 값은 실제로도 집합에 없다.
2. False Positive는 있다: 있다고 나와도 실제로는 없을 수 있다. hash 충돌 때문이고, 확률은 hash 함수 개수와 bit 배열 크기에 따라 달라진다.
3. 메모리를 적게 쓰고 검색이 빠르다. 대신 원소를 지우기 어렵다.

hash 충돌로 같은 bit를 여러 값이 공유하기 때문에, 값의 hash 위치가 모두 1이어도 집합에 있을 수도 없을 수도 있다. 하나라도 0이면 확실히 없다.

![image.png](../images/loki/image%201.png)

그래서 로그 문자열 색인에 쓴다. Loki는 log message를 n-gram token으로 나누고 token의 hash로 bloom filter를 만든다.

검색할 때 특정 문자열이 없는 로그 chunk를 바로 걸러 낼 수 있으니 S3(혹은 cache)를 덜 뒤진다.

문자열 필터링을 쿼리 맨 앞에 두면 bloom filter를 탄다. 아래 쿼리는 bloom filter 인덱스로 검색해서 응답이 빠르다.

```python
{cluster="prod"} | traceID="3c0e3dcd33e7"
```

**Reference:**

- https://grafana.com/blog/2024/04/09/grafana-loki-3.0-release-all-the-new-features/
