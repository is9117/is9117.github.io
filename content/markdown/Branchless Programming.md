Title: Branchless Programming
Date: 2024-10-21 14:19
Modified: 2024-10-21 15:44
Tags: algorithm, backend, performance
Author: 박이삭
Category: performance
Summary: CPU pipeline과 branch prediction이 틀렸을 때 드는 penalty를 짚고, branch를 없애는 기법과 SIMD와의 관계, 예제와 측정 도구, branchless 코드가 오히려 불리한 경우까지 정리했다.


### 1. CPU pipeline

![image.png](../images/Branchless_Programming/image.png)

CPU는 명령어 하나를 여러 단계로 나눠 처리한다. 앞 명령어가 다음 단계로 넘어가면 빈자리에 다음 명령어를 바로 밀어 넣는다. 명령어 하나가 끝나는 데 걸리는 시간은 같아도, 단위 시간에 끝나는 명령어 수가 늘어난다. 이게 pipelining이다.

![image.png](../images/Branchless_Programming/image%201.png)

![image.png](../images/Branchless_Programming/image%202.png)

단계는 Fetch, Decode, Execute, Memory Access, Write Back 다섯 개다.

pipeline이 늘 꽉 찬 채로 돌지는 않는다. pipeline을 멈춰 세우는 상황을 hazard라고 하고, 세 가지가 있다.

- **Structural hazard**: 두 명령어가 같은 자원을 동시에 쓰려고 부딪힌다.

    ![image.png](../images/Branchless_Programming/image%203.png)

- **Data hazard**: 뒤 명령어가 앞 명령어의 결과에 의존한다.

    ![image.png](../images/Branchless_Programming/image%204.png)

- **Control hazard**: branch 명령어 때문에 이미 가져온 명령어를 flush해야 한다.

    ![image.png](../images/Branchless_Programming/image%205.png)

### 2. Branch prediction

Control hazard를 피하려고 CPU는 조건 branch의 결과를 미리 추측하고 그쪽 명령어를 먼저 실행한다. 이걸 branch prediction이라고 한다.

예측 방식은 크게 둘이다. static prediction은 "항상 taken" 같은 고정 규칙을 쓰고, dynamic prediction은 실행 중에 쌓인 기록을 보고 예측을 고친다. dynamic 쪽 알고리즘으로는 1-bit, 2-bit predictor가 있고,

![2-bit saturating counter](../images/Branchless_Programming/image%206.png)

2-bit saturating counter

global history, local history를 보는 predictor도 있다.

예측이 맞으면 pipeline은 멈추지 않는다. 틀리면 그만큼 성능을 잃는다.

### 3. Branch misprediction penalty

예측이 틀리면 CPU는 예측을 믿고 미리 실행해 둔 명령어를 전부 버린다. 이게 pipeline flush다. 버린 만큼 사이클이 날아가는데, 현대 CPU는 misprediction 한 번에 15~20 사이클을 잃기도 한다. misprediction이 잦은 코드라면 이 손실이 애플리케이션 전체 성능에 그대로 쌓인다.

### 4. Branchless programming

Branchless programming은 조건 branch를 줄이거나 아예 없애는 쪽으로 코드를 짜는 방식이다. branch가 없으면 misprediction도 없다. 명령어 수준 병렬성(instruction-level parallelism)이 좋아지고 pipeline도 덜 멈춘다.

![image.png](../images/Branchless_Programming/image%207.png)

성능이 중요한 구간이나 제어 흐름이 예측 가능한 알고리즘에 쓴다.

### 5. Branchless programming 기법

- **산술·논리 연산**: 조건 로직을 수식으로 바꾼다. 비트 연산으로 조건을 검사하는 식이다.
- **Conditional move**: `CMOV`처럼 조건 플래그에 따라 값을 옮기는 명령어를 쓴다.
- **Lookup table**: 조건 로직 대신 미리 계산해 둔 값을 배열에서 꺼낸다.
- **Predication, select 명령어**: predicate에 따라 연산을 실행하는 명령어다. 일부 CPU 아키텍처의 3항 연산자가 여기에 해당한다.

### 6. SIMD와 branchless programming

![image.png](../images/Branchless_Programming/image%208.png)

SIMD(Single Instruction, Multiple Data)는 명령어 하나로 데이터 여러 개를 한 번에 처리한다. scalar 연산을 이런 vector 연산으로 바꾸는 걸 vectorization이라고 한다.

SIMD에서는 mask와 blend 명령어로 branch 없이 조건 로직을 처리한다. 큰 데이터셋에 같은 연산을 병렬로 적용할 때 쓰고, C/C++에서는 `_mm_blendv_ps` 같은 intrinsic을 쓴다.

### 7. 실용적인 예제

- **예제 1: 절대값 함수**
    - **branch 버전 (C++):**
        
        <pre><code class="cpp">
        int abs(int x) {
            if (x < 0)
                return -x;
            else
                return x;
        }
        </code></pre>

    - **비트 연산으로 만든 branchless 버전:**
        
        <pre><code class="cpp">
        int abs(int x) {
            int mask = x >> (sizeof(int) * 8 - 1);
            return (x + mask) ^ mask;
        }
        </code></pre>
        
    - **설명:**
        - `x >> 31`은 음수이면 `1`(비트가 모두 1), 양수이면 `0`이다.
        - 이 mask로 `x`를 보정해서 branch 없이 절대값을 구한다.
- **예제 2: 값 clamping**
    - **branch 버전 (Python):**

        <pre><code class="python">
        def clamp(value, min_val, max_val):
            if value < min_val:
                return min_val
            elif value > max_val:
                return max_val
            else:
                return value
        </code></pre>
        
    - **branchless 버전:**

        <pre><code class="python">
        def clamp(value, min_val, max_val):
            return max(min_val, min(value, max_val))
        </code></pre>
        
    - **설명:**
        - `min`과 `max`로 조건 branch 없이 값을 범위 안에 묶는다.
- **예제 3: 루프 최적화**
    - **branch가 있는 루프 (C++):**
        
        <pre><code class="cpp">
        for (int i = 0; i < n; ++i) {
            if (array[i] != 0) {
                sum += array[i];
            }
        }
        </code></pre>
        
    - **branchless 루프:**
        
        <pre><code class="cpp">
        for (int i = 0; i < n; ++i) {
            sum += array[i] * (array[i] != 0);
        }
        </code></pre>
        
        
    - **SIMD로 병렬화하는 방법도 있다:**
        
        <pre><code class="cpp">
        // SIMD 인트린직을 사용한 예제 (고급 내용)
        // vectorization 기술 + mask 사용
        </code></pre>
        
    - **설명:**
        - 조건 branch 대신 곱셈으로 더할지 말지를 정한다.
        - `array[i] != 0`은 `true`면 `1`, `false`면 `0`이다.
- **예제 4: 최대값 계산**
    - **branch 버전:**
        
        <pre><code class="cpp">
        int max(int a, int b) {
            if (a > b)
                return a;
            else
                return b;
        }
        </code></pre>
        
        `if`로 두 값 중 큰 값을 고른다.
        
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int max(int a, int b) {
            int diff = a - b;
            int k = (diff >> 31) & 0x1;
            return a - k * diff;
        }
        </code></pre>
        
    - **설명:**
        - `diff >> 31`로 `a - b`의 부호 비트를 꺼낸다.
        - `k`는 `a`가 `b`보다 크면 `0`, 작으면 `1`이다.
        - `a - k * diff`가 큰 값이 된다.
- **예제 5: 최소값 계산**
    - **branch 버전:**
        
        <pre><code class="cpp">
        int min(int a, int b) {
            if (a < b)
                return a;
            else
                return b;
        }
        </code></pre>
        
        `if`로 두 값 중 작은 값을 고른다.
        
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int min(int a, int b) {
            int diff = a - b;
            int k = (diff >> 31) & 0x1;
            return b + k * diff;
        }
        </code></pre>
        
    - **설명:**
        - `diff >> 31`로 `a - b`의 부호 비트를 꺼낸다.
        - `k`는 `a`가 `b`보다 작으면 `1`, 크면 `0`이다.
        - `b + k * diff`가 작은 값이 된다.
- **예제 6: 부호 함수 구현**
    - **branch 버전:**
        
        <pre><code class="cpp">
        int sign(int x) {
            if (x > 0)
                return 1;
            else if (x < 0)
                return -1;
            else
                return 0;
        }
        </code></pre>
        
        `if`로 부호를 판단한다.
        
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int sign(int x) {
            return (x > 0) - (x < 0);
        }
        </code></pre>
        
    - **설명:**
        - `(x > 0)`과 `(x < 0)`은 각각 `true`면 `1`, `false`면 `0`이다.
        - 둘을 빼면 `1`, `0`, `1` 중 하나가 나온다.
- **예제 7: 조건부 값 선택**
    - **branch 버전:**
        
        <pre><code class="cpp">
        int select(bool condition, int true_val, int false_val) {
            if (condition)
                return true_val;
            else
                return false_val;
        }
        </code></pre>
        
        `if`로 조건에 맞는 값을 고른다.
        
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int select(bool condition, int true_val, int false_val) {
            return false_val ^ ((true_val ^ false_val) & -int(condition));
        }
        </code></pre>
        
    - **설명:**
        - `int(condition)`은 `condition`이 `true`면 `1`, `false`면 `0`이다.
        - `-int(condition)`이 모든 비트가 1인 mask나 0이 되고, 이 mask로 두 값 중 하나를 고른다.
- **예제 8: 값의 범위 wrapping**
    - **branch 버전:**
        
        <pre><code class="cpp">
        int wrap(int value, int lower, int upper) {
            int range = upper - lower + 1;
            if (value < lower)
                return upper - ((lower - value - 1) % range);
            else if (value > upper)
                return lower + ((value - upper - 1) % range);
            else
                return value;
        }
        </code></pre>
        
        조건문으로 값을 범위 안으로 wrapping한다.
        
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int wrap(int value, int lower, int upper) {
            int range = upper - lower + 1;
            return lower + ((value - lower) % range + range) % range;
        }
        </code></pre>
        
    - **설명:**
        - 나머지 연산만으로 branch 없이 wrapping한다.
        - 나머지 연산을 두 번 해서 음수도 처리한다.
- **예제 9: 조건부 합산**
    - **branch 버전:**
        
        <pre><code class="cpp">
        int conditional_add(int sum, int value, bool condition) {
            if (condition)
                return sum + value;
            else
                return sum;
        }
        </code></pre>
        
        조건이 참일 때만 값을 더한다.
        
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int conditional_add(int sum, int value, bool condition) {
            return sum + (value * condition);
        }
        </code></pre>
        
    - **설명:**
        - `condition`이 `true`면 `1`, `false`면 `0`이라 곱셈으로 더할지 말지가 정해진다.
- **예제 10: 비트 반전 없이 음수 만들기**
    - **branchless 버전:**
        
        <pre><code class="cpp">
        int negate(int x) {
            return ~x + 1;
        }
        </code></pre>
        
    - **설명:**
        - 2의 보수로 branch 없이 부호를 뒤집는다.
- **예제 11: 배열 요소 임계값 처리**
    - **branch 버전:**
        
        <pre><code class="cpp">
        void threshold(int* data, size_t size, int threshold) {
            for (size_t i = 0; i < size; ++i) {
                if (data[i] > threshold) {
                    data[i] = threshold;
                }
            }
        }
        </code></pre>
        
        배열 요소가 임계값을 넘으면 임계값으로 바꾼다.
        
    - **branchless SIMD 버전:**
        
        <pre><code class="cpp">
        \#include <immintrin.h>
        
        void threshold_simd(int* data, size_t size, int threshold) {
            size_t i = 0;
            __m256i v_threshold = _mm256_set1_epi32(threshold); // 임계값을 모든 요소에 복사
        
            // 8개의 정수를 한 번에 처리
            for (; i + 7 < size; i += 8) {
                // 데이터 로드
                __m256i v_data = _mm256_loadu_si256((__m256i*)&data[i]);
        
                // 데이터와 임계값의 최소값 계산
                __m256i v_result = _mm256_min_epi32(v_data, v_threshold);
        
                // 결과 저장
                _mm256_storeu_si256((__m256i*)&data[i], v_result);
            }
        
            // 남은 요소 처리
            for (; i < size; ++i) {
                if (data[i] > threshold) {
                    data[i] = threshold;
                }
            }
        }
        </code></pre>
        
    - **설명:**
        - `_mm256_min_epi32`가 요소마다 임계값과 비교해서 작은 값을 고른다. branch가 없다.
        - 한 번에 8개씩 처리한다.
        - branch가 없으니 misprediction 비용도 없다.
- **예제 12: 음수 값을 0으로 설정**
    - **branch 버전:**
        
        <pre><code class="cpp">
        void zero_negative(int* data, size_t size) {
            for (size_t i = 0; i < size; ++i) {
                if (data[i] < 0) {
                    data[i] = 0;
                }
            }
        }
        </code></pre>
        
        배열에서 음수를 찾아 0으로 바꾼다.
        
    - **branchless SIMD 버전:**
        
        <pre><code class="cpp">
        \#include <immintrin.h>
        
        void zero_negative_simd(int* data, size_t size) {
            size_t i = 0;
            __m256i zero = _mm256_setzero_si256(); // 모든 요소가 0인 벡터
        
            // 8개의 정수를 한 번에 처리
            for (; i + 7 < size; i += 8) {
                // 데이터 로드
                __m256i v_data = _mm256_loadu_si256((__m256i*)&data[i]);
        
                // 음수인 요소를 찾기 위한 마스크 생성
                __m256i mask = _mm256_cmpgt_epi32(zero, v_data);
        
                // 음수인 요소를 0으로 설정
                __m256i v_result = _mm256_blendv_epi8(v_data, zero, mask);
        
                // 결과 저장
                _mm256_storeu_si256((__m256i*)&data[i], v_result);
            }
        
            // 남은 요소 처리
            for (; i < size; ++i) {
                if (data[i] < 0) {
                    data[i] = 0;
                }
            }
        }
        </code></pre>
        
    - **설명:**
        - `_mm256_cmpgt_epi32`로 음수인 요소의 mask를 만든다.
        - `_mm256_blendv_epi8`이 mask를 보고 음수 자리만 0으로 바꾼다.
        - 비교와 선택이 전부 SIMD 연산이라 branch가 없다.
- **벤치마킹 결과**
    - branch 버전과 branchless 버전의 성능 비교.
    - cycle 수, 실행 시간 같은 지표.

### 8. 도구

- **Profiling, benchmarking**: `perf`, `gprof`, `Intel VTune`으로 병목을 찾는다.
- **컴파일러 최적화**: 컴파일러가 코드를 어떻게 최적화하는지 알고, 실제로 나온 assembly를 확인할 줄 알아야 한다.
- **Intrinsic, 저수준 프로그래밍**: CPU별 명령어를 직접 써서 최적화한다.
- **정적 분석**: 코드 경로를 분석해서 branch가 생길 만한 곳을 찾는다.

### 9. 잠재적인 단점

branchless 코드는 읽기 어렵다. 예제 1의 `(x + mask) ^ mask`를 보고 바로 절대값이라고 알아보기는 쉽지 않고, 그만큼 유지보수도 힘들다.

항상 빠른 것도 아니다. 모든 코드가 branchless로 이득을 보지는 않고, branch가 있는 쪽이 더 빠를 때도 있다. CPU 아키텍처에 따라 효과가 달라지고, 코드 경로가 복잡해지면 디버깅도 어려워진다.

### 10. 모범 사례

결국 성능과 코드 명확성 사이의 trade-off다.

![image.png](../images/Branchless_Programming/image%209.png)

profiling으로 찾은 중요한 코드 경로에만 조금씩 적용하고, 최적화한 뒤에도 결과가 같은지 테스트로 확인한다. 새 CPU 기능과 명령어 세트가 나오면 그것도 챙겨 본다.
