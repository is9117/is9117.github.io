Title: pytest in python
Date: 2024-01-08 06:15
Modified: 2024-01-15 03:20
Category: backend
Tags: CI, backend, django, git, python, pytest
Author: Isaac Park
Summary: Django 프로젝트에 pytest를 도입한 이유와 구성을 정리했다. fixture와 scope, conftest로 공유하는 패턴, mark·assert·mocker 사용법, test DB와 cache 격리, coverage와 GitHub Actions CI까지 다룬다.


## 목차

---

## Abstract

pytest를 어떻게 구성해서 쓰고 있는지 정리한다. DB가 걸린 테스트를 어떻게 설계하고 돌리는지가 중심이다.

테스트 실행 방법과 커스터마이징, 이미 만들어 둔 coverage 테스트를 돌리는 법도 적었다. 마지막으로 GitHub Actions로 CI 테스트를 자동화한 스크립트와, PR을 만들 때 필수 merge 조건을 거는 방법, 스크립트를 고칠 여지를 다룬다.


## PyTest

### pytest를 선택한 이유

Python에서 테스트를 짤 때 주로 쓰는 라이브러리는 pytest와 unittest다.

pytest는 3rd-party 라이브러리고 기능이 많으며 요즘 IDE와 잘 붙는다. unittest는 Python 표준 라이브러리에 들어 있고 JUnit(Java unit-test) 스타일을 따른다. 쓰는 법이 단순하다. 기본 기능은 비슷하지만 pytest는 hook이나 scope fixture처럼 더 유연한 기능이 있다.

내가 pytest를 고른 이유는 Python 오픈소스 커뮤니티 상당수가 pytest를 표준으로 쓰고 있어서다. 앞으로 확장하고 유지보수하기에도 그쪽이 안전하다고 봤다.

### framework or vanilla approach

테스트를 설계하다 보면 라이브러리 위에 서비스 전용 테스트 framework를 올리는 경우가 꽤 있다. Win32 API 위에 MFC를 올리듯, pytest 위에 서비스에 맞는 framework를 만들어 재사용과 추상화로 생산성을 올리는 식이다.

이 방식은 한계가 있다. 우선 framework를 만들면 framework 자체도 테스트해야 하고, 그 과정에서 테스트 코드에 버그가 숨어 있어도 찾기 어렵다. 문서도 문제다. 문서가 부족한 framework는 처음 보는 개발자에게 큰 장벽인데, 사내 테스트 framework가 대개 그렇다.

그래서 pytest 기본 기능을 최대한 쓰고, 반복되는 boilerplate만 helper로 빼는 vanilla approach로 갔다. 따로 배울 것 없이 pytest 공식 문서만 보고 테스트를 읽고 쓸 수 있다.

테스트가 복잡해지고 양이 늘어서 생기는 문제는 나중에 다른 방법으로 풀면 된다. MSA(Microservices Architecture)로 도메인을 나누면 테스트 범위가 줄고 서로 독립적이 된다. 프로젝트가 커지면 그때 더 맞는 도구나 설계를 도입하면 된다.

### fixture and scope

pytest fixture는 테스트끼리 공유하는 setup이라고 보면 된다. constructor와 destructor가 있어서, 시작할 때 만들고 끝날 때 치우는 코드를 정의할 수 있다.

```python
@pytest.fixture
def Senior():
	return Student(type=STUDENT.SENIOR)
```

```python
@pytest.fixture
def foo():
	# constructor
	util_obj = Uitls()

	# yield return
	yield util_obj

	# destructor
	util_obj.delete()
```

fixture에는 scope으로 테스트끼리 공유하는 범위를 지정한다. scope에 따라 fixture를 재사용할지 새로 만들지가 정해진다.

**scope**:

- function: 기본값. 지정하지 않으면 이거다. 함수 시작 전후로 리셋된다.
- class: class 안에서 재사용된다.
- module
- package
- session: 전체 테스트 세션에서 공유한다. global scope이라고 보면 된다. multi processing으로 돌리면 session이 여러 개일 수 있다.

```python
@pytest.fixture(scope='session')
def sess():
	# global initialization here
	...
```

```python
import pytest

@pytest.fixture(scope='class')
def setup():
	# setup class here
	yeild
	# tear down class here

# fixture를 parameter사용하지 않고 적용하는 방법
@pytest.mark.usefixtures('setup')
class TestClass1:
	# 모든 test method가 실행 전에 setup 실행
	# 모든 test method 종료 후 tear down 부분 실행

	def test_case1(self):
		pass

	def test_case2(self):
		pass
```

**reference**:

테스트에서 fixture를 쓰는 법은 이렇다.

```python
@pytest.fixture
def foo():
	return 'Hello'

def test_baa(foo):
	print(foo)
	# 'Hello' 출력
```

fixture를 꼭 같은 module에서 정의할 필요는 없다. 다른 모듈에서 정의하고 import해서 써도 된다.

```python
# 위치: foo.py
@pytest.fixture
def foo():
	return 'Hello'
```

```python
# 위치: bar.py
from foo impor foo

def test_bar(foo):
	print(foo)
	# 'Hello' 출력
```

pytest에는 hook이나 공용 fixture를 모아 두는 특별한 모듈이 있다. `conftest.py` 아래에 있는 모듈은 import 없이 그 파일의 fixture를 전부 쓸 수 있다. 이를 fixture discovery라고 한다.

```python
# 위치: tests/conftest.py
import pytest

@pytest.fixture
def foo():
	return 'foo'
```

```python
# 위치: tests/bar.py
# import 불필요

def test_bar(foo):
	print(foo)
	# 'foo' 출력
```

conftest.py를 root directory에 두면 그 안의 hook과 fixture가 모든 테스트에 적용된다. hook function은 아래에서 설명한다.

**autouse**:

autouse를 켜면 fixture를 reference할 수 있는 모든 테스트에 일일이 적지 않아도 자동으로 적용된다. conftest.py에 있는 fixture에 autouse=True를 주면 그 디렉토리의 모든 테스트에 붙는다.

```python
# 위치: tests/conftest.py

import pytest

@pytest.fixture(autouse=True)
def foo():
	print('foo')
```

```python
# 위치: tests/app/test_app.py

def test_bar():
	# 여기서 'foo' 출력
	print('bar')
	# 'bar' 출력
```

scope이 session이고 autouse=True면 접근 가능한 모든 테스트에 fixture가 자동으로 붙으면서 공유되니 singleton처럼 쓸 수 있다. 다만 database 관련 객체를 singleton으로 만들면 transaction 영향을 받아 이슈가 생길 수 있다(test와 transaction은 아래 참고).

### mark

pytest.mark로 테스트에 커스텀 속성을 붙일 수 있다.

**pytest.mark.usefixtures:** 

parameter로 받지 않고 fixture를 테스트에 적용한다.

```python
@pytest.mark.usefixtures('foo')
def test_bar():
	# foo fixture starts here
	...
```

**pytest.mark.skip:**

테스트 코드는 그대로 두고 실행할 때만 건너뛴다.

```python
@pytest.mark.skip(reason='호환성 이슈')
def test_foo():
	# skipped during test run
	...
```

**pytest.mark.parametrize:**

같은 테스트를 파라미터만 바꿔 여러 케이스로 만든다.

```python
@pytest.mark.parametrize(
		('cond', 'expected'),
		[(True, True), (False, False)])
def test_always_true(cond, expected):
	# True == True 와 False == False 두 테스트가 실행 됨
	assert cond == expected
```

**pytest.mark.django_db:**

Django ORM에 접근하려면 필요한 mark다. pytest-django package의 커스텀 mark다.

pytest와 database는 아래 참고.

```python
@pytest.mark.django_db
def test_user():
	user = MedicalStaffFactory()
	user.delete()
```

### assert

테스트 함수 안에서 결과가 기대대로인지, 실패로 처리할지를 적는 방법이다.

**기본사용법**

```python
def test_foo():
	assert True is True    # 성공
	assert True is False   # 실패, test run에서 실패 및 error message
	assert True is False, 'reason here'
```

**exception**

```python
import pytest

def test_exception():
	d = {}
	with pytest.raises(KeyError):  # 성공
		a = d['a']
```

### mocker

mocker는 테스트할 때 일부 모듈이나 3rd party 라이브러리의 동작을 바꿔치기한다.

복잡한 내부 로직을 건너뛰거나, 실제로 호출되면 안 되는 3rd party 라이브러리(예: Twilio API 호출)를 호출된 것으로 치고 넘어갈 수 있어서 기존 코드를 고치지 않고 로직을 테스트할 수 있다.

반환값을 바꿀 수 있고, 어떤 값으로 호출됐는지, 호출됐는지, 몇 번 호출됐는지도 알 수 있다.

pytest에도 기본 mock 기능이 있지만 여기서는 pytest-mocker 패키지의 mocker fixture를 쓴다.

**return 값 변경:**

아래처럼 지정한 모듈의 class, 함수 단위로 반환값을 바꿀 수 있다.

```python
# 위치: myapp/tests/test_serializers.py
def test_check_token_fail(self, user, mocker):
    uid_b64 = base64.urlsafe_b64encode(str(user.id).encode()).decode('utf-8')
    token = TokenGenerator().make_token(user)
    serializer = PasswordResetSerializer(data={
        'password': 'newpassword',
        'token': token,
        'uid_b64': uid_b64,
    })

    mocker.patch('myapp.serializers.TokenGenerator.check_token', return_value=False)
    with pytest.raises(AuthenticationError) as e:
        serializer.is_valid(raise_exception=True)
    assert e.value.args[0] == 'The reset link is invalid'
    assert e.value.args[1] == 401

# 위치: myapp/serializers.py
from some_library.tokens import TokenGenerator  # 이거를 mock
...
class PasswordResetSerializer(serializers.Serializer):

    def validate(self, attr):
        ...
        if not TokenGenerator().check_token(user, token):
            raise AuthenticationError('The reset link is invalid', 401)
        ...
```

**함수 호출정보 확인:**

지정한 함수가 호출됐는지, 어떤 파라미터로 호출됐는지도 확인할 수 있다.

```python
# 위치: myapp/tests/test_views.py
@pytest.mark.django_db()
@pytest.mark.usefixtures('auth_token')
class TestResetEmailWithTokenView:

    def test_reset_email_with_token(self, user, api_client, mocker):

        # 테스트 데이터 설정
        url = reverse('reset-email-with-token')
        acc_token, _ = generate_new_tokens('web-client', user.id)
        headers = {'Authorization': f'Bearer {acc_token}'}

        mock_serializer = mocker.patch('myapp.views.ResetEmailWithTokenView.serializer_class')
        mock_serializer.is_valid.return_value = True
        mock_serializer.data.return_value = {}

        # 요청 전송
        resp = api_client.post(url, {}, **headers)
        assert resp.status_code == status.HTTP_200_OK

        # is_valid 파라미터 확인
        assert mock_serializer.call_count == 1
        assert mock_serializer.call_args[1]['context']['request'].user == user

# 위치: myapp/views.py
class ResetEmailWithTokenView(generics.GenericAPIView):
    serializer_class = ResetEmailWithTokenSerializer
    renderer_classes = (CustomResultRenderer, )

    def post(self, request):
        serializer = self.serializer_class(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
```

### unittest와의 호환성

pytest는 Python unittest, nose 테스트와 100% 호환된다. 테스트를 unittest로 짜고 싶으면 그래도 된다.

### 테스트 discovery

pytest는 설정에 따라 테스트 함수를 자동으로 찾는다. 여기서는 기본 설정을 `pytest.ini`에 두고 pytest가 그걸 읽는다.

```python
[pytest]
DJANGO_SETTINGS_MODULE=myapp.settings
addopts = --reuse-db --disable-warnings --nomigrations
python_files = test*.py
python_functions = test*
```

위 설정으로 `test*.py` 패턴의 모듈을 찾는다. class는 pytest 기본값대로 `Test*` 패턴을, 함수는 설정대로 `test*` 패턴을 찾는다.

```python
# 위치: myapp/tests/test_serializers.py
class TestTokenAuthenticationSerializer:
    def test_validate(self, user):
        ...
```

### reference

설명은 실제로 구현한 테스트 범위로 한정했다. 더 자세한 사용법은 [공식문서](https://docs.pytest.org/en/latest/index.html)를 보면 된다.

## Django와 database 관련

pytest에서 Django 기능을 쓰려고 `pytest-django` 패키지를 쓴다.

Django test는 ORM을 쓸 때 기본으로 test database를 따로 만들어 default database와 분리한다.

![pytest에서 생성된 test_*****_local schema](../images/python_unittest/Untitled.png)

pytest에서 생성된 test_*****_local schema

Django database를 쓰는 테스트에는 전부 transaction이 걸린다. test function, class, module 단위로 transaction이 rollback(혹은 truncate)되면서 다른 테스트와 격리된다.

Django ORM을 쓰는 테스트는 아래 mark를 붙여야 돈다.

```python
# 함수에 django_db 적용
@pytest.mark.django_db
def test_foo():
	# some database access here
  ...

# class에 django_db 적용
@pytest.mark.django_db
class TestCase1:
		def test_foo(self):
				passs
```

```python
# 모듈 전체 django_db 적용
pytestmark = pytest.mark.django_db

# test code here
...
```

### 기본 실행 설정

DB 관련 기본 실행 옵션은 아래처럼 `—-reuse-db —-nomigrations`다.

```python
[pytest]
DJANGO_SETTINGS_MODULE=myapp.settings
addopts = --reuse-db --disable-warnings --nomigrations
python_files = test*.py
python_functions = test*
```

속도 때문에 test DB를 매번 새로 만들고 migration하지 않고 재사용한다.

테스트 중 DB에 남은 데이터 때문에 충돌이 나거나, migration에 문제가 있거나, 새로 추가한 migration을 적용하려면 아래 명령으로 DB를 다시 만들어야 한다.

```bash
$ pytest --create-db --migrations
```

## Custom Fixtures

### mem_cache : fixture

pytest(or unittest)는 cache isolation을 지원하지 않는다. 모든 테스트가 같은 Redis를 쓴다.

pytest hook으로 테스트를 시작할 때 Redis cache를 전부 지우긴 하지만, 테스트 사이에 cache가 원래대로 돌아가지는 않는다. 그래서 어떤 테스트가 만든 cache 때문에, 단독으로 돌리면 멀쩡하던 테스트가 같이 돌리면 깨진다.

이걸 막으려고 in-memory cache로 격리했다.

```python
# 위치: myapp/tests/fixtures.py

@pytest.fixture()
def mem_cache():    # noqa
    # in-memory cache to isolate cache between tests
    # also isolates cache between processes, due to it allows one process to access the cache at a time
    with override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}):
        cache.clear()
        yield
        cache.clear()

# 위치: myapp/tests/test_models.py

# using in-memory cache to isolate cache between tests
@pytest.mark.django_db()
@pytest.mark.usefixtures('mem_cache')
class TestMyModel:

    def test_cache_key_generation(self):
        # Create an instance of the model
        my_instance = MyModelFactory()

        # Cache key
        key = f'cache_key_prefix:model:{my_instance.id}'

        # Assert that the cache key is set correctly
        assert my_instance.cache_key == key
```


위 예제처럼 cache를 쓰는 테스트는 `mem_cache` fixture를 쓰는 게 좋다. Redis 기능이 꼭 필요하면 테스트 전후로 매번 clear해야 한다.


## code coverage

code coverage는 테스트 코드가 전체 코드 중 얼마를 실행하는지 수치로 나타낸 것이다. instrument tool이 테스트 중에 실행된 코드를 기록한다. 어떤 기준으로 "실행됐다"고 볼지는 방법마다 다르고, 리포트에서 커버된 줄 수를 숫자로 볼 수 있다.

이걸로 테스트 안 된 코드가 어디인지, 전체 중 얼마나 빠졌는지 알 수 있다.

![coverage 테스트 출력 예시](../images/python_unittest/Untitled%201.png)

coverage 테스트 출력 예시

가장 많이 쓰는 방법은 line coverage다. 코드 줄이 실행되면 테스트된 것으로 본다.

branch coverage도 있다. 조건문의 true, false가 모두 실행돼야 그 code block이 실행된 것으로 본다.

우리는 가장 기본인 line coverage를 쓴다(pytest-coverage 기본값). 나중에 coverage가 충분히 올라와서 더 엄격한 기준을 걸 수 있을 때 다른 방법으로 바꾸면 된다.

ref: [https://tecoble.techcourse.co.kr/post/2020-10-24-code-coverage/](https://tecoble.techcourse.co.kr/post/2020-10-24-code-coverage/)


## 테스트 문화 및 정책

PR에 추가한 코드에는 테스트 케이스를 필수로 붙이려고 한다. PR의 변경 사항마다 테스트를 새로 쓰거나 기존 테스트를 고쳐서 coverage를 조금씩 올리는 게 목표다.

GitHub Actions에서 테스트가 전부 통과해야 PR을 merge할 수 있게 하고, 완전히 적용하기 전에 적응 기간을 둔다.

처음 coverage 기준을 정하고 점점 올린다.

테스트를 빼먹으면 coverage가 떨어지니 테스트가 다 통과해도 GitHub Actions에서 실패한다. 그러면 테스트를 쓰는 게 자연스럽게 습관이 된다.

## 실행방법

### Prerequisite

test DB를 만들어야 하니 DB user에 권한을 줘야 한다.

```sql
> GRANT ALL PRIVILEGES ON *.* TO 'user'@'%' WITH GRANT OPTION; FLUSH PRIVILEGES;
```

`requirements..txt` 설치

```bash
pip install -r requirements..txt
```

### 기본 테스트

```bash
# 기본 실행
pytest

# 특정 테스트 파일 실행
pytest myapp/tests/test_models.py
pytest myapp/tests/test_views.py::TestTokenGeneration::test_token_generation_permission_check

# 멀티 프로세싱 적용
pytest -n auto
```

관련 설정 파일

- pytest.ini
- myapp/settings/pytest.py

기본 설정은 test DB를 재사용한다.

테스트 중 DB에 남은 데이터 때문에 충돌이 나거나, migration에 문제가 있거나, 새로 추가한 migration을 적용하려면 아래 명령으로 DB를 다시 만들어야 한다.

```sql
$ pytest --create-db --migrations
```

### 커버리지 테스트

line coverage를 기준으로 한다.  
[코드 커버리지 관련 블로그](https://tecoble.techcourse.co.kr/post/2020-10-24-code-coverage/)

```
# 전체 범위
$ pytest --cov=.

# 테스트 못한 코드 표시
$ pytest --cov-report term-missing --cov=

# 80% 커버리지 이하 시 exit 1(fail), CICD에서 많이 사용
$ pytest --cov=. --cov-fail-under=80
```


## GitHub Action(CI)

GitHub Actions script로 특정 이벤트가 생기면 테스트를 자동으로 돌린다.

```yaml
name: Python Tests

on:
  push:
    branches:
      - main
  pull_request:
    branches:
      - main

jobs:
  test:
    runs-on: ubuntu-latest

    steps:
    - name: Checkout code
      uses: actions/checkout@v3

    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: 3.9

    - name: Install dependencies
      run: |
        python -m pip install --upgrade pip
        pip install -r requirements.txt

    - name: Run tests with pytest
      run: |
        pytest --cov=myapp --cov-report=xml
```
