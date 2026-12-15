Title: Cache prefetching과 sequential processing의 장점
Date: 2024-10-07 14:56
Modified: 2024-10-11 10:45
Tags: backend, data structure, profiling, python
Author: 박이삭
Category: 기술스택
Summary: CPU 캐시가 동작하는 방식과 hardware·software prefetching 기법을 정리하고 순차 처리가 왜 유리한지 짚는다. numpy로 순차 접근과 랜덤 접근의 속도 차이를, C로 순차 검색이 이진 검색보다 빠른 경우를 재봤다.


---

## I. 서론

CPU와 메모리 사이에는 속도 차이가 있고, 이 차이가 성능 병목이 된다. 이 격차를 줄이려고 CPU 캐시를 둔다.

cache prefetching은 앞으로 필요할 데이터를 미리 캐시에 올려 두는 기법이다.

![image.png](../images/cache_prefeching/image.png)

순차 처리는 데이터 접근 패턴을 메모리 순서에 맞춰서 캐시 효율을 높이는 방법이다.

![image.png](../images/cache_prefeching/image%201.png)

---

## II. 캐시 메모리의 기초

메모리 계층은 이렇게 나뉜다.

![image.png](../images/cache_prefeching/image%202.png)

- **Register**: CPU 안에 있고 가장 빠르다.
- **Cache**: L1, L2, L3로 나뉘고 CPU와 RAM 사이의 속도 차이를 메운다.
- **RAM**: 용량은 크지만 상대적으로 느리다.
- **SSD, HDD**: 데이터를 영구 저장하고 가장 느리다.

캐시는 자주 쓰는 데이터를 CPU 가까이 두어서 접근을 빠르게 한다. 이때 spatial locality와 temporal locality를 이용한다.

![image.png](../images/cache_prefeching/image%203.png)

필요한 데이터가 캐시에 있으면 cache hit이고 바로 읽는다. 없으면 cache miss이고 RAM에서 가져와야 한다. 이때 생기는 지연이 miss penalty다. miss가 잦으면 그만큼 성능이 떨어진다.

---

## III. Cache prefetching 기술

![image.png](../images/cache_prefeching/image%204.png)

cache prefetching은 프로그램이 앞으로 쓸 데이터를 예측해서 미리 캐시에 올려 두는 기법이다. cache miss가 줄고 데이터를 기다리는 시간도 준다.

prefetching은 누가 하느냐에 따라 둘로 나뉜다. hardware prefetching은 CPU가 스스로 한다. 접근 패턴을 보고 다음에 필요한 데이터를 미리 가져오고, 프로그래머가 할 일은 없다. software prefetching은 프로그래머나 컴파일러가 명시적으로 넣는다. C라면 `__builtin_prefetch()`를 쓴다. 손이 가는 대신 애플리케이션 특성에 맞출 수 있다.

예측 알고리즘은 세 가지가 있다.

- **Sequential prefetching**: 연속된 주소에 접근할 것이라고 예측한다. 배열이나 리스트를 순서대로 읽을 때 잘 맞는다.
- **Stride prefetching**: 일정한 간격으로 접근하는 패턴을 예측한다. 2차원 배열을 열 방향으로 돌 때가 그렇다.

    ![image.png](../images/cache_prefeching/image%205.png)

- **Adaptive prefetching**: 프로그램의 실행 패턴을 분석해서 prefetching 전략을 동적으로 바꾼다. 접근 패턴이 복잡해도 효과를 낸다.

![image.png](../images/cache_prefeching/image%206.png)

prefetching이 맞으면 cache miss가 줄고, CPU가 데이터를 기다리며 노는 시간도 준다. 틀리면 메모리 대역폭을 쓸데없이 쓰고, 필요한 데이터를 캐시에서 밀어낸다. 이걸 cache pollution이라고 한다. 예측하기 어려운 복잡한 접근 패턴에서는 효과가 크지 않다.

---

## IV. 순차 처리와 그 이점

순차 처리는 데이터나 명령어를 메모리에 저장된 순서대로 처리하는 방법이다. spatial locality를 최대한 살려서 캐시 효율을 높인다. 데이터의 지속성이 있고 L1, L2 cache가 충분하다면 huge page를 써서 spatial locality를 살릴 수도 있다.

![image.png](../images/cache_prefeching/image%207.png)

연속된 메모리에 접근하면 cache hit 비율이 올라간다. cache line 하나를 가져오면 그 안의 데이터를 다 쓰니 메모리 접근 횟수가 준다.

Python에서는 이렇게 적용한다.

- **리스트와 배열의 순차 접근**: Python 리스트나 `numpy` 배열을 인덱스로 순서대로 읽는다.
    <pre><code class="python">
    for i in range(len(data)):
        process(data[i])
    </code></pre>
    메모리에서 연속된 데이터에 접근하므로 캐시 효율이 높다.
- **자료구조 선택**: 연속된 메모리 공간을 쓰는 자료구조를 고른다. `numpy` 배열은 C 배열처럼 메모리에 연속으로 저장된다.
- **메모리 배치**: 데이터를 메모리에 어떻게 놓을지 설계해서 cache miss를 줄인다. AoS(Array of Structures)보다 SoA(Structure of Arrays)가 메모리 접근에 유리하다.

순차적이지 않은 접근은 이런 경우에 생긴다.

- **Linked list**: 노드가 메모리 여기저기 흩어져 있어서 cache miss가 는다.
    <pre><code class="python">
    while node is not None:
        process(node.data)
        node = node.next
    </code></pre>
    노드를 동적으로 할당하니 순차 접근의 이점을 얻기 어렵다.
- **dict와 set**: 내부가 hash table이라 메모리 접근이 비순차적이다. 데이터가 크면 캐시 효율이 크게 떨어질 수 있다.
- **랜덤 인덱스 접근**: 리스트나 배열을 무작위 인덱스로 읽는 경우다.
    <pre><code class="python">
    for i in random_indices:
        process(data[i])
    </code></pre>
    데이터가 메모리에 연속해 있어도 접근 순서가 불규칙하면 캐시 효율이 낮다.

실제 프로그램에서는 이런 곳에서 차이가 난다.

- **행렬 연산**

    ![image.png](../images/cache_prefeching/image%208.png)

    행 우선 순회와 열 우선 순회는 성능이 다르다. `numpy`는 기본이 행 우선(C-order)이니 그 순서로 접근한다.
        <pre><code class="python">
        # 열 우선 접근 (캐시 효율 낮음)
        for j in range(cols):
            for i in range(rows):
                process(matrix[i][j])
        </code></pre>

    행 우선으로 접근해야 cache hit 비율이 높아서 빠르다.
- **이미지 처리**

    ![image.png](../images/cache_prefeching/image%209.png)

    픽셀 데이터를 순서대로 처리하면 cache miss가 줄어서 필터링이나 변환이 빨라진다.
- **파일 읽기**: 큰 파일은 버퍼를 두고 블록 단위로 순서대로 읽는다.
        <pre><code class="python">
        with open('large_file', 'rb') as f:
            while chunk := f.read(1024 * 1024):
                process(chunk)
        </code></pre>
    디스크 I/O와 캐시 효율이 같이 좋아진다.

---

## V. Cache prefetching과 순차 처리의 결합

순차로 접근하면 prefetcher가 예측을 더 잘 맞히고, prefetching은 순차 처리에서도 생기는 cache miss를 더 줄인다. 둘을 같이 써야 캐시를 제대로 쓴다.

쓰이는 곳은 이렇다.

- **바이너리 버퍼 연산**: 큰 바이너리 데이터를 순서대로 접근해서 버퍼 연산을 빠르게 한다. 파일 I/O, 네트워크 패킷 처리, 이미지·비디오 실시간 스트리밍의 버퍼링이 여기에 해당한다.
- **HPC**: 큰 데이터셋을 다루는 과학 계산에서 순차 처리와 prefetching으로 메모리 병목을 줄인다.
- **데이터 집약적 애플리케이션**: 머신러닝 학습·추론의 데이터 로딩, 빅데이터 분석의 대용량 처리를 빠르게 한다.
- **게임 개발**: 실시간 렌더링과 물리 엔진의 메모리 접근 패턴을 맞춰서 프레임 레이트를 올리고 렉을 줄인다.

---

## VI. 테스트

### numpy로 cache prefetching 효과를 보여주는 예제

Python 인터프리터 overhead 때문에 순수 Python으로는 cache prefetching 효과를 뚜렷하게 보여주기 어렵다. 여기서는 상대적인 성능 차이만 본다.

```python
import time
import random
import numpy as np

# 데이터 크기 설정
data_size = 10_000_000

# NumPy 배열 생성
data_array = np.arange(data_size, dtype=np.int32)

# 순차 접근 함수
def sequential_access(data):
    total = 0
    for value in data:
        total += value
    return total

# 랜덤 인덱스 생성
random_indices = np.arange(data_size)
np.random.shuffle(random_indices)

# 랜덤 접근 함수
def random_access(data, indices):
    total = 0
    for idx in indices:
        total += data[idx]
    return total

# 순차 접근 시간 측정
start_time = time.time()
sequential_access(data_array)
seq_time = time.time() - start_time
print(f"순차 접근 시간: {seq_time:.6f}초")

# 순차 접근(per element) 시간 측정
per_element_time = seq_time / data_size
print(f"순차 접근(per element) 시간: {per_element_time*1_000_000_000:.6f}ns")

# 랜덤 접근 시간 측정
start_time = time.time()
random_access(data_array, random_indices)
rand_time = time.time() - start_time
print(f"랜덤 접근 시간: {rand_time:.6f}초")

# 랜덤 접근(per element) 시간 측정
per_element_time = rand_time / data_size
print(f"랜덤 접근(per element) 시간: {per_element_time*1_000_000_000:.6f}ns")

# 성능 비교
print(f"\n랜덤 접근은 순차 접근보다 {rand_time / seq_time:.2f}배 느립니다.")

```

![image.png](../images/cache_prefeching/image%2010.png)

### 순차 검색이 정렬 및 이진 검색보다 빠른 경우를 보여주는 코드 예제

정렬된 데이터라면 보통 이진 검색이 빠르다. 그런데 데이터가 정렬돼 있지 않으면 정렬 비용이 붙는다. 데이터가 작거나 상황에 따라서는 순차 검색이 전체적으로 더 빠를 수 있다.

순차 검색은 메모리를 연속으로 읽으니 cache prefetching의 이점도 받는다. 이진 검색은 접근 패턴이 불규칙해서 cache miss가 늘 수 있다.

Python으로는 cache prefetching을 정확히 재기 어려워서 C로 했다.

```c
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

// 순차 검색 함수
int sequential_search(int *data, int size, int target) {
    for (int idx = 0; idx < size; idx++) {
        if (data[idx] == target) {
            return idx;
        }
    }
    return -1;
}

// 이진 검색 함수
int binary_search(int *data, int size, int target) {
    int left = 0;
    int right = size - 1;
    while (left <= right) {
        int mid = left + (right - left) / 2;
        if (data[mid] == target) {
            return mid;
        } else if (data[mid] < target) {
            left = mid + 1;
        } else {
            right = mid - 1;
        }
    }
    return -1;
}

// 비교 함수 (qsort에 사용)
int compare_ints(const void *a, const void *b) {
    int arg1 = *(const int *)a;
    int arg2 = *(const int *)b;

    if (arg1 < arg2) return -1;
    if (arg1 > arg2) return 1;
    return 0;
}

int main() {
    int data_size = 1000000; // 백만 개의 요소
    int num_trials = 100;     // 반복 횟수 설정

    double total_seq_time = 0.0;
    double total_sort_time = 0.0;
    double total_bin_time = 0.0;

    // 난수 시드 설정
    srand((unsigned int)time(NULL));

    for (int trial = 0; trial < num_trials; trial++) {
        int *data = (int *)malloc(data_size * sizeof(int));
        if (data == NULL) {
            fprintf(stderr, "메모리 할당 실패\n");
            return 1;
        }

        // 데이터셋 생성 (랜덤 정수)
        for (int i = 0; i < data_size; i++) {
            data[i] = rand() % (data_size * 10);
        }

        // 검색할 값 설정 (데이터셋에 존재하는 값)
        int target_index = rand() % data_size;
        int target = data[target_index];

        // 순차 검색 시간 측정
        clock_t start_seq = clock();
        int index_seq = sequential_search(data, data_size, target);
        clock_t end_seq = clock();
        double time_seq = (double)(end_seq - start_seq) / CLOCKS_PER_SEC * 1000.0; // 밀리초 단위

        // 데이터 정렬 시간 측정
        clock_t start_sort = clock();
        qsort(data, data_size, sizeof(int), compare_ints);
        clock_t end_sort = clock();
        double time_sort = (double)(end_sort - start_sort) / CLOCKS_PER_SEC * 1000.0; // 밀리초 단위

        // 이진 검색 시간 측정
        clock_t start_bin = clock();
        int index_bin = binary_search(data, data_size, target);
        clock_t end_bin = clock();
        double time_bin = (double)(end_bin - start_bin) / CLOCKS_PER_SEC * 1000.0; // 밀리초 단위

        // 총 시간 누적
        total_seq_time += time_seq;
        total_sort_time += time_sort;
        total_bin_time += time_bin;

        // 메모리 해제
        free(data);
    }

    // 평균 시간 계산
    double avg_seq_time = total_seq_time / num_trials;
    double avg_sort_time = total_sort_time / num_trials;
    double avg_bin_time = total_bin_time / num_trials;
    double avg_total_bin_time = avg_sort_time + avg_bin_time;

    // 결과 출력
    printf("실행 횟수: %d회\n", num_trials);
    printf("순차 검색 평균 시간: %.6fms\n", avg_seq_time);
    printf("데이터 정렬 평균 시간: %.6fms\n", avg_sort_time);
    printf("이진 검색 평균 시간: %.6fms\n", avg_bin_time);
    printf("\n순차 검색 평균 총 시간: %.6fms\n", avg_seq_time);
    printf("정렬 + 이진 검색 평균 총 시간: %.6fms\n", avg_total_bin_time);

    if (avg_seq_time < avg_total_bin_time) {
        printf("\n순차 검색이 전체적으로 더 빠릅니다.\n");
    } else {
        printf("\n정렬 후 이진 검색이 전체적으로 더 빠릅니다.\n");
    }

    return 0;
}
```

```makefile
CC = gcc
CFLAGS = -O2 -Wall
TARGET = test

all: $(TARGET)

$(TARGET): test.c
	$(CC) $(CFLAGS) -o $(TARGET) test.c

clean:
	rm -f $(TARGET)

```

![image.png](../images/cache_prefeching/image%2011.png)