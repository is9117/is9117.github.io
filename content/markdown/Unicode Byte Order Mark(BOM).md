Title: Unicode Byte Order Mark(BOM)
Date: 2025-07-28 04:21
Modified: 2025-07-28 04:29
Tags: format, encoding, unicode
Author: 박이삭
Category: backend
Summary: UTF-8·UTF-16·UTF-32 파일 앞에 붙는 BOM이 무엇이고 왜 있는지 signature별 바이트 패턴과 장단점으로 정리하고, hex viewer·VS Code·charset-normalizer로 찾고 Python open()으로 읽는 법을 적었다.

---

텍스트 파일을 다루다 보면 가끔 인코딩 문제가 생긴다. 다국어를 지원하거나 여러 플랫폼을 오가며 Unicode 파일을 열 때, 파일 맨 앞에 숨어 있는 BOM(Byte Order Mark)이 원인일 때가 있다. BOM이 무엇이고 어떻게 다루는지 Python 예시와 함께 정리한다.

## BOM의 소개

BOM은 Unicode 텍스트 파일 맨 앞에 들어가는 특수한 바이트 시퀀스로, 파일의 인코딩 형식(UTF-8, UTF-16, UTF-32)과 endianness를 나타낸다. Unicode 표준에서는 U+FEFF(Zero Width No-Break Space) 문자로 정의돼 있고, 파일의 signature 역할을 한다.

BOM은 1990년대 Unicode가 도입될 때부터 쓰였고, 텍스트 에디터나 프로그램은 BOM을 보고 파일을 제대로 해석한다. UTF-16 파일에서는 big endian과 little endian을 구분하는 데 꼭 필요하다.

## 목적

BOM이 하는 일은 셋이다.

- **인코딩 자동 탐지**: 파일을 열 때 프로그램이 UTF-8인지 UTF-16인지 알아서 판단하게 한다.
- **바이트 순서 식별**: 멀티바이트 인코딩(UTF-16, UTF-32)에서 big endian(BE)과 little endian(LE)을 구분한다. CPU 아키텍처(Intel, PowerPC 등)마다 바이트 순서가 다를 수 있어서 필요하다.
- **호환성 향상**: 여러 플랫폼을 오가도 텍스트 파일을 같은 방식으로 읽게 한다.

BOM 없이 파일을 열면 인코딩을 추측해야 하니 mojibake 같은 문자 깨짐이 생길 수 있다.

## Signature

BOM은 인코딩마다 바이트 시퀀스가 다르다. 주요 인코딩의 BOM signature는 이렇다(hex 표기).

- **UTF-8**: `EF BB BF`
- **UTF-16 BE (Big Endian)**: `FE FF`
- **UTF-16 LE (Little Endian)**: `FF FE`
- **UTF-32 BE**: `00 00 FE FF`
- **UTF-32 LE**: `FF FE 00 00`

signature는 파일 맨 앞에 있고, 텍스트로 보이지 않게 설계됐다. 그래도 환경에 따라 BOM이 화면에 보이거나 문제를 일으키기도 한다.

## 사용법

BOM을 넣는 방법은 두 가지다.

- **파일을 만들 때 추가**: 텍스트 에디터(Notepad++ 등)나 프로그래밍 라이브러리로 파일을 저장할 때 "UTF-8 with BOM" 옵션을 고른다.
- **프로그램에서 삽입**: Python에서 파일을 쓸 때 BOM을 직접 넣을 수 있다.

Python에서 UTF-8 BOM을 넣는 예시:

```python
with open('example.txt', 'w', encoding='utf-8-sig') as f:
    f.write('Hello, Unicode!')
```

`'utf-8-sig'` 인코딩이 BOM을 자동으로 붙인다.

## 장점

- **자동화**: 프로그램이 인코딩을 추측하지 않고 정확히 알 수 있어 오류가 준다.
- **호환성**: Windows 같은 시스템이 기본으로 지원해서 다국어 텍스트를 다루기 편하다.
- **간단함**: 파일 헤더처럼 동작해서 별도 메타데이터 없이 인코딩 정보를 넘긴다.

대용량 텍스트 파일이나 국제화 프로젝트에서 특히 유리하다.

## 단점

- **호환성 문제**: 일부 오래된 프로그램(PHP 스크립트 등)이나 UTF-8만 가정하는 시스템에서는 BOM이 "ï»¿"처럼 보이거나 에러를 낸다.
- **불필요한 오버헤드**: UTF-8에는 BOM이 필요 없는데 파일이 3바이트 늘고, XML/JSON 같은 형식에서는 파싱 오류가 날 수 있다.
- **탐지 어려움**: BOM을 따로 처리하지 않으면 스크립트나 API가 예상하지 못한 문자로 읽는다.

그래서 BOM을 피하고 인코딩을 명시적으로 지정하는 쪽을 선호하는 개발자도 있다.

## 탐지 방법(예시, utf-8, utf-16, utf-32, both endian)

UTF-8, UTF-16, UTF-32(BE/LE 모두) 파일로 BOM을 찾는 방법을 몇 가지 본다.

테스트 파일:

```
Hello, this is a sample text file with a BOM.
This file can be used to test BOM detection.

```

### hex viewer(to check raw bom)

hex editor(HxD, Hex Fiend 등)로 파일의 raw 바이트를 본다. 파일을 열고 처음 몇 바이트를 보면 BOM signature가 있다.

- UTF-8: BOM 없는 경우
    
    ![image.png](../images/BOM/image.png)
    
- UTF-8: `EF BB BF`
    
    ![image.png](../images/BOM/image%201.png)
    
- UTF-16 BE: `FE FF`
    
    ![image.png](../images/BOM/image%202.png)
    
- UTF-16 LE: `FF FE`
    
    ![image.png](../images/BOM/image%203.png)
    
- UTF-32 BE: `00 00 FE FF`
    
    ![image.png](../images/BOM/image%204.png)
    
- UTF-32 LE: `FF FE 00 00`
    
    ![image.png](../images/BOM/image%205.png)
    

가장 정확하지만 손으로 하나씩 봐야 한다.

### vscode(text editor)

VS Code에서 파일을 열고 오른쪽 아래 상태바에서 인코딩을 확인한다. "UTF-8 with BOM"으로 나오면 BOM이 있다.

![image.png](../images/BOM/image%206.png)

- 탐지와 제거: 명령 팔레트(Ctrl+Shift+P)에서 "Change Encoding"을 검색한 뒤, "Reopen with Encoding"으로 BOM을 무시하고 열거나 "Save with Encoding"으로 BOM을 빼고 저장한다.
    
    ![image.png](../images/BOM/image%207.png)
    
- 예시: UTF-16 LE 파일을 열면 BOM을 알아서 인식하고 맞는 endian으로 보여준다.

### python code detection(custom algorithm)

Python으로 BOM을 직접 검사하는 코드를 짤 수도 있다. 파일을 바이너리 모드로 열고 앞쪽 바이트를 확인한다.

```python
def detect_bom(filename):
    with open(filename, 'rb') as f:
        raw = f.read(4)  # 최대 4바이트 (UTF-32)
        if raw.startswith(b'\\xEF\\xBB\\xBF'):
            return 'UTF-8'
        elif raw.startswith(b'\\xFE\\xFF'):
            return 'UTF-16 BE'
        elif raw.startswith(b'\\xFF\\xFE'):
            return 'UTF-16 LE'
        elif raw.startswith(b'\\x00\\x00\\xFE\\xFF'):
            return 'UTF-32 BE'
        elif raw.startswith(b'\\xFF\\xFE\\x00\\x00'):
            return 'UTF-32 LE'
        else:
            return 'No BOM'

print(detect_bom('example.txt'))

```

BE/LE를 모두 다루는 간단한 탐지 코드다.

### python library(charset-normalizer)

charset-normalizer 라이브러리를 쓰면 BOM을 포함해 인코딩을 자동으로 탐지한다. `pip install charset-normalizer`로 설치한다.

```python
from charset_normalizer import from_path

result = from_path('example.txt')
print(result.best().encoding)  # 예: 'utf-8' (BOM 고려)

```

이 라이브러리는 BOM signature를 먼저 확인하고, 내용 분석도 같이 한다. UTF-8/16/32를 모두 지원한다.

## 읽는 방법

BOM이 있는 파일을 읽을 때는 인코딩을 제대로 지정해야 한다.

### python open with encoding parameter

Python `open()`의 `encoding` 파라미터로 BOM을 처리한다. `'utf-8-sig'`처럼 `-sig`를 붙이면 BOM을 자동으로 건너뛴다.

```python
# BOM 무시하고 읽기
with open('example.txt', 'r', encoding='utf-8-sig') as f:
    content = f.read()
    print(content)  # BOM 없이 텍스트 출력

# UTF-16 예시
with open('example_utf16.txt', 'r', encoding='utf-16') as f:  # 자동 BOM 처리
    content = f.read()

# UTF-16-LE 예시
with open('example_utf16-le.txt', 'r', encoding='utf-16-le') as f:  # 자동 BOM 처리
    content = f.read()
```

이렇게 하면 UTF-8, UTF-16, UTF-32 파일을 안전하게 읽을 수 있다. endian은 BOM을 보고 자동으로 정해진다.

## 정리하며

BOM은 Unicode 파일의 인코딩과 바이트 순서를 분명하게 해 주지만, 호환성 문제를 일으키기도 한다. 그래서 사용자가 올린 txt, csv, html 파일은 읽기 전에 꼭 인코딩을 확인해야 한다.

BOM이 없는 인코딩도 많다. 레거시 인코딩인 ISO-8859-1(Latin-1)이나 Windows-1252는 BOM이 없어서 파일 내용으로 인코딩을 추정해야 한다. 한국어 텍스트에 흔히 쓰던 EUC-KR(Extended Unix Code for Korean, KS C 5601 기반)과 CP949(IBM-949, MS949, UHC라고도 부른다)도 BOM이나 고유 signature가 없다. 프로그램이 내용을 분석하거나 사람이 인코딩을 지정해 줘야 한다. 이런 인코딩은 Unicode 이전에 널리 쓰였고, 지금은 UTF-8로 옮기기를 권한다.
