Title: 부동소수점(float) 정밀도와 Decimal/Bigint가 필요한 이유
Date: 2025-05-19 13:32
Modified: 2025-05-19 14:24
Tags: data structure
Author: 박이삭
Category: data
Summary: 0.1 + 0.2가 왜 딱 떨어지지 않는지 float의 내부 표현으로 설명하고, 반복 덧셈과 연산 순서로 오차가 커지는 과정, Decimal과 BigInt의 내부 구현과 사용법, 수치 오차로 생긴 장애 사례까지 정리했다.



서비스를 운영하다 보면 수치 계산에서 미묘한 오차를 만난다.
Python에서 `0.1 + 0.2`를 출력해 보면 이렇게 나온다.

```python
>>> 0.1 + 0.2
0.30000000000000004
```

처음 보면 “이게 뭐지?” 싶다.

이 오차가 왜 생기는지, 정확한 계산이 필요할 때 왜 float 대신 BigInt나 Decimal을 써야 하는지 정리해 둔다.

---

## float란 무엇인가?

float는 실수를 표현할 때 가장 흔히 쓰는 데이터 타입이다. 대부분 IEEE 754 표준을 따른다.

![image.png](../images/float_bigint/image.png)

Python의 기본 float 타입은 64비트(double precision) 부동소수점 숫자다. IEEE 754의 64비트 float는 이렇게 생겼다.

| **구성 요소** | **비트 수** | **설명** |
| --- | --- | --- |
| 부호(S) | 1비트 | 양수/음수 구분 |
| 지수(E) | 11비트 | 스케일 조정 |
| 가수(F) | 52비트 | 실제 수치 정보 |

이 구조로는 정확히 표현할 수 없는 소수가 생긴다. 0.1, 0.2 같은 십진 소수가 대표적이다. 2진수로 딱 떨어지지 않아서 저장하는 순간 약간의 오차가 들어간다.

---

## 왜 계산할수록 정밀도가 떨어질까?

부동소수점 계산에서 오차가 쌓이는(loss of precision) 이유는 세 가지다.

- 가수(fraction)의 비트 수가 고정돼 있어서 계산 중에 일부 자릿수가 버려진다.
- rounding이 자동으로 적용된다.
- 부동소수점 연산은 결합법칙이 성립하지 않아서, 사칙연산 순서에 따라 결과가 달라질 수 있다.

### 예시 1: 반복 덧셈

```python
total = 0.0
for _ in range(1000000):
    total += 1e-10

print(total)
# 기대값: 0.1
# 출력값: 0.09999999999994...
```

### 예시 2: 덧셈 순서에 따라 다른 결과

```python
a = 1e16
b = -1e16
c = 1.0

print((a + b) + c)  # 결과: 1.0
print(a + (b + c))  # 결과: 0.0
```

정수형이나 Decimal에서는 이런 일이 없다.

---

## 그렇다면 정밀한 계산이 필요한 경우엔?

정확한 계산이 필요하면 float 대신 이런 것을 쓴다.

- Decimal: 고정 소수점이다. 반올림 오차가 없다.
- BigInt(arbitrary-precision int): 자릿수 제한 없이 정수를 계산한다.

### Decimal 예시 (Python)

```python
from decimal import Decimal, getcontext

getcontext().prec = 30  # 정밀도 설정

a = Decimal("0.1")
b = Decimal("0.2")
print(a + b)  # 정확하게 0.3 출력
```

### BigInt 예시 (Python)

```python
a = 10**100
b = 10**100
print(a + b)
# 출력: 200000000000000000000...000 (총 101자리 수)
```

---

## Decimal과 BigInt는 어떻게 구현되어 있을까?

"정밀하다"로 끝내기엔 아쉽다. 안에서는 float과 뭐가 다를까?

### Decimal의 내부 구현

Python의 `decimal.Decimal`은 문자열 기반의 decimal fixed-point 연산을 한다.

- 숫자를 문자열이나 정수 배열로 나눠서 보관한다.
- `context`로 precision, rounding 방식, overflow 정책 등을 정한다.
- float 연산이 아니라 정확한 decimal arithmetic이다.

내부 구조를 개념적으로 그리면 이렇다.

```python
Decimal("123.45") -> {
    sign: 0,
    digits: (1, 2, 3, 4, 5),
    exponent: -2  # 소수점 위치
}
```

float처럼 2진수로 바꾸지 않고 십진수 그대로 들고 있으니 0.1도 정확히 표현된다.

Python의 Decimal은 IEEE 754-2008 Decimal128을 일부 참고했고, C 구현체와 decimal.py(Python 구현체)를 같이 제공한다.

### BigInt (Arbitrary Precision Integer)

Python의 int는 자동으로 BigInt 모드로 바뀐다. 비트 수가 정해진 C의 int, long과 달리 아주 큰 수도 다룬다.

```
a = 2**1024
print(a)  # 수백 자리의 숫자도 문제 없음
```

### 내부 구조 요약

숫자를 고정 크기의 “digit 배열”로 쪼개서 저장하고, 연산은 자릿수 단위로 한다. 초등학교에서 배운 세로셈과 같다. 그래서 메모리가 허용하는 한 크기 제한 없이 정수를 계산할 수 있다.

Python 안에서는 `PyLongObject` 구조체로 구현돼 있다. 기본 단위는 C의 uint32_t 혹은 uint30_t이고(시스템에 따라 다르다), 이 digit을 리스트처럼 이어서 수를 표현한다.

예를 들어 12345678901234567890은 안에서 이렇게 표현된다.

```
# 계산하는 방법
n = 12345678901234567890
base = 2**32

digits = []
while n > 0:
    digits.append(n % base)
    n = n // base

print(digits)  # [3944680146, 2874452364] (32-bit 기준, big-endian)
```

자릿수 배열을 이어 붙여 수를 만들고, 덧셈·곱셈·거듭제곱은 배열 위에서 돌아가는 알고리즘으로 처리한다.

### 참고로

- Python 표준 모듈 decimal.py에는 순수 Python 구현이 있고, 실제로는 cdecimal이라는 C 구현이 쓰인다(Python 3.3부터 기본 포함).
- Java의 BigInteger, JavaScript의 BigInt, Rust의 num-bigint도 비슷하게 자릿수 단위로 계산한다.
- Python int는 알아서 BigInt로 승격되니 BigInt 타입이 따로 없다.

덕분에 Python에서는 float의 한계를 넘는 고정 정밀 계산을 할 수 있다. 대신 느리고 메모리를 더 먹으니 용도에 맞게 골라 써야 한다.

---

## BigInt가 필요한 실제 분야

| **분야** | **이유** |
| --- | --- |
| 금융/회계 | 0.01 단위까지 오차 없이 계산되어야 함 (소수점 버림 불가) |
| 암호학 | 수십 자리 이상의 큰 수로 암호 계산 수행 (RSA 등) |
| 과학/시뮬레이션 | 부동소수점 오차가 결과에 큰 영향을 미칠 수 있음 |
| 데이터 분석 | 금액, 세금, 환율 등에서 오차가 누적되면 큰 문제 발생 |

---

## 실무 사례: 수치 오차로 인한 장애

### 실제 장애 사례: 수수료 계산 오류

한 핀테크 서비스는 결제 금액에 따라 수수료를 계산하면서 float을 쓰고 있었다.

```python
fee = amount * 0.015  # 1.5% 수수료
```

멀쩡해 보이지만 특정 금액(예: 899원)에서 계산값이 13.485000000000001처럼 나왔고, 이걸 `round(fee, 2)`로 처리하니 13.48이 되어 고객에게 수수료가 덜 부과됐다.

Decimal로 이렇게 고쳤다.

```python
from decimal import Decimal, ROUND_HALF_UP

fee = Decimal("899") * Decimal("0.015")
fee = fee.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
```

### pandas / numpy에서의 float 주의점

pandas에서 float을 비교할 때는 `.round()`나 `np.isclose()`를 쓴다.

```python
import pandas as pd
import numpy as np

df = pd.DataFrame({"value": [0.1 + 0.2, 0.3]})
print(df)

# 비교할 때는 직접 == 하지 말고 다음 중 하나를 사용
df["eq"] = np.isclose(df["value"], 0.3)
```

numpy에서는 누적 연산의 float 오차를 생각해야 한다.

```python
import numpy as np

a = np.ones(10**6) * 1e-10
print(np.sum(a))  # float64로 누적 → 오차 발생
```

NumPy는 `dtype=np.float64`를 써도 누적 오차를 피할 수 없다. 고정 소수점 처리가 필요하면 `decimal.Decimal`로 직접 계산해야 한다.

### Django ORM에서 Decimal 사용하는 법

금액, 수수료 같은 값은 `DecimalField`로 정의하고 float은 쓰지 않는다.

```python
from django.db import models

class Transaction(models.Model):
    amount = models.DecimalField(
        max_digits=10,  # 전체 자리수
        decimal_places=2  # 소수점 이하 자리수
    )
```

float을 쓰면 저장하는 순간 오차가 들어갈 수 있고, DB 이관이나 unit test, 정산에서 값이 어긋난다.

---

## 비교 정리

| **구분** | **float** | **Decimal** | **BigInt** |
| --- | --- | --- | --- |
| 정밀도 | 약 15~17 자리 | 설정 가능 (무제한에 가까움) | 무제한 정수 |
| 속도 | 빠름 | 느림 | 느림 |
| 오차 발생 | 있음 | 없음 | 없음 |
| 주요 사용처 | 일반 연산, 그래픽 | 금융, 세금 | 암호, 정밀 계산 |

---

## 정리하며

웹/서버 개발에서는 float로 충분할 때가 많다. 다만 아래 경우라면 float을 써도 되는지 다시 봐야 한다.

- 금액 계산을 다룰 때 (특히 복합 계산, 환율 변환 등)
- 반복 연산이 많은 시뮬레이션이나 모델링
- 보안/암호 관련 코드
- 분산 시스템에서 수치 결과의 정합성이 중요한 경우

현업에서도 이런 버그나 사고는 생각보다 자주 난다.