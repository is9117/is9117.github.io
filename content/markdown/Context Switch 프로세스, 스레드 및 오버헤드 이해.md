Title: Context Switch: 프로세스, 스레드 및 오버헤드 이해하기
Date: 2024-11-18 11:33
Modified: 2024-11-19 08:38
Tags: backend, performance, profiling, python
Author: 박이삭
Category: performance
Summary: context switch가 왜 필요하고 CPU와 OS가 상태를 어떻게 저장·복원하는지 짚고, 프로세스·스레드·lightweight thread의 overhead를 비교한 뒤 Python에서 asyncio·multiprocessing으로 이를 줄이는 방법을 정리했다.


## 소개

OS는 context switch 덕분에 여러 애플리케이션을 동시에 돌리는 것처럼 보이게 한다. context switch가 무엇이고 왜 필요한지, CPU와 OS가 이걸 어떻게 처리하는지 정리하고, 프로세스·스레드·lightweight thread의 context switch overhead를 비교해보자.

---

## Context switch란 무엇이며 왜 필요한가?

### Context switch의 정의

context switch는 CPU가 실행 중인 프로세스나 스레드를 멈추고 다른 프로세스나 스레드로 넘어가는 과정이다. 지금 돌던 쪽의 상태(context)를 저장해서 나중에 이어서 실행할 수 있게 하고, 다음에 돌 쪽의 저장된 상태를 불러온다.

![image.png](../images/context_switch/image.png)

### Context switch의 필요성

- **멀티태스킹**: CPU가 여러 작업을 시간을 나눠 처리한다.
- **자원 공유**: 여러 애플리케이션이 CPU를 나눠 쓴다.
- **응답성**: 우선순위가 높은 작업이 CPU 시간을 빨리 받는다.
- **공정성**: 프로세스 하나가 CPU를 독점하지 못한다.

context switch가 없으면 프로세스 하나가 CPU를 다 차지해서 시스템이 응답하지 않을 수 있다.

---

## CPU / OS가 context switch를 관리하는 방법

### CPU / OS 상태의 저장 및 복원

context switch가 일어나면 CPU는 이 순서로 움직인다.

1. **현재 상태 저장**: 레지스터 값, program counter, stack pointer를 PCB(Process Control Block)에 저장한다.
2. **PCB 업데이트**: PCB에는 프로세스를 나중에 재개하는 데 필요한 정보가 다 들어 있다.
    
    ![image.png](../images/context_switch/image%201.png)
    
3. **다음 프로세스나 스레드 선택**: scheduler가 scheduling 알고리즘에 따라 다음에 돌릴 프로세스나 스레드를 고른다.
4. **새 상태 로드**: 고른 프로세스나 스레드의 상태를 PCB에서 복원한다.

### Context switch에 관련된 구성 요소

- **Register**: CPU 안의 작은 저장 공간으로, 데이터와 명령어를 담는다.
    
    ![x86 registers](../images/context_switch/image%202.png)
    
    x86 registers
    
- **Program counter(PC)**: 다음에 실행할 명령어의 주소를 가리킨다.
- **Stack pointer(SP)**: 현재 stack의 꼭대기를 가리킨다.
- **MMU(Memory Management Unit)**: 가상 메모리와 주소 변환을 맡는다.
    
    ![image.png](../images/context_switch/image%203.png)
    
- **TLB(Translation Lookaside Buffer)**: MMU가 주소 변환을 빠르게 하려고 쓰는 캐시다.
    
    ![image.png](../images/context_switch/image%204.png)
    

### Context switch 시 메모리 관리

- **Stack**: 프로세스나 스레드마다 함수 호출과 지역 변수를 담는 자기 stack이 있다. context switch 때 stack pointer를 저장하고 복원한다.
- **Heap**: 동적 할당에 쓰는 메모리다. 보통 context switch 동안 바뀌지 않는다.
- **Segmentation, paging**: MMU가 메모리 매핑을 지금 실행할 프로세스의 주소 공간에 맞게 바꾼다.
    
    ![image.png](../images/context_switch/image%205.png)
    

![image.png](../images/context_switch/image%206.png)

### Interrupt와 trap

context switch는 주로 이런 interrupt로 시작된다.

- **Hardware interrupt**: I/O 완료 같은 이벤트를 하드웨어 장치가 알린다.
    
    ![x86 Interrupt Descriptor Table(IDT)](../images/context_switch/image%207.png)
    
    x86 Interrupt Descriptor Table(IDT)
    
- **Software interrupt(trap)**: 프로그램이 시스템 서비스를 요청하거나 오류를 감지하면 생긴다.
- **Timer interrupt**: scheduler가 프로세스에 CPU time slice를 나눠 줄 때 쓴다.

interrupt가 들어오면 CPU는 이렇게 한다.

1. 현재 context를 저장한다.
2. interrupt handler를 실행한다.
3. scheduling 정책에 따라 context switch를 할지 정한다.

---

## 프로세스, 스레드, lightweight thread

### 프로세스

프로세스는 실행 중인 독립 프로그램이고, 프로세스마다 코드·데이터·heap·stack segment로 된 메모리 공간이 따로 있다. 프로세스끼리는 격리돼 있어서 보안과 안정성이 좋다. 대신 서로 통신하려면 IPC가 필요하고, 이게 복잡할 수 있다. context switch 때는 MMU를 업데이트하고 메모리 공간을 바꿔야 해서 overhead가 크다.

![image.png](../images/context_switch/image%208.png)

### 스레드

스레드는 scheduler가 독립적으로 관리할 수 있는 가장 작은 명령어 흐름이다. 같은 프로세스 안의 스레드는 코드·데이터·heap segment를 공유하고 stack만 따로 가진다. 그래서 프로세스보다 context switch overhead가 작고, 주소 공간이 같으니 스레드끼리 통신하기도 쉽다. 대신 data race와 데이터 불일치를 막으려면 동기화를 신경 써야 한다.

### Lightweight thread

lightweight thread는 커널 개입 없이 사용자 공간에서 관리하는 사용자 수준 스레드다. Java Virtual Thread, Erlang lightweight process, Go goroutine이 그 예다.

![image.png](../images/context_switch/image%209.png)

커널 모드로 넘어가지 않으니 context switch가 빠르고, 자원을 적게 써서 커널 스레드보다 더 많이 만들 수 있다. 제약도 있다. 커널이 사용자 수준 스레드를 모르기 때문에 blocking system call 하나가 프로세스 전체를 막을 수 있다. 커널 수준 scheduling이 없어서 멀티코어를 다 쓰지 못할 수도 있다.

---

## Context switch overhead 비교

### 프로세스

프로세스를 바꿀 때는 메모리 주소 공간을 전환하고, TLB를 flush했다가 다시 채우고, page table과 MMU를 업데이트한다. 저장하고 복원할 상태도 많다. 그래서 context switch가 비교적 느리다.

### 스레드

스레드끼리는 CPU 레지스터와 stack pointer만 저장하고 복원하면 된다. 메모리 주소 공간을 바꿀 필요가 없어서 프로세스보다 빠르다.

### Lightweight thread

사용자 공간에서 포인터와 레지스터만 바꾸면 되고, 커널이 끼지 않는다. overhead가 가장 작고 context switch도 가장 빠르다. 다만 커널 수준 scheduling이 없어서 멀티코어의 이점을 다 누리지 못할 수 있다.

### 비교 표

| 항목 | 프로세스 | 스레드 | lightweight thread |
| --- | --- | --- | --- |
| 메모리 공간 전환 | 예 | 아니오 | 아니오 |
| 커널 개입 | 예 | 예 | 아니오 |
| context switch overhead | 높음 | 중간 | 낮음 |
| scheduling | 커널 수준 | 커널 수준 | 사용자 수준 |
| 동기화 | 복잡한 IPC | 동기화 프리미티브 | 사용자 수준 동기화 |

---

## 애플리케이션 설계에서 고르는 기준

overhead 차이를 놓고 보면 어떤 걸 쓸지는 이렇게 고른다.

- **프로세스**: 격리와 보안이 가장 중요하고 context switch overhead가 크게 문제되지 않으면 프로세스를 쓴다.
- **스레드**: 공유 메모리와 빠른 통신이 필요하고, context switch overhead가 작아야 하고, 동기화 문제를 감당할 수 있으면 스레드를 쓴다.
- **Lightweight thread**: 동시 작업이 아주 많고, 커널 scheduling 없이 사용자 공간에서 작업을 관리할 수 있고, blocking system call을 줄이거나 non-blocking 대안을 쓸 수 있으면 lightweight thread를 쓴다.

---

## Python에서 context switch 최소화 방법

Python에서 context switch를 줄이는 방법은 이렇다.

### 1. 비동기 프로그래밍 활용

Python은 GIL(Global Interpreter Lock) 때문에 한 번에 스레드 하나만 실행한다. `asyncio`는 비동기 I/O를 위한 라이브러리로, coroutine과 event loop로 context switch overhead를 줄인다. `async`와 `await`로 coroutine을 정의하고 실행한다.

```python
import asyncio

async def fetch_data():
    # 비동기 I/O 작업 수행
    pass

async def main():
    tasks = [fetch_data() for _ in range(10)]
    await asyncio.gather(*tasks)

asyncio.run(main())

```


### 2. Multithreading 대신 multiprocessing 사용

`multiprocessing` 모듈로 프로세스를 만들면 GIL 제한을 우회할 수 있다. CPU bound 작업이라면 multiprocessing이 더 빠르다. process pool을 쓰면 프로세스 생성을 관리하면서 context switch overhead도 줄인다.

```python
from multiprocessing import Pool

def compute():
    # CPU 집약적인 작업 수행
    pass

if __name__ == '__main__':
    with Pool(4) as p:
        p.map(compute, range(10))

```


### 3. 스레드 수 최소화 및 재사용

`concurrent.futures.ThreadPoolExecutor`로 스레드를 재사용하면 스레드 생성 overhead가 준다. 스레드를 꼭 필요한 만큼만 만들면 context switch 빈도도 낮아진다.

```python
from concurrent.futures import ThreadPoolExecutor

def task():
    # I/O 바운드 작업 수행
    pass

with ThreadPoolExecutor(max_workers=5) as executor:
    for _ in range(10):
        executor.submit(task)

```


### 4. 작업 병합 및 일괄 처리

작은 작업 여러 개를 하나로 합치면 context switch 횟수가 준다. 데이터를 batch로 묶어서 처리해도 overhead가 줄어든다.

### 5. 적절한 동시성 모델 선택

I/O bound 작업에는 `asyncio`나 multithreading을 써서 context switch overhead를 줄인다. CPU bound 작업에는 multiprocessing으로 여러 CPU 코어를 쓰고 GIL의 영향을 줄인다.

### 6. C 확장 모듈 사용 고려

성능이 중요한 부분을 C나 Cython으로 작성하면 GIL의 영향을 받지 않으면서 context switch overhead도 줄일 수 있다.

```python
# cython: language_level=3
def compute():
    cdef int i
    for i in range(1000000):
        pass

```


### 7. CPU affinity를 활용한 context switch 최소화

![image.png](../images/context_switch/image%2010.png)

프로세스를 특정 CPU 코어에 묶으면 context switch overhead를 줄일 수 있다. 같은 코어에서 계속 돌면 cache locality가 좋아져서 cache miss가 줄고, 코어 사이를 옮겨 다니지 않으니 overhead도 준다. Python에서는 `os.sched_setaffinity`로 프로세스의 CPU affinity를 정한다.

```python
import os

def compute():
    # CPU 집약적인 작업 수행
    pass

if __name__ == '__main__':
    cpu_id = 0  # 바인딩할 CPU 코어 ID
    pid = os.getpid()
    os.sched_setaffinity(pid, {cpu_id})
    compute()

```

주의할 점도 있다.

- multiprocessing과 같이 쓸 때는 프로세스마다 다른 코어를 할당해야 병렬 처리가 제대로 된다.
- 코어 수보다 프로세스를 많이 만들면 오히려 느려질 수 있다.
- CPU affinity 설정은 Linux 같은 일부 OS에서만 지원될 수 있다.

---

## 결론

context switch는 OS가 멀티태스킹을 하는 기본 메커니즘이다.

- 프로세스는 격리돼 있지만 context switch overhead가 크다.
- 스레드는 메모리 공간을 공유하고, 성능과 복잡성 사이 중간쯤에 있다.
- lightweight thread는 context switch가 가장 빠르지만 제약을 감수해야 한다.
- Python에서는 비동기 프로그래밍, multiprocessing, CPU affinity 등으로 context switch overhead를 줄일 수 있다.

어떤 동시성 모델을 고를지는 애플리케이션의 성능 요구, 자원 제약, 감당할 수 있는 복잡도에 달렸다.
