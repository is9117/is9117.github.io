Title: OpenTelemetry + Langfuse 분산추적 시스템 구축
Date: 2026-05-21 14:00
Modified: 2026-05-29 18:24
Tags: backend, infra, observability, llm
Author: 박이삭
Category: infra
Summary: LLM 서비스에 분산 추적을 붙이며 정리한 내용이다. W3C Trace Context, OpenTelemetry의 구조와 OTLP·SDK·instrumentation, Langfuse로 trace를 받고 ClickHouse로 직접 쿼리하는 법까지 다룬다.

## 글의 목적과 대상 독자

LLM을 직접 호출하거나 워크플로우·에이전트 형태로 서비스에 넣는 일이 많아지면서, 분산 추적 없이는 운영하기 어려워졌다. 토큰, 비용, 모델 응답, 외부 API 호출, 벡터 검색, 가드레일까지 요청 하나가 거치는 hop이 워낙 많아서, 로그와 메트릭만으로는 사용자 한 명의 질문 하나가 어떻게 흘러갔는지 따라가기 어렵다.

이런 독자를 생각하고 썼다.

- 분산 추적·OpenTelemetry를 처음 도입하거나 깊이 있게 다시 보고 싶은 백엔드/DevOps 엔지니어
- LLM·에이전트 서비스에 observability를 붙이려는 AI/ML 엔지니어
- OpenTelemetry의 LLM 전용 백엔드로 나온 Langfuse와, 그 OLAP 저장소인 ClickHouse를 어떻게 쓰고 최적화하는지 궁금한 사람

목차는 이렇다.

1. Observability 개념 정리: trace / span / context propagation, W3C TraceContext·Baggage, B3 비교
2. OpenTelemetry: 아키텍처·프로토콜·SDK·경쟁 기술·한계
3. Langfuse: LLM observability를 위한 매니지드/오픈소스 프레임워크
4. ClickHouse: Langfuse의 OLAP 엔진, 직접 쿼리해 vendor-independent로 사용하기
5. 서비스 통합 사례: vendor lock-in 회피 설계·암호화 옵션·실제 코드 예제

---

## 1. Observability란?

### 1.1 세 가지 신호: logs, metrics, traces

observability는 보통 세 가지 데이터로 이뤄진다고 말한다.

| 신호 | 답하는 질문 | 대표 도구 |
|---|---|---|
| **Logs** | "이 시점에 무슨 일이 있었나?" | ELK, Loki, Splunk |
| **Metrics** | "지금 어떤 상태인가? 추세는?" | Prometheus, Datadog, CloudWatch |
| **Traces** | "이 한 요청이 어디를 거쳐 어떻게 흘렀나?" | Jaeger, Zipkin, Tempo, Langfuse |

이 글은 세 번째인 traces를 다룬다. LLM 서비스에서는 요청 하나가 edge API → gateway → 워크플로우 러너 → 벡터 DB → 임베딩 서빙 → LLM 서빙 → 가드레일을 거치는 식으로 hop이 많다. hop마다 토큰, duration, error를 같이 봐야 디버깅도 요금 분석도 성능 튜닝도 할 수 있다.

### 1.2 Trace, Span, Context Propagation

알아야 할 개념은 셋이다.

- **Trace**: 요청 하나의 전체 흐름이다. 사용자가 채팅을 한 번 입력하고 응답을 받을 때까지가 trace 하나다.
- **Span**: trace를 이루는 개별 작업 단위다. "edge가 gateway에 POST 요청을 보냄", "워크플로우가 LLM 서빙을 호출함"이 각각 span 하나다. 부모-자식 관계로 트리를 이룬다.
- **Context Propagation**: trace 식별자(`trace_id`), 부모 span 식별자(`span_id`), 그 밖의 비즈니스 컨텍스트를 서비스 사이에 어떻게 넘길지 정한 규칙이다. 보통 HTTP 헤더로 넘긴다.

```
[trace_id=ab12...c9d3]
chat-edge (root span)
  └── gateway (child span)
        └── workflow (child span)
              ├── vector-search (child span)
              ├── embedding-serving (generation span) [model=bge-m3, tokens=128]
              └── llm-serving (generation span) [model=gpt-4o, input=1520, output=380]
```

위 그림의 span은 모두 같은 `trace_id`를 공유하면서 부모-자식 관계로 묶인다. 이렇게 묶어 주는 게 context propagation이다.

### 1.3 W3C Trace Context

분산 추적 헤더의 사실상 표준은 W3C Trace Context다. 헤더 두 개로 이뤄진다.

#### traceparent

```
traceparent: 00-{trace_id 32hex}-{span_id 16hex}-{flags 2hex}
예) traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

| 필드 | 길이 | 의미 |
|---|---|---|
| `version` | 1 byte (2 hex) | 현재 `00` |
| `trace-id` | 16 byte (32 hex) | trace 식별자 |
| `parent-id` | 8 byte (16 hex) | 호출 측 span 식별자. 수신 측은 이 span을 부모로 삼아 새 span 생성 |
| `trace-flags` | 1 byte (2 hex) | `01` = sampled, `00` = not sampled |

#### tracestate

vendor 고유 메타데이터를 key-value로 담아 전달하는 헤더다. 여러 백엔드(Jaeger, Datadog 등)를 거치는 환경에서도 vendor마다 자기 컨텍스트가 유지된다.

```
tracestate: vendor1=value1,vendor2=value2
```

### 1.4 W3C Baggage

`traceparent`는 trace 구조(부모-자식 관계)만 넘기고 비즈니스 컨텍스트는 담지 못한다. 비즈니스 컨텍스트는 Baggage로 넘긴다.

```
baggage: userId=u123,sessionId=s456,tenant=acme
```

OpenTelemetry SDK는 baggage에 실린 key를 모든 span의 attribute로 자동 복사할 수 있다. 그러면 `사용자 X의 모든 trace 보기`, `세션 Y의 대화 묶음 보기` 같은 쿼리를 따로 손대지 않고 할 수 있다.

### 1.5 B3와의 비교

W3C 이전에 사실상 표준 자리에 있던 건 Twitter Zipkin이 만든 B3 헤더다. Istio 서비스 메시도 기본은 B3를 쓴다.

| 항목 | B3 (Multi-header) | B3 single | W3C Trace Context |
|---|---|---|---|
| 헤더 수 | 4 (`x-b3-traceid`, `x-b3-spanid`, `x-b3-parentspanid`, `x-b3-sampled`) | 1 (`b3`) | 1 (`traceparent`) + 1 (`tracestate`) |
| trace_id 길이 | 64-bit 또는 128-bit | 동일 | 128-bit 고정 |
| span_id 길이 | 64-bit | 64-bit | 64-bit |
| baggage | 별도 (`baggage-*` 접두사) | 별도 | 표준 `baggage` 헤더 |
| 표준화 주체 | Zipkin/OpenZipkin | 동일 | W3C |
| 도입 시점 | Zipkin 시대 (2012~) | 후속 | 2020 W3C Recommendation |

OpenTelemetry SDK에는 두 propagator가 다 들어 있어서 `OTEL_PROPAGATORS=tracecontext,baggage,b3`처럼 같이 켤 수 있다. 새로 만드는 시스템이라면 W3C TraceContext + Baggage 조합을 권한다.

---

## 2. OpenTelemetry

### 2.1 등장 배경

OpenTelemetry(줄여서 OTel)는 OpenTracing과 OpenCensus 두 진영이 합쳐서 나왔다.

- OpenTracing(2016, CNCF): API 표준 중심, vendor-neutral
- OpenCensus(2017, Google): SDK + 자동 계측 라이브러리 풍부

두 프로젝트가 비슷한 목표를 다른 방식으로 풀다 보니 사용자는 어느 쪽을 골라야 할지 헷갈렸고, 2019년에 둘이 합쳐 OpenTelemetry가 됐다. 2021년 CNCF Incubating에 들어갔고, 그 뒤 Kubernetes 다음으로 CNCF에서 두 번째로 활발한 프로젝트가 됐다.

### 2.2 아키텍처

```
┌─ Application ──────────────────────┐
│  OTel API  (vendor-neutral 계측)    │
│  OTel SDK  (TracerProvider,         │
│             SpanProcessor,          │
│             Exporter)               │
└──────┬──────────────────────────────┘
       │ OTLP/HTTP or OTLP/gRPC
       ▼
┌─ OTel Collector (선택) ──────────────┐
│  Receivers → Processors → Exporters │
│  (배치, 필터링, 변환, fan-out)        │
└──────┬──────────────────────────────┘
       │ 여러 백엔드로 라우팅
       ▼
  Jaeger / Tempo / Datadog / Langfuse / ...
```

- **OTel API**: 애플리케이션 코드가 호출하는 인터페이스다. 구현체에 의존하지 않는다.
- **OTel SDK**: API의 실제 구현체다. span을 만들고 처리해서 exporter에 넘긴다.
- **OTel Collector**: 따로 띄우는 sidecar나 daemon 프로세스다. SDK가 백엔드로 바로 보내도 되지만, 라우팅·변환·배치·재시도를 한곳에 모으려면 Collector를 둔다. 백엔드가 하나고 변환이 필요 없으면 빼도 된다.

### 2.3 프로토콜: OTLP

OTel의 정식 wire protocol은 OTLP(OpenTelemetry Protocol)다.

| 전송 | 인코딩 | 엔드포인트 예 |
|---|---|---|
| gRPC | Protobuf | `:4317`, path: `/opentelemetry.proto.collector.trace.v1.TraceService/Export` |
| HTTP | Protobuf 또는 JSON | `:4318`, path: `/v1/traces` (Langfuse는 `/api/public/otel/v1/traces`) |

페이로드 구조(축약):

```protobuf
message ExportTraceServiceRequest {
  repeated ResourceSpans resource_spans = 1;
}
message ResourceSpans {
  Resource resource = 1;          // service.name, k8s.pod.name, ...
  repeated ScopeSpans scope_spans = 2;
}
message ScopeSpans {
  InstrumentationScope scope = 1; // tracer 이름·버전
  repeated Span spans = 2;
}
message Span {
  bytes trace_id = 1;             // 16 bytes
  bytes span_id = 2;              // 8 bytes
  bytes parent_span_id = 4;
  string name = 5;
  fixed64 start_time_unix_nano = 7;
  fixed64 end_time_unix_nano = 8;
  repeated KeyValue attributes = 9;
  Status status = 15;
  // ...
}
```

#### trace_id / span_id 포맷

| 항목 | 크기 | 표현 | 비고 |
|---|---|---|---|
| `trace_id` | 16 byte / 128-bit | 32-자리 hex | 0이면 invalid |
| `span_id` | 8 byte / 64-bit | 16-자리 hex | 0이면 invalid |

128-bit trace_id는 UUID와 크기가 같다. UUID 기반 trace 시스템에서 옮겨 올 때는 UUID에서 dash만 빼면 그대로 OTel trace_id로 이어 쓸 수 있다.

### 2.4 SDK 구성 요소

Python SDK 기준으로 주요 객체를 짚어 보면 이렇다.

```python
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.propagate import set_global_textmap
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.baggage.propagation import W3CBaggagePropagator
from opentelemetry.propagators.composite import CompositePropagator

# 1) Resource — 모든 span에 붙는 프로세스 차원의 속성
resource = Resource.create({
    "service.name": "edge-api",
    "deployment.environment": "prod",
})

# 2) TracerProvider — Span 발급 공장
provider = TracerProvider(resource=resource)

# 3) Exporter — 어디로 보낼지
exporter = OTLPSpanExporter(endpoint="http://otel-backend:4318/v1/traces")

# 4) SpanProcessor — 어떻게 보낼지 (Batch 권장)
provider.add_span_processor(BatchSpanProcessor(exporter))

trace.set_tracer_provider(provider)

# 5) Propagator — 어떻게 전파할지
set_global_textmap(CompositePropagator([
    TraceContextTextMapPropagator(),
    W3CBaggagePropagator(),
]))
```

### 2.5 Instrumentation: Auto vs Manual

#### Auto-instrumentation

라이브러리마다 monkey-patch를 걸어 span을 자동으로 만들고 헤더를 inject/extract한다. 아래 4개만 켜면 Python 백엔드는 사실상 코드를 한 줄도 더 쓰지 않고 분산 추적이 된다.

```python
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.aiohttp_client import AioHttpClientInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor

FastAPIInstrumentor.instrument_app(app, excluded_urls="health,healthcheck")
AioHttpClientInstrumentor().instrument()
HTTPXClientInstrumentor().instrument()
RequestsInstrumentor().instrument()
```

#### Manual instrumentation

auto-instrumentation이 적용되지 않는 곳(Python step 함수, RabbitMQ consumer 등)은 span을 직접 만든다.

```python
tracer = trace.get_tracer("my.module")

with tracer.start_as_current_span("vector-search") as span:
    span.set_attribute("vdb.collection", collection_name)
    span.set_attribute("vdb.query", query)
    docs = await vdb.search(query)
    span.set_attribute("vdb.result_count", len(docs))
```

### 2.6 커스터마이징

실무에서 거의 반드시 한 번은 건드리게 되는 지점이다.

| 커스터마이징 | 용도 |
|---|---|
| `IdGenerator` | trace_id 생성 로직 교체 (예: 레거시 UUID 승계) |
| 커스텀 `TextMapPropagator` | 자사 헤더(`x-mycorp-trace-id`)를 W3C와 병행 |
| 커스텀 `SpanProcessor` | 헬스체크·내부 polling span 필터링, baggage → attribute 자동 복사 |
| 커스텀 Resource Detector | K8s pod·node·container 정보 자동 부착 |
| Sampler | head sampling (`ParentBased`, `TraceIdRatioBased`), tail sampling |

아래는 일부 라우트를 trace에서 빼고, baggage를 attribute로 자동 복사하는 설정이다.

```python
from opentelemetry.processor.baggage import BaggageSpanProcessor, ALLOW_ALL_BAGGAGE_KEYS

provider.add_span_processor(BaggageSpanProcessor(ALLOW_ALL_BAGGAGE_KEYS))
provider.add_span_processor(BatchSpanProcessor(exporter))

FastAPIInstrumentor.instrument_app(
    app,
    excluded_urls=",".join(["health", "healthcheck", "/auth/", "/metrics"]),
    exclude_spans=["receive", "send"],  # ASGI internal 0ms span 제거
)
```

### 2.7 유사·경쟁 기술

OTel 이전부터 있었고 지금도 함께 쓰이는 도구다.

| 시스템 | 위치 | OTel과의 관계 |
|---|---|---|
| **Jaeger** | trace backend (CNCF) | OTLP 수신 가능. UI·storage 제공 |
| **Zipkin** | trace backend | OTLP 수신 가능. B3 헤더의 본거지 |
| **Grafana Tempo** | trace backend | OTLP 네이티브, 비용 최적화 |
| **Datadog APM** | SaaS APM | OTLP 수신 또는 dd-trace SDK |
| **AWS X-Ray** | SaaS APM | OTel via ADOT(AWS Distro for OTel) |
| **Honeycomb / Lightstep** | SaaS observability | OTLP 네이티브 |
| **Elastic APM** | self-host/SaaS | OTel intake |
| **Langfuse** | LLM trace backend | OTLP `/api/public/otel/v1/traces` 직접 수신 |

거의 모든 backend가 OTLP를 받는다. 그래서 애플리케이션은 OTel SDK 하나로 짜 두고, 백엔드를 바꿀 때는 endpoint URL만 바꾸면 된다.

### 2.8 한계

- **Cardinality 폭주**: span attribute에 user_id, request_id 같은 high-cardinality 값을 마구 넣으면 backend의 index가 급격히 커진다. first-class 필터 key와 아닌 key를 처음부터 나눠서 설계해야 한다.
- **Sampling tradeoff**: head sampling은 싸지만 결정하는 시점에 trace의 끝을 보지 못해서 에러 trace가 버려질 수 있다. tail sampling은 정밀한 대신 Collector의 메모리와 CPU를 쓴다.
- **Semantic convention 변화**: `gen_ai.*` semantic convention은 2024~2025년에도 계속 바뀌고 있다. key 이름이 deprecate되거나 새로 생길 수 있으니 가능하면 추상화 레이어를 한 겹 둔다.
- **Cold path overhead**: BatchSpanProcessor 큐가 가득 차거나 exporter가 느려지면 application latency까지 영향을 받는다. 큐 size와 flush interval을 튜닝해야 한다.
- **SDK 안정성 차이**: 언어마다 SDK와 instrumentation 라이브러리의 성숙도가 다르다. Python, Java, Go, Node.js는 GA고, 나머지는 beta거나 일부만 지원한다.

---

## 3. Langfuse: LLM observability framework

### 3.1 왜 LLM 전용 backend가 필요한가

Jaeger, Tempo 같은 일반 trace 백엔드는 span tree·duration·error 분석에 맞춰져 있어서, LLM 서비스에 필요한 아래 기능은 제대로 지원하지 못한다.

- 모델별 input/output 토큰 합산·비용 산출
- 프롬프트 버전 추적·A/B 테스트
- 사용자 피드백 점수 부착
- 사람이나 평가 모델이 매기는 LLM 응답 scoring
- 대용량 input/output 본문(수십 KB ~ 수 MB) 저장

Langfuse는 이 영역을 겨냥한 오픈소스/매니지드 LLM observability 플랫폼이다.

### 3.2 주요 기능

| 기능 | 설명 |
|---|---|
| Tracing | OTel OTLP 네이티브 수신. trace tree·duration·error 표준 기능 |
| Large I/O 저장 | 큰 사이즈(예 256 KB 초과) input/output을 별도 object storage(MinIO/S3)로 오프로드, span에는 reference token만 |
| 비용·토큰 트래킹 | 모델별 단가 카탈로그 내장. `gen_ai.usage.*` 또는 `langfuse.observation.usage_details` 속성으로 자동 합산 |
| Scoring / Feedback | trace·observation에 사람·모델 평가 점수 부착 (numeric/boolean/categorical) |
| Prompt Management | 프롬프트 템플릿 버저닝, A/B 테스트, trace와 prompt 연결 |
| Dashboard | 모델별·세션별·사용자별 비용·latency·error 시각화 |

### 3.3 아키텍처

self-host하면 한 클러스터 안에 이런 구성이 뜬다.

```
┌─ Langfuse Stack ────────────────────────────────────┐
│                                                     │
│  ┌─────────────┐         ┌──────────────┐           │
│  │ langfuse-web│         │langfuse-worker│          │
│  │  (Next.js)  │         │  (Node.js)   │           │
│  │  UI + API   │         │  Queue worker│           │
│  └──────┬──────┘         └──────┬───────┘           │
│         │                       │                   │
│  ┌──────┴──────┐ ┌────────┐    │  ┌─────────────┐   │
│  │ PostgreSQL  │ │ Redis  │◀───┘  │ ClickHouse  │   │
│  │ (사용자/세션   │ │  (큐)  │       │ (telemetry) │   │
│  │  /트랜잭션)   │ └────────┘       │  3 replica  │   │
│  └─────────────┘                  └─────────────┘   │
│                                                     │
│            ┌────────────────┐                       │
│            │     MinIO      │ ← 대용량 input/output   │
│            │  (S3 호환)      │                       │
│            └────────────────┘                       │
└─────────────────────────────────────────────────────┘
```

| 컴포넌트 | 역할 |
|---|---|
| **Web** | UI(Next.js), Public API, OTLP/HTTP receiver, tRPC server |
| **Worker** | Redis 큐 consume → 정규화·indexing → ClickHouse·MinIO 적재 |
| **ClickHouse** | telemetry 메인 OLAP 저장소 (trace·observation·score) |
| **PostgreSQL** | 트랜잭셔널 데이터: 사용자/프로젝트/세션 설정/API key/Dashboard |
| **Redis** | 인입 이벤트 버퍼링 + 캐시 |
| **MinIO** | 대용량 input/output 원본, blob storage 추적 |

### 3.4 데이터 구조

| 엔티티 | 설명 | 저장 위치 |
|---|---|---|
| **Trace** | 1 요청의 최상위 단위. root span이 만들어내는 묶음 | ClickHouse `traces` |
| **Observation** | trace 내 개별 span. type은 `SPAN` / `GENERATION` / `EVENT` | ClickHouse `observations` |
| **Session** | 여러 trace를 묶는 그룹(`session.id`). 1 대화 = 1 session | `traces.session_id` 인덱스 |
| **User** | 사용자 식별자(`user.id`) | `traces.user_id` 인덱스 |
| **Score** | trace·observation에 부착되는 평가 점수 | ClickHouse `scores` |

### 3.5 Langfuse SDK · OTel · API 관계

진입점 세 개가 모두 같은 백엔드로 간다.

| 진입점 | 언제 쓰나 | 특징 |
|---|---|---|
| **OTel SDK + OTLP** | 표준 분산 추적이 우선인 백엔드 | vendor-neutral. backend를 Jaeger 등으로 바꾸기 쉬움 |
| **Langfuse SDK** | LangChain·Flowise 등과 깊이 통합 | callback handler 한 줄로 LLM 호출 자동 추적, prompt 관리 등 native 기능 노출 |
| **Langfuse Public REST API** | 서버 측 직접 호출 | Score 부착, Media 업로드, batch ingest 등 |

Langfuse는 OTel SDK(+ OTLP)로 보내든 Langfuse SDK로 보내든 다 받는다. OTel SDK가 보낸 span도 attribute prefix(`langfuse.trace.*`, `langfuse.observation.*`)를 보고 UI의 first-class 필드로 매핑한다.

### 3.6 Span emit flow

```
Application (OTel SDK, BatchSpanProcessor)
  │  POST {langfuse-web}/api/public/otel/v1/traces  (OTLP/HTTP, batch)
  ▼
langfuse-web (Next.js OTLP receiver)
  │  파싱 → 정규화 → 큐 publish
  ▼
MinIO (raw temp store)             ← 대용량 input/output 원본
  │
  ▼
Redis (queue)                       ← 인입 이벤트 버퍼링
  │
  ▼
langfuse-worker
  │  큐 consume → attribute 매핑
  ▼
┌─────────────────┐     ┌──────────────────┐
│ ClickHouse      │     │ PostgreSQL       │
│ traces /        │     │ session 트랜잭션   │
│ observations /  │     │ (필요한 경우)       │
│ scores          │     │                  │
└─────────────────┘     └──────────────────┘
```

### 3.7 공통 속성: 무엇을 넣어야 하나

모든 span에 있으면 좋은 attribute다.

| Attribute | 출처 | 비고 |
|---|---|---|
| `service.name` (Resource) | `OTEL_SERVICE_NAME` | 프로세스 식별 |
| `deployment.environment` (Resource) | 환경변수 | `dev` / `staging` / `prod` |
| `k8s.pod.name`, `k8s.namespace.name` | env / detector | 인프라 컨텍스트 |
| `http.request.method`, `http.route` | auto-instrumentation | HTTP 표준 |
| `user.id`, `session.id` | baggage | 사용자·세션 그룹핑 |

### 3.8 first-class 메타데이터 vs catch-all (indexable)

Langfuse는 attribute prefix에 따라 ClickHouse에 저장하는 위치가 다르고, 저장 위치에 따라 검색·필터 가능 여부가 갈린다.

| Attribute prefix | ClickHouse 매핑 | 필터링 |
|---|---|---|
| `langfuse.trace.metadata.<key>` | `traces.metadata['<key>']` (Map column, bloom filter) | ✅ UI에서 직접 필터 |
| `langfuse.observation.metadata.<key>` | `observations.metadata['<key>']` (Map column, bloom filter) | ✅ UI에서 직접 필터 |
| 일반 OTel attribute (`http.request.method`) | `metadata['attributes']` JSON 문자열 | ❌ JSON 파싱 필요 |
| Resource attribute (`service.name`) | `metadata['resourceAttributes']` JSON 문자열 | ❌ 동일 |

검색이나 집계에 자주 쓸 key는 꼭 `langfuse.{trace,observation}.metadata.*` 접두사로 emit한다. 아무 prefix 없이 넣으면 ClickHouse에서 JSON을 풀어야 한다.

### 3.9 토큰 사용량 속성

```python
span.set_attribute("langfuse.observation.type", "generation")

# OTel GenAI semantic convention
span.set_attribute("gen_ai.request.model", model)
span.set_attribute("gen_ai.response.model", actual_model)
span.set_attribute("gen_ai.usage.input_tokens", prompt_tokens)
span.set_attribute("gen_ai.usage.output_tokens", completion_tokens)

# Langfuse native (둘 다 인식, 병행해도 OK)
span.set_attribute("langfuse.observation.model.name", model)
span.set_attribute("langfuse.observation.usage_details",
                   json.dumps({"input": prompt_tokens, "output": completion_tokens}))
```

Langfuse는 `gen_ai.*`와 `langfuse.*`를 둘 다 인식한다. 다른 backend와도 호환하려면 OTel 표준 key를 먼저 넣고 Langfuse 전용 key는 선택으로 둔다.

### 3.10 Input / Output 속성

```python
span.set_attribute("langfuse.observation.input", json.dumps(request_body))
span.set_attribute("langfuse.observation.output", json.dumps(response_body))
```

일정 크기(예: 256 KB)를 넘으면 Media API로 따로 올리고 reference token만 남기는 방법도 있다.

```
@@@langfuseMedia:type=text/plain|id={22-char-base62}|source=file@@@
```

### 3.11 그 외 자주 쓰는 속성

| Attribute | 용도 |
|---|---|
| `langfuse.trace.name` | trace 표시 이름 (root span only) |
| `langfuse.trace.tags` | trace 태그 배열 |
| `langfuse.observation.level` | `DEBUG` / `DEFAULT` / `WARNING` / `ERROR` |
| `langfuse.observation.status_message` | 에러 메시지 |
| `langfuse.observation.prompt.name` | 프롬프트 관리와 연결 |
| `langfuse.observation.prompt.version` | 프롬프트 버전 |
| `langfuse.observation.completion_start_time` | TTFT (Time To First Token) |

---

## 4. ClickHouse: Langfuse의 OLAP 엔진

### 4.1 왜 ClickHouse를 이해해야 하나

Langfuse를 셋업해 두면 평소에는 ClickHouse가 보이지 않는다. 그런데 아래 상황에서는 ClickHouse 자체를 알아야 한다.

- **vendor-independent 쿼리**: Langfuse Web API/UI를 거치지 않고 ClickHouse를 직접 쿼리하면, 서비스 로직(어드민 대시보드의 토큰 합산, CSV 다운로드 등)을 Langfuse에 묶지 않고 OTel 표준에만 묶어 둘 수 있다. Langfuse를 Tempo나 Jaeger로 바꿔도 쿼리 코드는 SQL 그대로다.
- **고성능 쿼리**: 시계열·집계 쿼리는 ClickHouse columnar 엔진이 가장 강한 분야다.
- **트러블슈팅**: 데이터 누락, 중복, schema 마이그레이션을 디버깅할 때는 SQL로 직접 보는 게 빠르다.

### 4.2 ClickHouse 특성

| 특성 | 의미 |
|---|---|
| **Columnar** | 컬럼별로 저장. 시계열·집계 쿼리에서 IO 효율이 매우 높음 |
| **Vectorized execution** | 한 번에 한 행씩 처리하지 않고 컬럼 chunk 단위로 SIMD 활용 |
| **MPP (Massively Parallel Processing)** | 노드·코어 단위 병렬 |
| **Read-optimized** | 대량 insert + 대량 scan에 최적. 단건 update/delete는 비효율 |
| **압축** | LZ4 / ZSTD codec, columnar 특성상 압축률 매우 높음 |

### 4.3 아키텍처

#### 4.3.1 스토리지 엔진: MergeTree family

ClickHouse 테이블은 거의 다 MergeTree 계열 엔진을 쓴다.

| 엔진 | 용도 |
|---|---|
| `MergeTree` | 기본 |
| `ReplicatedMergeTree` | ZooKeeper/Keeper 기반 replication |
| `ReplacingMergeTree` | 같은 정렬키 row가 들어오면 새 버전이 옛 버전을 덮어씀 (Merge 시점에) |
| `SummingMergeTree` | 같은 정렬키 row를 합산 |
| `AggregatingMergeTree` | aggregation state 저장 |
| `CollapsingMergeTree` | 양수/음수 sign 컬럼으로 row 삭제 표현 |

Langfuse는 `ReplicatedReplacingMergeTree`를 쓴다. 같은 id가 들어오면 `event_ts`가 큰 쪽이 최종으로 남는데, 머지가 끝나기 전에는 중복이 보일 수 있어서 쿼리에 `FINAL`을 붙이는 게 안전하다.

#### 4.3.2 쿼리 엔진

- Push-based pipeline
- Filter pushdown, projection pruning, partition pruning
- JOIN 알고리즘: hash, partial merge, parallel hash, grace hash 등

#### 4.3.3 Quorum: ClickHouse Keeper

분산 ClickHouse는 메타데이터와 replication 합의에 ZooKeeper나 ClickHouse Keeper(자체 구현한 Raft)가 필요하다. 요즘은 Keeper가 표준이다.

- 클러스터당 보통 3 노드 (1 leader + 2 follower)
- DDL 동기화, replication queue, leader election 담당

#### 4.3.4 분산 아키텍처

| 개념 | 설명 |
|---|---|
| **Shard** | 데이터 수평 파티션. 한 shard는 여러 replica로 복제 가능 |
| **Replica** | 한 shard의 사본. read·HA·failover |
| **Distributed table engine** | shard들을 가상화한 fan-out 엔진. INSERT는 fan-out·라운드로빈, SELECT는 fan-out·merge |
| **Cluster** | shard·replica의 토폴로지를 정의한 논리 단위 |

```
                ┌──────── Distributed table ────────┐
                │  (no data, only metadata)         │
                └────┬─────────────┬─────────────┬──┘
                     ▼             ▼             ▼
              ┌─ Shard 1 ─┐  ┌─ Shard 2 ─┐ ┌─ Shard 3 ─┐
              │ Replica A │  │ Replica A │ │ Replica A │
              │ Replica B │  │ Replica B │ │ Replica B │
              │ Replica C │  │ Replica C │ │ Replica C │
              └───────────┘  └───────────┘ └───────────┘
                     ↑             ↑             ↑
                     └──── Keeper / ZooKeeper ────┘
```

#### 4.3.5 백업

- `BACKUP TABLE/DATABASE TO Disk('backups', ...)`/`RESTORE` 명령 (built-in)
- `clickhouse-backup` (Altinity)
- 파티션 freeze + 디스크 hardlink로 일관 스냅샷
- S3 backup destination 지원

#### 4.3.6 인덱스

| 종류 | 설명 |
|---|---|
| **Primary index** | ordering key 기준 sparse index. 8192 row 단위로 한 마크 |
| **Skip indexes** | secondary index 비스무리한 보조 구조. 아래 세 가지가 자주 쓰임 |
| `bloom_filter` | 키 존재 가능성 검사. equality 필터에 강함 |
| `minmax` | 컬럼의 min/max 캐시. range 필터에 강함 |
| `set(N)` | 컬럼의 distinct 값 set 캐시. 작은 cardinality에 강함 |

Langfuse는 `traces.metadata`, `observations.metadata` Map 컬럼의 key와 value 양쪽에 bloom filter를 걸어 둔다. 그래서 `metadata['serving_id'] = '...'` 같은 쿼리가 인덱스를 탄다.

#### 4.3.7 파티션

- 흔히 `PARTITION BY toYYYYMM(timestamp)`처럼 월별로 나눈다.
- 파티션 단위로 `DROP`, `ATTACH`, `DETACH`, `FREEZE`, `TTL`을 할 수 있다.
- 쿼리 WHERE에 파티션 컬럼 조건이 있으면 partition pruning으로 읽을 범위가 바로 줄어든다.

#### 4.3.8 기타 특수 기능

| 기능 | 설명 |
|---|---|
| **TTL** | row·column 단위 자동 만료/삭제, 또는 cold storage 이동 |
| **Materialized view** | INSERT 시 자동 트리거해 사전 집계 테이블 채움 |
| **Projection** | 같은 데이터의 다른 ordering·집계 버전을 한 테이블 안에 저장 |
| **Codec** | 컬럼별 압축 알고리즘 지정 (`Delta`, `DoubleDelta`, `Gorilla`, `ZSTD` 등) |
| **Dictionaries** | 외부 데이터(MySQL/HTTP 등)를 KV 형태로 in-memory 로드해 JOIN 대체 |

### 4.4 ClickHouse 쿼리 최적화

LLM trace 시나리오에서 효율 차이가 가장 큰 6가지다.

#### 4.4.1 `FINAL`로 중복 제거 보장

```sql
SELECT id, trace_id, start_time, end_time, metadata
FROM observations FINAL
WHERE trace_id = 'abc...'
```

`ReplacingMergeTree`에서 머지가 끝나기 전의 중복 row를 거르려면 `FINAL`이 필요하다. 비용이 드니까 꼭 필요한 데이터셋에만 쓴다. trace 상세처럼 정확해야 하는 경로에서는 켜고, 대시보드 집계처럼 약간의 noise를 감수할 수 있는 곳에서는 끈다.

#### 4.4.2 `FINAL` 회피: CTE + `LIMIT 1 BY`로 skip index 살리기

`FINAL`은 정확하지만 비싸다. `ReplacingMergeTree`의 중복을 쿼리 시점에 강제로 머지해서 없애느라 skip index를 못 쓰고 대상 파트를 풀스캔하는 경향이 있다. 채팅 로그 상세 조회 같은 hot path에서는 이게 그대로 응답 지연이 된다.

Langfuse는 `FINAL`을 아예 빼고, 중복은 CTE 안에서 `LIMIT 1 BY`로 직접 거른다.

```sql
-- Langfuse getCostForTraces (observations.ts:1202)
-- "Wrapping the query in a CTE allows us to skip FINAL
--  which allows Clickhouse to use skip indexes."
WITH selected_observations AS (
    SELECT o.total_cost
    FROM observations o                 -- FINAL 없음
    WHERE o.project_id = {projectId}
      AND o.trace_id IN ({traceIds})
      AND o.start_time >= {ts} - INTERVAL ...
    ORDER BY o.event_ts DESC
    LIMIT 1 BY o.id, o.project_id        -- 같은 id 중 event_ts 최신 1행만
)
SELECT sum(total_cost) FROM selected_observations
```

`FINAL`은 머지를 강제하고, `ORDER BY event_ts DESC` + `LIMIT 1 BY o.id`는 같은 `id` 중 `event_ts`가 가장 최신인 행만 남긴다. `ReplacingMergeTree`의 dedup semantics를 쿼리로 직접 재현하는 셈이라 결과는 `FINAL`과 논리적으로 같다.

대신 `FINAL`을 쓰지 않으니 ClickHouse가 `WHERE`의 skip index(bloom/minmax)를 제대로 쓰고, 읽는 파트가 줄어든다. 머지가 끝났든 아니든 dedup은 `LIMIT 1 BY`가 해 주니 eventual consistency 문제도 없다.

OTel 프로젝트에서는 Langfuse가 dedup을 아예 건너뛴다.

```ts
// shouldSkipObservationsFinal(projectId)
//   - env LANGFUSE_API_CLICKHOUSE_DISABLE_OBSERVATIONS_FINAL=true → skip
//   - isProjectOtelUser(projectId)                                → skip
// 주석: "OTel projects use immutable spans - no need for deduplication"
```

OTel span은 emit한 뒤 갱신되지 않는 immutable 데이터다. 같은 `id`로 새 버전이 들어올 일이 없으니 중복 자체가 생기지 않고, `FINAL`도 `LIMIT 1 BY`도 필요 없이 평범한 `SELECT`면 된다. count 쿼리도 같은 논리로 약간의 오차를 허용하고 `FINAL`을 뗀다(`// some inaccuracy in count is acceptable`).

비용 순으로 보면 세 단계다.

| 단계 | 방식 | 정확성 | 비용 |
|---|---|---|---|
| 1 | `FROM observations FINAL` | exact, 강제 머지 | 가장 비쌈 (skip index 무력화) |
| 2 | CTE + `LIMIT 1 BY id ORDER BY event_ts DESC` | exact (dedup 직접 재현) | 중간 (skip index 활용) |
| 3 | 평범한 `SELECT` (dedup 생략) | OTel immutable 전제 시 exact | 가장 쌈 |


#### 4.4.3 `project_id` 같은 정렬키 prefix 항상 명시

Langfuse의 ordering key는 `(project_id, type, toDate(start_time), id)`다. 첫 key를 조건에 넣지 않으면 인덱스가 전혀 작동하지 않는다.

```sql
SELECT ...
FROM observations FINAL
WHERE project_id = 'p123'        -- 필수
  AND type = 'GENERATION'        -- 두 번째 ordering key
  AND start_time >= '2026-05-01' -- partition pruning
```

#### 4.4.4 Partition pruning

`toYYYYMM(start_time)`으로 파티션을 나눴다면 WHERE에 `start_time BETWEEN ... AND ...`가 있어야 partition pruning이 된다. 날짜 범위가 없는 쿼리는 풀스캔이 된다.

#### 4.4.5 Map 컬럼 + bloom filter

```sql
SELECT count(), sum(toInt64OrZero(usage_details['input']))
FROM observations FINAL
WHERE project_id = 'p123'
  AND metadata['service'] = 'serving'
  AND metadata['resource_id'] = '484'
  AND start_time BETWEEN '2026-05-01' AND '2026-05-15'
```

`metadata['key']` equality 비교는 bloom filter 덕에 빨라진다.

#### 4.4.6 JOIN 시 양쪽 다 `FINAL`

```sql
SELECT o.id, o.trace_id, o.start_time, t.session_id, t.user_id
FROM observations FINAL AS o
LEFT JOIN traces FINAL AS t ON o.trace_id = t.id
WHERE o.project_id = 'p123'
  AND o.start_time BETWEEN '2026-05-01' AND '2026-05-15'
```

한쪽만 `FINAL`이면 남은 중복 row가 JOIN에서 카테시안 곱으로 불어날 수 있다.

---

## 5. 서비스 통합: 실제 적용 사례

### 5.1 설계 원칙

통합 전략의 뼈대는 네 가지다.

1. **OTel 표준 우선**: 애플리케이션 코드는 `opentelemetry.*` 패키지만 import하고, Langfuse SDK는 되도록 쓰지 않는다. backend를 바꿀 때 고칠 코드가 적다.
2. **Langfuse를 trace storage / UI로**: self-host든 cloud든 OTLP/HTTP 엔드포인트(`/api/public/otel/v1/traces`)로 바로 보낸다.
3. **OTel Collector 미도입(선택)**: backend가 하나면 SDK가 직접 보내고, 운영할 컴포넌트를 하나 줄인다. 백엔드가 여러 개(예: Langfuse + Tempo)가 되거나 attribute 변환이 필요해지면 그때 Collector를 넣는다.
4. **서비스 로직은 ClickHouse 직접 쿼리**: admin 대시보드의 토큰 합산, CSV 다운로드 같은 경로는 Langfuse REST API보다 ClickHouse SQL이 훨씬 빠르고 vendor에 묶이지도 않는다.

```
┌─ Service Layer (서비스 로직) ────────────────┐
│  - 대시보드 토큰 합산                          │
│  - CSV 다운로드                               │
│  - 사용자별·모델별 통계                        │
└────────────┬────────────────────────────────┘
             │ SQL (Vendor-independent)
             ▼
       ┌──────────────┐
       │ ClickHouse   │←─ Langfuse worker가 적재
       └──────────────┘
             ▲
             │ OTLP/HTTP
       ┌─────┴────────┐
       │ Application  │ — OTel SDK만 사용
       │ (FastAPI)    │
       └──────────────┘
```

### 5.2 Single source of truth: dual-write 없음

레거시 trace 시스템과 비교하면 운영에서 가장 큰 이득은 사용자 input/output을 별도 테이블에 따로 쓰지 않아도 된다는 점이다.

OTel span의 `langfuse.observation.input` / `.output` attribute가 그대로 ClickHouse `observations.input` / `.output`에 들어간다. trace 메타데이터는 Mongo나 RDB에, 본문은 다른 컬렉션이나 object storage에 쓰는 식으로 dual-write, dual-read를 만들 필요가 없다. CSV 다운로드도 채팅 로그 복원도 SQL 하나로 끝난다.

### 5.3 암호화 옵션

LLM 서비스는 사용자 질문과 답변에 PII가 섞이는 게 일상이다. 방법은 크게 두 갈래다.

#### 5.3.1 Langfuse Cloud Enterprise: KMS-managed encryption-at-rest

Langfuse Cloud의 Enterprise tier에는 ClickHouse, MinIO, PostgreSQL을 포함한 data plane 전반에 KMS 기반 encryption-at-rest가 들어 있다. 키를 직접 관리하지 않고도 컴플라이언스 요구를 맞출 수 있다.

#### 5.3.2 OSS Self-host: 옵트아웃, 직접 구현

OSS edition에는 이 기능이 없어서 암호화 레이어를 직접 얹어야 한다. 흔히 쓰는 패턴이 두 가지다.

**옵션 A: 뷰어 측 decrypt reverse proxy**

```
Browser/admin-front (iframe)
       │
       ▼
 decrypt-proxy (FastAPI)  ← 응답에서 input/output 평문 복호화
       │
       ▼
 langfuse-web (Next.js)   ← 암호문 그대로 응답
       │
       ▼
 ClickHouse (암호문 저장)
```

- 애플리케이션이 OTel로 emit하기 직전에 PII 필드를 암호화한다(AES-256-GCM 등).
- ClickHouse에는 암호문이 저장된다.
- 뷰어에 보여 주는 시점에만 proxy가 평문으로 바꾼다.
- proxy에서 권한 검증, iframe CSP 헤더 삽입, 서비스 계정 로그인까지 같이 처리할 수 있어서 보안 통제가 한곳에 모인다.

**옵션 B: 앱 단 마스킹/암호화 (값 단위)**

```python
# 비-LLM 서비스(채팅 메시지 등)는 민감 필드만 값 암호화
SENSITIVE_KEYS = {"question", "text", "message", "pageContent"}

def encrypt_payload(data, keys):
    if isinstance(data, dict):
        return {
            k: crypter.encrypt(v) if k in keys and isinstance(v, str)
               else encrypt_payload(v, keys)
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [encrypt_payload(x, keys) for x in data]
    return data
```

- JSON 구조는 그대로 두고 값만 암호화한다. metadata는 검색할 수 있고 본문만 읽을 수 없다.
- LLM 추론 호출처럼 payload 전체가 민감하면 `crypter.encrypt(json.dumps(...))`로 통째로 암호화해서 base64 blob 하나로 저장한다.

### 5.4 코드 예제: Python OTel SDK 통합

edge API 서비스에 OTel + Langfuse를 붙이는 최소 코드다.

```python
# otel_setup.py
import base64
import os
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.aiohttp_client import AioHttpClientInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.processor.baggage import ALLOW_ALL_BAGGAGE_KEYS, BaggageSpanProcessor
from opentelemetry.propagate import set_global_textmap
from opentelemetry.propagators.composite import CompositePropagator
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.baggage.propagation import W3CBaggagePropagator


def setup_otel(app: FastAPI) -> None:
    service_name = os.environ["OTEL_SERVICE_NAME"]
    langfuse_base = os.environ["LANGFUSE_BASE_URL"]
    pk = os.environ["LANGFUSE_PUBLIC_KEY"]
    sk = os.environ["LANGFUSE_SECRET_KEY"]

    # 1) Resource
    resource = Resource.create({
        "service.name": service_name,
        "deployment.environment": os.environ.get("ENV", "dev"),
    })

    # 2) Exporter — Langfuse OTLP/HTTP 직접 송신
    auth = base64.b64encode(f"{pk}:{sk}".encode()).decode()
    exporter = OTLPSpanExporter(
        endpoint=f"{langfuse_base}/api/public/otel/v1/traces",
        headers={"Authorization": f"Basic {auth}"},
    )

    # 3) Propagator
    set_global_textmap(CompositePropagator([
        TraceContextTextMapPropagator(),
        W3CBaggagePropagator(),
    ]))

    # 4) TracerProvider
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BaggageSpanProcessor(ALLOW_ALL_BAGGAGE_KEYS))
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    # 5) Auto-instrumentation
    FastAPIInstrumentor.instrument_app(
        app,
        excluded_urls="health,healthcheck,/auth",
        exclude_spans=["receive", "send"],
    )
    AioHttpClientInstrumentor().instrument()
    HTTPXClientInstrumentor().instrument()
```

미들웨어에서 Langfuse first-class 메타데이터를 넣는 부분이다.

```python
# otel_middleware.py
import json
from opentelemetry import baggage, trace
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


class LangfuseAttributeMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, trace_name: str = None, collect_io: bool = False):
        super().__init__(app)
        self.trace_name = trace_name
        self.collect_io = collect_io

    async def dispatch(self, request: Request, call_next):
        span = trace.get_current_span()
        if not span or not span.is_recording():
            return await call_next(request)

        # Root span에만 trace 이름 부여
        if span.parent is None and self.trace_name:
            span.set_attribute("langfuse.trace.name", self.trace_name)

        # 1급 메타 — 검색·필터 가능
        span.set_attribute("langfuse.observation.metadata.http_path", request.url.path)
        span.set_attribute("langfuse.observation.metadata.http_method", request.method)

        # baggage → 1급 메타 승격
        if (s := baggage.get_baggage("session.id")):
            span.set_attribute("langfuse.observation.metadata.session_id", str(s))
        if (u := baggage.get_baggage("user.id")):
            span.set_attribute("langfuse.observation.metadata.user_id", str(u))

        # Request body 캡처 (옵션)
        input_text = None
        if self.collect_io:
            try:
                body = await request.body()
                input_text = body.decode("utf-8", errors="replace")
            except Exception:
                pass

        response = await call_next(request)

        if self.collect_io and input_text:
            span.set_attribute("langfuse.observation.input", input_text)
            # response body 캡처는 StreamingResponse 처리 등 추가 작업 필요

        return response
```

서빙 호출에 LLM 전용 attribute를 붙이는 wrapper다.

```python
# llm_serving_wrapper.py
import json
from opentelemetry import trace
from opentelemetry.trace import SpanKind

tracer = trace.get_tracer("llm.serving")


async def call_llm_with_tracing(model: str, messages: list, *, serving_id: int):
    with tracer.start_as_current_span("llm.completion", kind=SpanKind.CLIENT) as span:
        span.set_attribute("langfuse.observation.type", "generation")
        span.set_attribute("langfuse.observation.metadata.serving_id", str(serving_id))

        # OTel GenAI 표준
        span.set_attribute("gen_ai.request.model", model)

        # 호출
        response = await http_client.post(
            f"http://gateway/serving/{serving_id}/v1/chat/completions",
            json={"model": model, "messages": messages},
        )
        body = response.json()

        # 응답 enrich
        usage = body.get("usage", {})
        span.set_attribute("gen_ai.response.model", body.get("model", model))
        span.set_attribute("gen_ai.usage.input_tokens", int(usage.get("prompt_tokens", 0)))
        span.set_attribute("gen_ai.usage.output_tokens", int(usage.get("completion_tokens", 0)))
        span.set_attribute("langfuse.observation.input", json.dumps(messages))
        span.set_attribute("langfuse.observation.output", json.dumps(body))
        return body
```

### 5.5 코드 예제: ClickHouse 직접 쿼리

서비스 로직의 토큰 합산을 Langfuse REST API 대신 ClickHouse SQL로 처리하는 예시다. clickhouse-connect 패키지를 쓴다.

```python
# token_aggregator.py
import clickhouse_connect

CH = clickhouse_connect.get_client(
    host="clickhouse",
    port=8123,
    username="default",
    password="...",
    database="default",
)


def aggregate_serving_tokens(
    project_id: str,
    serving_id: int,
    revision_id: int,
    start_iso: str,
    end_iso: str,
) -> dict:
    """특정 LLM 서빙 + 리비전의 기간 토큰·요청 수 합산."""
    sql = """
    SELECT
        count() AS request_count,
        sum(toInt64OrZero(usage_details['input']))  AS input_tokens,
        sum(toInt64OrZero(usage_details['output'])) AS output_tokens,
        sum(toInt64OrZero(usage_details['total']))  AS total_tokens
    FROM observations FINAL
    WHERE project_id = {project_id:String}
      AND type = 'GENERATION'
      AND metadata['service'] = 'serving'
      AND metadata['serving_id'] = {serving_id:String}
      AND metadata['serving_revision_id'] = {revision_id:String}
      AND start_time BETWEEN {start:DateTime64(3)} AND {end:DateTime64(3)}
    """
    row = CH.query(
        sql,
        parameters={
            "project_id": project_id,
            "serving_id": str(serving_id),
            "revision_id": str(revision_id),
            "start": start_iso,
            "end": end_iso,
        },
    ).result_rows[0]
    return {
        "request_count": row[0],
        "input_tokens":  row[1],
        "output_tokens": row[2],
        "total_tokens":  row[3],
    }
```

세션의 trace를 한 번에 가져와 채팅 로그를 복원하는 예시다.

```python
def get_session_chat_log(project_id: str, session_id: str) -> list[dict]:
    """한 채팅 세션의 모든 trace를 시간순으로 — root observation의 input/output만 사용."""
    sql = """
    SELECT
        t.id            AS trace_id,
        t.timestamp     AS created_at,
        o.input         AS request_data,
        o.output        AS response_data
    FROM traces FINAL AS t
    LEFT JOIN observations FINAL AS o
        ON o.trace_id = t.id
        AND o.parent_observation_id IS NULL  -- root observation만
    WHERE t.project_id = {project_id:String}
      AND t.session_id = {session_id:String}
      AND t.timestamp >= now() - INTERVAL 30 DAY
    ORDER BY t.timestamp ASC
    """
    rows = CH.query(
        sql,
        parameters={"project_id": project_id, "session_id": session_id},
    ).result_rows
    return [
        {
            "trace_id": r[0],
            "created_at": r[1].isoformat(),
            "request": r[2],
            "response": r[3],
        }
        for r in rows
    ]
```

이 패턴에서 서비스 코드는 Langfuse SDK에도 REST API에도 의존하지 않는다. Langfuse를 Tempo로 바꾸기로 한다면 OTel SDK 통합 코드는 한 줄도 바뀌지 않고, ClickHouse 쿼리 코드만 Tempo의 trace store(예: 자체 ClickHouse 또는 Loki)에 맞춰 SQL을 다시 짜면 된다.

---

## 마무리

- 분산 추적의 표준은 W3C TraceContext + Baggage다. B3는 레거시 호환용으로만 같이 켠다.
- OTel은 API, SDK, OTLP, auto-instrumentation 네 축으로 이뤄진다. 가장 큰 장점은 vendor-neutral이라는 점이다.
- Langfuse는 LLM 전용 backend다. OTLP를 그대로 받고, 검색할 값은 `langfuse.{trace,observation}.metadata.*` prefix로 first-class 메타데이터에 넣는다.
- ClickHouse는 Langfuse의 OLAP 엔진이면서 직접 쿼리할 수 있는 standard 인터페이스다. 쿼리 성능의 절반은 `FINAL`, `project_id`, partition pruning, Map 컬럼 bloom filter에서 갈린다. hot path에서는 `FINAL`을 CTE + `LIMIT 1 BY id`로 우회해 skip index를 살리고, OTel immutable span은 dedup 자체를 건너뛴다.
- 통합 설계는 OTel SDK만 코드에 두고, Langfuse는 backend로, 서비스 로직은 ClickHouse 직접 쿼리로 가져가면 vendor lock-in이 가장 적다.

LLM 서비스가 모놀리식 API에서 워크플로우, 에이전트, 툴 호출 그래프로 커질수록 분산 추적 없이는 운영이 어렵다. 표준에 묶고 백엔드는 갈아 끼울 수 있게 두는 설계가, 결국 1~2년 단위로 바뀌는 LLM 생태계를 가장 안전하게 따라가는 방법이라고 본다.
