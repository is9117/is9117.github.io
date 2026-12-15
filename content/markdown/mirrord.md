Title: (Telepresence OSS 대안) Istio(mTLS) 서비스메시 환경에서 mirrord로 로컬 개발 루프 구성하기
Date: 2026-02-23 17:15
Modified: 2025-02-23 17:15
Tags: Kubernetes, Dev Tool
Author: 박이삭
Category: development
Summary: Istio(mTLS) 서비스메시에서 Telepresence OSS의 intercept가 자꾸 깨지는 원인을 sidecar 구조로 따져 보고, mirrord로 옮긴 이유와 내부 동작, mirrord-config.json과 Makefile로 실제로 쓰는 법을 정리했다.

---

이전 글에서 [Telepresence OSS: 로컬 개발환경 Kubernetes Cluster Network에 “붙이는” 방법]({filename}/markdown/telepresence-oss.md)을 정리했다. 그런데 Istio(mTLS) 서비스메시 환경에서는 Telepresence OSS의 intercept가 제대로 동작하지 않는 일을 여러 번 겪었다. 그 원인을 구조 쪽에서 따져 보고, 같은 환경에서 mirrord로 옮긴 이유와 실제로 쓰는 설정을 적는다.

---

## 0. 목표(개발 시나리오)

목표는 단순하다. 로컬에서 FastAPI/uvicorn(또는 uv run)으로 애플리케이션을 띄우고, 클러스터 내부 DNS와 내부 서비스, mesh 정책이 그대로 걸린 조건에서 실제 트래픽을 로컬로 받아(또는 복제해) 디버깅하면서 코드를 고치고 바로 확인하고 싶었다.

---

## 1. Istio(mTLS)에서 Telepresence intercept가 깨지는 원인 분석

### 1.1 Telepresence intercept의 핵심 동작

Telepresence intercept는 타깃 workload의 트래픽을 개발자 워크스테이션(로컬 머신)으로 보낸다. 공식 문서에도 intercept하면 “대상 포트로 향하는 TCP/UDP 트래픽이 개발자 워크스테이션으로 전송된다”고 적혀 있다. ([Telepresence](https://telepresence.io/docs/reference/engagements/sidecar?utm_source=chatgpt.com))

Microsoft AKS 문서도 Telepresence가 workload Pod에 Traffic Agent를 주입하고 inbound/outbound 트래픽을 로컬 머신으로 reroute한다고 설명한다. ([Microsoft Learn](https://learn.microsoft.com/en-us/azure/aks/use-telepresence-aks?utm_source=chatgpt.com))

클러스터 안 트래픽 경로의 일부가 로컬, 곧 클러스터 밖으로 빠지는 구조다.

### 1.2 Istio mTLS의 전제(왜 ‘사이드카’가 중요한가)

Istio mTLS, 특히 STRICT 모드는 workload 간 통신이 각 workload의 Envoy sidecar를 거치고 sidecar끼리 mTLS handshake를 한다는 전제로 동작한다. sidecar는 Pod 안의 트래픽을 가로채 상대 sidecar와 mTLS 연결을 맺는다. ([Dive Log](https://dive98.blog/posts/istio_mtls_zerotrust/?utm_source=chatgpt.com))

그러니 트래픽 경로가 mesh 안(sidecar 있음)에서 mesh 밖(sidecar 없음)으로 끊기는 구간이 생기면 이런 문제가 나기 쉽다.

- mTLS identity(service account 기반), 정책(AuthorizationPolicy 등), 암호화 전제가 성립하지 않는 구간이 생긴다.
- 트래픽이 Envoy가 기대하는 형태(mTLS로 들어와야 하는 트래픽, 특정 SNI/ALPN/인증서 조건 등)와 어긋나서 handshake가 실패하거나 403/503류로 거부될 수 있다.

### 1.3 “intercept된 트래픽이 로컬로 오는 구간”에서 흔히 깨지는 포인트

Telepresence intercept는 트래픽을 로컬로 내려보내는데, 로컬 프로세스에는 Istio sidecar(Envoy)가 없다. mesh가 workload 간 mTLS를 강하게 요구하는 구성이라면 두 갈래에서 문제가 재현될 수 있다.

1. **트래픽이 Envoy 경로를 제대로 통과하지 못하는 경우**
    
    intercept하면 Telepresence가 Traffic Agent를 주입하고 트래픽이 그걸 거쳐 가게 한다. 그런데 Istio가 주입한 sidecar와 traffic-agent가 의도대로 같이 구성되지 않거나, Istio 환경에서 intercept용 Pod 구성이 기대한 형태로 완성되지 않는 이슈가 보고돼 있다. Istio가 있는 환경에서 intercept할 때 traffic-agent가 제대로 붙지 않은 사례도 있다. ([GitHub](https://github.com/telepresenceio/telepresence/issues/3558?utm_source=chatgpt.com))
    
2. **메시 밖(로컬)로 빠진 트래픽이 mTLS 전제와 충돌하는 경우**
    
    Telepresence 문서 설명대로 대상 포트 트래픽이 워크스테이션으로 전송되면, mesh 쪽에서 보기에는 트래픽이 정책과 암호화가 걸리는 경로 밖으로 빠진다. ([Telepresence](https://telepresence.io/docs/reference/engagements/sidecar?utm_source=chatgpt.com))
    
    Istio mTLS는 기본적으로 sidecar 간 mTLS를 전제로 하니, 이 구간에서 정책·인증·암호화 기대치가 어긋나는 일이 쌓이면 깨지기 쉽다. ([tetrate.io](https://tetrate.io/blog/how-istios-mtls-traffic-encryption-works-as-part-of-a-zero-trust-security-posture?utm_source=chatgpt.com))
    

Telepresence OSS intercept는 트래픽을 로컬(mesh 밖)로 보내도록 설계돼 있어서, Istio(mTLS) STRICT 환경에서는 구조적으로 충돌할 가능성이 크다. Telepresence 이슈에는 OSS가 serviceMesh Helm 값을 지원하지 않는다는 언급도 있어서, mesh에 맞춘 설정을 넣는 것 자체가 막힐 수 있다. ([GitHub](https://github.com/telepresenceio/telepresence/issues/3792?utm_source=chatgpt.com))

이게 내가 mirrord로 옮긴 가장 큰 이유다.

---

## 2. mirrord가 Istio(mTLS) 환경에서 유리한 이유(구조 관점)

![image.png](../images/mirrord/image.png)

mirrord는 로컬 프로세스를 클러스터 컨텍스트에서 실행하는 것처럼 보이게 하는 도구다. 프로세스 레벨에서 system call과 네트워크 호출을 가로채고, 실제 일은 클러스터 안에서 도는 agent가 한다.

공식 아키텍처 문서에 따르면 이렇다.

- `mirrord-agent`는 Kubernetes Job으로 실행되고, 타깃 Pod와 같은 Linux namespace 컨텍스트에서 동작한다. ([MetalBear](https://metalbear.com/mirrord/docs/reference/architecture?utm_source=chatgpt.com))
- outgoing 트래픽은 로컬 프로세스에서 가로채지만, 실제 송신은 agent가 “타깃 Pod에서 나가는 것처럼” 내보낸다. ([MetalBear](https://metalbear.com/mirrord/docs/reference/architecture?utm_source=chatgpt.com))
- 로컬 프로세스의 system call은 `mirrord-layer`가 가로채고, 프로세스는 원격에서 실행한 결과를 돌려받는다. ([GitHub](https://github.com/metalbear-co/mirrord/blob/main/CLAUDE.md?utm_source=chatgpt.com))

Istio(mTLS)에서 이 구조가 중요한 이유는 간단하다. 트래픽의 실제 출발점과 도착점이 mesh 안(타깃 Pod 컨텍스트)에 머물면 Istio가 기대하는 sidecar 기반 mTLS 경로도 그대로 유지된다. ([tetrate.io](https://tetrate.io/blog/how-istios-mtls-traffic-encryption-works-as-part-of-a-zero-trust-security-posture?utm_source=chatgpt.com))

Telepresence처럼 트래픽을 로컬(mesh 밖)로 내려보내는 구간이 핵심 경로에 크게 생기지 않으니, 같은 Istio(mTLS) 환경에서도 충돌할 가능성이 상대적으로 낮다.

---

## 3. mirrord 내부 동작(Under the hood)

### 3.1 구성요소

- **mirrord CLI**: `mirrord exec ...`로 로컬 프로세스를 실행한다.
- **mirrord-layer(로컬)**: 로컬 프로세스에 주입돼 네트워크, DNS, 파일, 환경 접근을 가로챈다. ([GitHub](https://github.com/metalbear-co/mirrord/blob/main/CLAUDE.md?utm_source=chatgpt.com))
- **mirrord-agent(클러스터)**: 타깃 Pod 컨텍스트에서 네트워크와 파일 접근을 대신하고 로컬과 중계한다. ([MetalBear](https://metalbear.com/mirrord/docs/reference/architecture?utm_source=chatgpt.com))

### 3.2 트래픽 흐름 요약

![image.png](../images/mirrord/image%201.png)

**Outgoing(로컬 → 클러스터 내부 서비스 호출)**

- 로컬 프로세스의 connect/DNS 호출을 layer가 가로챈다.
- agent가 타깃 Pod 컨텍스트에서 실제로 연결한다.
- 결과가 로컬로 돌아온다.

목적지 쪽에서 보면 트래픽은 agent가 타깃 Pod에서 내보낸 것이다. ([MetalBear](https://metalbear.com/mirrord/docs/reference/architecture?utm_source=chatgpt.com))

**Incoming(클러스터 → 로컬로 요청 유입)**

mirrord의 incoming 모드는 mirror(복제)와 steal(가로채기) 두 가지다. 로컬에서 실제로 디버깅하려고 나는 steal을 쓴다.

---

## 4. 튜토리얼: 현재 환경(dev 컨텍스트, llmops 네임스페이스)에 적용

### 4.1 설치(공식 설치 스크립트)

```bash
curl -fsSL https://raw.githubusercontent.com/metalbear-co/mirrord/main/scripts/install.sh | bash
mirrord --version
```

mirrord 공식 소개 문서도 mirrord를 로컬 프로세스를 클라우드·스테이징 환경 컨텍스트에서 테스트하는 도구로 소개한다. ([MetalBear](https://metalbear.com/mirrord/docs/overview/introduction?utm_source=chatgpt.com))

---

## 5. 내 설정 파일 + Makefile로 실행하기

### 5.1 mirrord-config.json

내가 쓰는 설정을 그대로 옮겼다.

```json
{
  "kube_context": "dev",
  "target": {
    "path": "deployment/llmops-gateway-api-deployment/container/llmops-gateway-api",
    "namespace": "llmops"
  },
  "feature": {
    "network": {
      "incoming": {
        "mode": "steal",
        "port_mapping": [
          [8087, 8080]
        ]
      },
      "outgoing": {
        "ignore_localhost": true
      }
    }
  }
}
```

- `target.path`: deployment와 container를 명시해서 어떤 workload 컨텍스트를 impersonate할지 고정한다.
- `incoming.mode=steal`: 대상 포트 트래픽을 로컬 프로세스로 가로챈다.
- `port_mapping [[8087,8080]]`: 내 로컬 서버는 8087로 받고, 클러스터 타깃 서비스 포트 8080에 매핑한다.
- `outgoing.ignore_localhost=true`: 로컬에서 localhost로 붙는 호출(로컬 redis, dev tool 등)은 원격으로 돌리지 않는다.

---

### 5.2 Makefile

```makefile
.PHONY: mirrord

mirrord:
	mirrord exec -f mirrord-config.json -- env PROFILE=prod uv run src/main.py
```

실행은 이렇게 한다.

```bash
make mirrord
```

---

## 6. 동작 검증 체크리스트(권장)

1. **클러스터 내부 DNS/서비스 접근이 로컬 프로세스에서 되는지**
    - `.svc.cluster.local` 호출이 로컬에서 성공하는지 본다. 이게 되면 로컬에서 실행하면서 클러스터 내부 컨텍스트로 접근하는 상태다.
2. **Incoming steal이 실제로 로컬 코드로 들어오는지**
    - Ingress/Gateway를 거쳐 대상 서비스에 요청을 보낸다.
    - 로컬 프로세스 로그나 breakpoint에 걸리는지 본다.
3. **Istio 관측(Envoy 로그/정책)**
    - Envoy가 요청을 거부하면 `istio-proxy` 로그부터 본다. Istio 공식 문서도 거부 원인을 찾을 때 Envoy 로그를 확인하라고 권한다. ([Istio](https://istio.io/latest/docs/ops/common-problems/network-issues/?utm_source=chatgpt.com))

---

## 7. 정리: mirrord로 전환하는 이유(telepresence 대비)

Telepresence intercept는 설계상 대상 포트 트래픽을 워크스테이션으로 보낸다([Telepresence](https://telepresence.io/docs/reference/engagements/sidecar?utm_source=chatgpt.com)). Istio mTLS, 특히 STRICT는 sidecar 기반 mTLS 경로를 강하게 전제한다([tetrate.io](https://tetrate.io/blog/how-istios-mtls-traffic-encryption-works-as-part-of-a-zero-trust-security-posture?utm_source=chatgpt.com)). 둘이 만나면 mesh 안에서 로컬(mesh 밖)로 빠지는 구간에서 인증·정책·암호화 전제가 어긋나기 쉽고, 실제로 Istio 환경에서 intercept 문제가 보고돼 왔다([GitHub](https://github.com/telepresenceio/telepresence/issues/3558?utm_source=chatgpt.com)). mirrord는 agent가 타깃 Pod와 같은 컨텍스트에서 돌면서 outgoing 트래픽을 타깃 Pod에서 나가는 것처럼 내보낸다([MetalBear](https://metalbear.com/mirrord/docs/reference/architecture?utm_source=chatgpt.com)).

Istio(mTLS) 환경에서 로컬로 디버깅하면서 고치고 바로 확인하기에는, 내 환경에서는 mirrord 쪽이 더 일관되게 동작했다.