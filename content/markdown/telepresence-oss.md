Title: Telepresence OSS: 로컬 개발환경 Kubernetes Cluster Network에 “붙이는” 방법
Date: 2026-01-15 19:01
Modified: 2026-01-19 11:25
Tags: kubernetes, k8s, dns, tunnel, remote access, vpn
Author: 박이삭
Category: devops
Summary: VPN으로 Kubernetes API에 닿는 macOS 개발 머신을 클러스터 네트워크에 붙이는 방법을 정리했다. Telepresence OSS의 DNS resolution, ClusterIP 접근, intercept 동작과 아키텍처, 설치부터 검증까지 따라 할 수 있게 적었다.

---

## 전제 조건과 환경 가정

이 글은 Telepresence OSS 기준이다. 개발 머신(macOS)은 VPN으로 IDC 내부망에 들어갈 수 있고, 그래서 Kubernetes API server endpoint(kubeconfig context)에도 닿는다고 가정한다. Telepresence는 node에 SSH로 붙지 않고 기본적으로 Kubernetes API의 port-forward로 클러스터와 데이터를 터널링한다. 네트워크 쪽에서는 API에 닿을 수 있는지만 보면 된다. ([telepresence.io](https://telepresence.io/docs/reference/cluster-config))

---

![image.png](../images/telepresence/image.png)

## 1) Introduction to Telepresence

Telepresence는 로컬에서 돌고 있는 개발 프로세스를 원격 Kubernetes 클러스터의 네트워크, service discovery와 묶어서 로컬 코드가 클러스터 안에서 도는 것처럼 동작하게 한다. 2018-05-15에 CNCF Sandbox 프로젝트가 됐고, CNCF 페이지에서 project health와 GitHub stars 같은 지표를 볼 수 있다([CNCF](https://www.cncf.io/projects/telepresence/)). 작성 시점 GitHub stars는 약 7.1k다([GitHub](https://github.com/telepresenceio/telepresence)). 사이트에 case studies가 따로 있어서 어떤 조직이 쓰는지도 공식 채널에서 찾아볼 수 있다([telepresence.io](https://telepresence.io/case-studies)).

![image.png](../images/telepresence/image%201.png)

### Popularity / Activity 비교 (OSS 중심)

아래 수치는 작성 시점에 GitHub UI에 보이던 값이라 바뀔 수 있다.

- **Telepresence (telepresenceio/telepresence)**: Star 7.1k, Issues 27 ([GitHub](https://github.com/telepresenceio/telepresence))
- **mirrord (metalbear-co/mirrord)**: Star 4.8k, Issues 181 ([GitHub](https://github.com/metalbear-co/mirrord))
- **kt-connect (alibaba/kt-connect)**: Star 1.6k, Issues 104 ([GitHub](https://github.com/alibaba/kt-connect/blob/master/docs/en-us/cli/connect.md))
- **kubevpn (kubenetworks/kubevpn)**: Star 1.3k, Issues 0 ([GitHub](https://github.com/kubenetworks/kubevpn))

GitHub Releases에서는 v2.25.2(Dec 26)가 Latest로 표시돼 있고, test/pre-release도 여러 개가 같이 올라온다. ([GitHub](https://github.com/telepresenceio/telepresence/releases))

---

## 2) What it does

### Cluster DNS Resolution from local host

Telepresence는 로컬 DNS resolver를 띄우고, Traffic Manager가 관리하는 namespace 범위 안에서 서비스 이름을 동적으로 resolve한다. 로컬 프로세스는 연결한 namespace의 서비스는 `service-name`만으로, 나머지 관리 대상 namespace의 서비스는 `service-name.namespace`로 부른다. ([telepresence.io](https://telepresence.io/docs/reference/dns))

### ClusterIP / Pod IP access from local host

connect하면 VIF(virtual network interface)를 만들고 cluster의 service subnet과 pod subnet으로 가는 라우팅을 잡는다. 그래서 로컬에서 ClusterIP, Pod IP 대역으로 바로 통신할 수 있다. ([telepresence.io](https://telepresence.io/docs/reference/vpn))

### Remote pod traffic intercept → reroute to local machine

주요 기능 하나가 intercept다. 특정 workload(deploy, replicaset, daemonset 등)의 트래픽을 로컬로 돌려서, 클러스터로 들어오는 요청을 로컬 프로세스가 받게 한다. 그 서비스로 바인딩되는 트래픽 전체가 대상이라 Ingress로 들어오는 트래픽도 포함될 수 있다. production에서는 막거나 강하게 격리하라고 권장한다. ([telepresence.io](https://telepresence.io/docs/2.19/reference/intercepts/cli?utm_source=chatgpt.com))

---

## 3) Architecture

Telepresence는 크게 local side(daemon)와 cluster side(Traffic Manager, Traffic Agent)로 나뉜다. Traffic Manager는 클러스터 안에서 세션, 라우팅, DNS, agent를 관리한다. intercept할 때는 Traffic Agent가 대상 workload에 붙어 intercept 경로의 data plane을 만든다. 클러스터와 로컬 사이 트래픽은 gRPC 터널로 오간다. ([telepresence.io](https://telepresence.io/docs/reference/cluster-config))

![TP_Architecture-4a754cc82947915d1f44ee582315e885.svg](../images/telepresence/TP_Architecture-4a754cc82947915d1f44ee582315e885.svg)

---

## 4) How to? (macOS 튜토리얼)

### 4.1 Install (client / Traffic Manager)

Telepresence OSS client는 brew formula로 설치한다([telepresence.io](https://telepresence.io/docs/release-notes?utm_source=chatgpt.com)). Traffic Manager는 `telepresence helm install`로 클러스터에 설치하고, Helm value로 cluster-side 설정 일부를 넣을 수 있다([telepresence.io](https://telepresence.io/docs/reference/cluster-config)).

```bash
# (macOS) client install (OSS)
brew install telepresenceio/telepresence/telepresence-oss

telepresence version

```

```bash
# cluster-side install (Traffic Manager)
# (kubeconfig context가 이미 설정되어 있다고 가정)
telepresence helm install

```

설치가 끝나면 `ambassador` namespace에 traffic-manager가 배포되고(기본값 구성에 따라 다를 수 있다), 이후 client는 connect할 때 이 manager로 붙는다.

---

### 4.2 Connect (기본 연결 + 검증)

`telepresence connect --namespace <ns>`로 연결하면 로컬 DNS resolver는 지금 Traffic Manager가 관리하는 namespace 집합을 기준으로 동작한다. ([telepresence.io](https://telepresence.io/docs/reference/dns))

```bash
# ~/.kube/config 기본 context, namespace
telepresence connect

# ~/.kube/config 기본 context와 namespace 지정
telepresence connect --namespace default

```

문서에 나온 예시 출력이다.

```
Connecting to traffic manager...
Connected to context default, namespace default (https://<cluster-public-IP>)

```

연결하고 나면 `curl web-app:80`처럼 클러스터의 workload 이름으로 로컬에서 바로 접근할 수 있다. workload는 deploy, replicaset, daemonset 같은 pod 그룹을 말한다. ([telepresence.io](https://telepresence.io/docs/reference/dns))

```bash
curl web-app:80

```

**Note: Connect 동시접속 가능**

Connect는 kube-apiserver의 port-forward 채널 위에 gRPC 터널을 열어 traffic-manager에 붙는다. kube-apiserver는 원래 개발자 여럿, CI 같은 여러 클라이언트의 연결을 동시에 받는 컴포넌트다. 여러 명이 동시에 `telepresence connect`해도 접속 자체는 된다. traffic-manager가 여러 클라이언트의 세션과 터널을 동시에 들고 있는 것도 문제가 되지 않는다.

---

### 4.3 Intercept (remote pod 트래픽을 로컬로)

Intercept는 클러스터로 들어오는 요청을 로컬 프로세스로 돌리는 기능이다. `--port 8080:80`처럼 local:remote 포트를 매핑하면 클러스터가 원래 보내던 트래픽을 로컬 `:8080`에서 받는다. ([telepresence.io](https://telepresence.io/docs/reference/cluster-config))

```bash
# 1) 로컬에서 서비스 실행 (예: 8080 listen)
python -m http.server 8080

```

```bash
# 2) intercept (예: "web-app" workload를 대상으로)
telepresence intercept web-app --port 8080:80

```

주의할 점이 있다. 그 서비스로 바인딩되는 트래픽 전체가 intercept 대상이라 Ingress로 들어오는 트래픽도 로컬로 올 수 있다. production에서는 막거나 강하게 격리하라고 권장한다. ([telepresence.io](https://telepresence.io/docs/2.19/reference/intercepts/cli?utm_source=chatgpt.com))

**Note: Intercept는 여러 명이 한 대상을 동시에 공유하기 어렵다**

Connect가 터널을 하나 더 여는 정도라면, intercept는 특정 workload의 트래픽 경로(data plane)를 통째로 로컬로 돌린다. 여러 개발자가 같은 대상을 intercept하려면 traffic-agent가 이 트래픽을 개발자마다 복제해 보내야 한다. 그러면 요청과 응답의 주인이 모호해져서 일반적인 proxy나 디버깅 도구에서도 자연스럽지 않다. Telepresence OSS에서는 한 번에 연결 하나(개발자 한 명의 세션)만 활성화되는 것으로 확인된다. 그래서 팀에서는 Connect는 공유해도 되고 Intercept는 선점·경합이 생긴다는 전제로 운영 정책을 잡는 편이 안전하다.

---

## 5) 어떻게 하는지? (Under the hood)

### 5.1 Client daemon: VIF(TUN) 데이터 플레인

Telepresence는 로컬에 `tel0` 같은 virtual network interface를 만들고, 이 인터페이스로 라우팅되는 패킷을 가로채 클러스터로 보낼 연결로 바꾼다. 로컬 프로세스 쪽에서는 ClusterIP, Pod IP로 직접 접근하는 것처럼 보이고, 실제로는 Telepresence 내부 router가 TCP/UDP payload를 꺼내 클러스터로 터널링한다. 공식 문서와 README는 이 트래픽이 Traffic Manager의 encrypted gRPC API로 터널링된다고 설명한다. ([telepresence.io](https://telepresence.io/docs/reference/architecture))

### CIDRs (service/pod subnet)

connect하면서 cluster의 service subnet과 pod subnet을 알아내고 그 대역을 VIF 라우팅 대상으로 잡는다. VPN과 CIDR이 겹치면 deterministic하게 풀어야 하는데, Telepresence는 기본적으로 VNAT 같은 방식으로 충돌을 피하게 설계돼 있다. ([telepresence.io](https://telepresence.io/docs/reference/vpn))

---

### 5.2 Local DNS resolver: OS hook + cluster side lookup

Telepresence는 어떤 이름을 클러스터에서 resolve할지 골라서 그 lookup만 cluster side로 넘긴다. 기본으로 `.cluster.local`과 mapped namespace 관련 suffix가 들어가고, 필요하면 include-suffix나 mappings로 넓힌다. ([telepresence.io](https://telepresence.io/docs/reference/routing))

macOS에서는 `/etc/resolver` 아래에 파일을 만들어 OS DNS 시스템에 hook한다. 파일마다 특정 domain과 Telepresence resolver의 port가 들어 있다. `telepresence.local` 파일은 현재 connect한 namespace로 search path를 잡아서 `service-name` 같은 single-label name도 resolve되게 한다. ([telepresence.io](https://telepresence.io/docs/reference/routing))

cluster side DNS lookup은 connected namespace에 agent가 있으면 agent가, 없으면 traffic-manager가 한다. ([telepresence.io](https://telepresence.io/docs/reference/routing))

---

### 5.3 Cluster side: Traffic Manager / Traffic Agent, 그리고 “gRPC over port-forward”

Telepresence 문서는 클러스터로 들어가고 나오는 모든 트래픽이 Kubernetes port-forward 위에서 gRPC로 터널링된다고 적고 있다. traffic-manager와 traffic-agent 둘 다 gRPC server를 띄우고, client가 여기에 연결한다. ([telepresence.io](https://telepresence.io/docs/reference/cluster-config))

### (중요) Client host → VIF → kubeapi(port-forward) → gRPC API(Traffic Manager) 트래픽 흐름

로컬 프로세스가 ClusterIP나 Pod IP로 TCP/UDP 연결을 시도하면, 목적지가 VIF(tel0) 라우팅 대상이라 패킷이 VIF로 간다. Telepresence router는 이 패킷에서 TCP/UDP payload를 꺼내 Traffic Manager로 보낼 stream으로 바꾼다. 클러스터까지 가는 길은 보통 Kubernetes API의 port-forward 채널이고, 그 위에서 gRPC 터널이 돈다. ([telepresence.io](https://telepresence.io/docs/reference/architecture))

### Traffic Agent의 역할 (intercept 관점)

Traffic Agent는 intercept 대상으로 지정한 workload의 Pod에만 sidecar로 들어간다. 클러스터의 모든 Pod에 깔리지는 않는다. 첫 intercept 때 Telepresence가 workload를 수정해서 그 Pod들에 agent 컨테이너를 넣는다. 그 Pod들은 원래대로 Service의 endpoint로 선택되니, Service로 들어오는 트래픽을 Pod 단에서 받을 수 있다. Intercept가 켜지면 Service로 들어온 트래픽이 닿는 Pod에서 traffic-agent가 그 트래픽을 받아 gRPC stream으로 traffic-manager에 넘기고, traffic-manager가 워크스테이션 쪽으로 proxy한다. 서비스로 바인딩되는 트래픽에는 ingress-controller를 거쳐 들어오는 트래픽도 섞일 수 있어서, production에서는 막거나 격리하는 정책을 두는 편이 안전하다.

---

## 6) 결말: Who and why you should use this

Telepresence는 로컬에서 빠르게 고치면서 원격 클러스터의 DNS, service discovery, 네트워크 정책 아래에서 실제에 가까운 통합 동작을 확인하려는 팀에 맞다. 서비스가 여럿인 환경에서 한 서비스만 로컬로 띄우고 나머지는 클러스터에 둔 채 end-to-end 경로를 유지하려면 VIF 라우팅과 DNS resolution이 특히 편하다. 반대로 intercept는 blast radius가 크다. production에서는 명시적으로 막고, 격리된 dev/stage 환경에서만 허용하는 운영 정책이 필요하다. ([telepresence.io](https://telepresence.io/docs/2.19/reference/intercepts/cli?utm_source=chatgpt.com))