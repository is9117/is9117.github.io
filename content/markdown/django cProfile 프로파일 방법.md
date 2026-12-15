Title: django cProfile 프로파일 방법
Date: 2024-04-19 11:20
Modified: 2024-04-22 16:12
Tags: django, profiling, python
Author: 박이삭
Category: backend
Summary: Django 서비스가 느려졌을 때 cProfile로 원인을 찾는 법을 정리했다. cProfile 출력 읽는 법과 CLI 옵션, django-extensions runscript로 스크립트를 프로파일링하는 법, 덤프 파일을 snakeviz로 보는 법을 다룬다.


## 전언

개발·운영하는 서비스가 느려지거나 기능이 바뀌면 서비스가 실제로 어떻게 도는지 뜯어봐야 할 때가 있다. 느려진 이유를 찾아 고치기도 하고, 기능 변경(추가)이 어디에 영향을 주는지 보기도 한다. Python에는 프로파일링 툴이 여럿 있는데, 여기서는 내가 쓰는 cProfile 사용법을 정리한다.

## cProfile

cProfile은 C extension으로 만든 프로파일링 라이브러리 겸 툴이라 overhead가 낮다.

다만 Python level function에는 overhead가 붙고 C level function에는 붙지 않는다. 그래서 결과에서 Python level 코드가 실제보다 조금 느리게 나올 수 있다.

결과는 call stack을 따라 function 단위로 나온다.

```python
214 function calls (207 primitive calls) in 0.002 seconds

Ordered by: cumulative time

ncalls  tottime  percall  cumtime  percall filename:lineno(function)
     1    0.000    0.000    0.002    0.002 {built-in method builtins.exec}
     1    0.000    0.000    0.001    0.001 <string>:1(<module>)
     1    0.000    0.000    0.001    0.001 __init__.py:250(compile)
     1    0.000    0.000    0.001    0.001 __init__.py:289(_compile)
     1    0.000    0.000    0.000    0.000 _compiler.py:759(compile)
     1    0.000    0.000    0.000    0.000 _parser.py:937(parse)
     1    0.000    0.000    0.000    0.000 _compiler.py:598(_code)
     1    0.000    0.000    0.000    0.000 _parser.py:435(_parse_sub)
```

- ncalls: number of calls. 호출 횟수
- tottime: total time. subfunction에서 쓴 시간을 뺀, 함수 안에서만 쓴 시간
- percall: tottime / ncalls. 호출당 시간
- cumtime: cumulative time. subfunction까지 포함한 전체 시간
- percall: cumtime / ncalls
- filename:lineno(function): 파일명, 줄 번호, 함수명

## CLI 사용법

```python
$ python -m cProfile [-o output_file] [-s sort_order] (-m module | myscript.py)
```

- `-o` : 결과를 stdout 대신 덤프 파일로 저장한다.
- `-s` : stdout으로 출력할 때 정렬 방식. `-o`를 안 쓸 때만 먹는다. Ref: [sort_stats()](https://docs.python.org/3/library/profile.html#pstats.Stats.sort_stats)
- `-m` : 스크립트 말고 모듈을 실행할 때 쓴다.
ex) `python -m cProfile -m pip install django` : pip install 프로파일

예시:

```python
$ python -m cProfile -o out.prof manage.py runserver 0.0.0.0:8000
```

```python
$ python -m cProfile -o out.prof test_script.py <args1> <args2>
```

## script over django

서버를 띄워서 재도 되지만, 시작과 끝이 매번 같아서 반복해 돌릴 수 있는 스크립트로 분석해야 할 때가 있다. 여기서는 Django 기능(ORM 등)을 쓰는 Python 스크립트를 프로파일링한다.

django-extensions의 RunScript를 쓴다. Django를 쓰는 Python 스크립트를 간편하게 만들고 실행하게 해 주는 툴이다.

```python
memo_care_backend/
├── manage.py
├── ...
└── scripts/
    └── profile_script.py
```

기본 디렉토리는 위처럼 `<root_project>/scripts`다. 여기에 Python 파일을 두면 아래처럼 실행할 수 있다.

```python
# memo_care_backend/scripts/test_script.py

from django.conf import settings

def run(*args):
		# django extension이 run함수를 entry point로 잡습니다.
		print(f"[*] DATABASES settings: {settings.DATABASES}, args1: {args[0]}")
```

```bash
$ python -m cProfile -o out.prof manage.py runscript test_script --script-args foo

[*] Current Secret ID: [******-secret-env]
[*] Current ENV file: [.env.isaacpark]
[*] AWS ENV: dev | IAM: isaac@*****.com

[*] DATABASES settings: {'default': {'NAME': '*********', 'USER': 'user', 'PASSWORD': '*******', 'HOST': 'localhost', 'PORT': 3307, 'ENGINE': 'django.db.backends.mysql', 'CHARSET': 'utf8mb4', 'OPTIONS': {'read_default_file': '/Users/isaacpark/git/backend/******/my.cnf'}, 'ATOMIC_REQUESTS': False, 'AUTOCOMMIT': True, 'CONN_MAX_AGE': 0, 'TIME_ZONE': None, 'TEST': {'CHARSET': None, 'COLLATION': None, 'MIGRATE': True, 'MIRROR': None, 'NAME': None}}}, args1: foo
```

다른 위치에 있는 파일을 스크립트로 쓰려면 `—-chdir`를 준다.

```bash
$ python -m cProfile -o out.prof manage.py runscript --chdir <other_dir> <script_name>
```

## 덤프파일 분석 툴

cProfile 덤프 파일을 시각화해 주는 툴은 많다. 나는 몇 개 써 보고 `snakeviz`로 정했다.

Official site: [https://jiffyclub.github.io/snakeviz/](https://jiffyclub.github.io/snakeviz/)

```python
$ python -m pip install snakeviz
```

```python
$ snakeviz program.prof
```

실행하면 브라우저가 자동으로 열린다.

![Untitled](../images/django_cProfile/Untitled.png)

Snakeviz 화면:

맨 아래에서 function을 검색할 수 있다.

왼쪽에는 stack depth, UI style, cutoff 설정이 있다. depth는 UI에 표시할 stack 깊이다. cutoff는 parent function 대비 cumtime이 작은 function을 UI에서 숨긴다.

![Untitled](../images/django_cProfile/Untitled%201.png)
