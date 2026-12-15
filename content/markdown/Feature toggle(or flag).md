Title: Feature toggle(or flag)
Date: 2024-03-22 11:38
Modified: 2024-03-22 11:38
Tags: backend, deploy, git, operation
Author: 박이삭
Category: backend
Summary: 배포와 기능 공개를 분리하는 feature toggle의 종류와 django-waffle 적용법, endpoint versioning·하위호환 schema·clean-up 전략, 11번가·당근·배민·구글의 도입 사례를 정리했다.

---

## 배경

여러 명이 큰 git 저장소 하나에서 동시에 개발하다 보면 부딪히는 이슈가 있다. 그 이슈와 해결 방법으로 feature toggle을 정리한다.
여기서는 dev / release / main branch를 각각 Dev / QA / Prod 환경에 매칭해서 배포·운영하는 조직을 가정한다.

## 이슈

QA 환경에 여러 feature branch를 올리다 보면 곤란할 때가 있다. 외부 요인으로 어떤 기능의 QA 일정이 밀렸는데 다른 스쿼드는 배포를 해야 하는 경우다. 이미 release branch에 merge된 코드를 되돌리거나, 배포에 영향이 없게 임시로 주석 처리해서 commit해야 한다. 시간이 들고 배포 과정도 꼬인다.

스쿼드마다 개발 주기와 기간이 다른 것도 문제다. 덜 끝난 코드는 최신 branch에 바로 merge할 수 없으니 동기화가 늦어지고, 마지막에 merge할 때 코드 충돌이나 DB migration 충돌이 나기 쉽다.

Feature toggle을 쓰면 개발 중인 기능을 작은 단위로 쪼개서 관리할 수 있다. PR이 작아지니 PR 전에 필요한 unit test가 분명해지고 리뷰할 범위도 줄어든다. 최신 branch와 더 자주 동기화하니 코드 충돌과 migration 충돌도 줄어든다. QA에서 어떤 기능 배포가 밀려도 다른 스쿼드 배포에는 영향이 없다.

![Untitled](../images/feature_flags/Untitled.png)

## Feature toggle

### 1. 기능설명

feature toggle은 새로 개발한 기능과 이전 기능 중 어느 쪽을 쓸지 toggle(혹은 flag)로 고르게 하는 기술이다. toggle 값을 어디에 두느냐에 따라 구현이 갈린다.

**저장소**

- 환경변수
- DB
- cache

저장소마다 장단점이 있다. DB나 cache에 두면 라이브로 기능을 on, off할 수 있다. 대신 network를 한 번 더 타야 하는 overhead가 있다(DB는 DB대로 overhead가 더 있다). 환경변수는 서버가 뜰 때 한 번 읽으니 overhead가 거의 없지만(branch miss overhead 정도), toggle을 on, off하려면 서버를 재배포해야 한다.

![Untitled](../images/feature_flags/Untitled%201.png)

feature toggle로 위 이슈 말고도 할 수 있는 게 많다.

- 유연한 배포 일정: 기능 릴리즈 일정까지 기다리지 않고 미리 배포하고 테스트할 수 있다.
- git 통합 cycle 축소: 큰 기능을 작게 쪼개서 개발하고 통합한다.
- 서비스 dependency 제한 없음: 연동되는 파트(web, mobile, win32 등)나 서비스가 호환될 때까지 신규 기능 배포를 미룰 필요가 없다.
- 사용자별 기능 배포(permission toggle): 특정 사용자에게만 기능을 열어 테스트한 뒤 전체에 적용한다. toggle router 같은 기능이 필요하다.
- canary 배포(canary toggle): 기능을 비율로 나눠(예. 20% : 80%) Prod에서 점진적으로 테스트한다. DB 저장소와 복잡한 router가 필요하다.
- A/B 테스트: 같은 기능을 다른 알고리즘으로 구현했다면, 조건에 따라 두 개(혹은 그 이상)를 같이 서비스할 수 있다. 사용자별로 혹은 랜덤으로 나눠 A/B 테스트를 한다.

### 2. toggle category

toggle은 아래 이미지처럼 여러 종류로 나누고 종류별로 life cycle을 관리할 수 있다.

![참고: [https://martinfowler.com/articles/feature-toggles.html](https://martinfowler.com/articles/feature-toggles.html)](../images/feature_flags/Untitled%202.png)

참고: [https://martinfowler.com/articles/feature-toggles.html](https://martinfowler.com/articles/feature-toggles.html)

**Release toggles:**

기능 배포와 코드 배포를 분리하는 릴리즈용 toggle이다.

**Experiment toggle:**

실서비스에서 실험(A/B 테스트, 신기능 등)을 해 보고 싶을 때 쓴다.

**Ops toggle:**

개발자 권한으로 뭔가 하고 싶거나 운영 측면에서 제어할 때 쓴다. 예로 B2C 서비스에서 트래픽이 갑자기 spike하면 부하가 큰 추천 알고리즘을 꺼 버리는 “Kill Switches”가 있다. 즉 수동 circuit breaker다.

**Permission toggle:**

베타 테스트처럼 특정 사용자에게만 열고 싶은 기능에 쓰는 toggle이다. canary toggle도 여기 속한다. 임시로 쓰고 동적으로 바꿀 수 있어야 해서, 상시 permission 관리 시스템과는 따로 둔다.

### 3. django-waffle

[https://waffle.readthedocs.io/en/stable/](https://waffle.readthedocs.io/en/stable/)

feature toggle은 여러 방법으로 구현할 수 있다. 여기서는 DB를 쓰는 Django 라이브러리를 본다.

![[https://djangopackages.org/grids/g/feature-flip/](https://djangopackages.org/grids/g/feature-flip/)](../images/feature_flags/Untitled%203.png)

[https://djangopackages.org/grids/g/feature-flip/](https://djangopackages.org/grids/g/feature-flip/)

기본으로 cache를 써서 DB 부하를 줄인다. cache ttl은 Django default cache ttl을 따르는 것으로 확인했다. cache flush는 flag / switch 객체를 save할 때 cache `delete_many`로 관리 중인 cache를 전부 지우는 방식이다.

기본 설정 값:

```python
WAFFLE_SWITCH_DEFAULT = False   # automatically created switch value
WAFFLE_FLAG_DEFAULT = False     # automatically created flag value
WAFFLE_CREATE_MISSING_SWITCHES = True # automatically create switch if does not exist
WAFFLE_CREATE_MISSING_FLAGS = True # automatically create flag if does not exist
```

사용 예시:

switch는 str key로 bool 값을 저장하는 자료구조다.

```python
from waffle import switch_is_active

def example_function(*args, **kwargs):
	if switch_is_active('example_function_switch'):
		# active: new code
	else:
		# inactive: old code
```

flag는 user, group, authentication, superuser 같은 조건에 따라 bool 값을 돌려주는 자료구조다. Django request 객체에서 요청 정보를 꺼내 condition을 검사한다.

```python
from waffle import flag_is_active

def example_function(request, *args, **kwargs):
	if flag_is_active(request, 'example_function_flag'):
		# active: new code
	else:
		# inactive: old code
	pass
```

decorator만 써서 class method를 분기할 수도 있다(구현 필요, ref: [당근기술블로그](https://medium.com/daangn/%EB%A7%A4%EC%9D%BC-%EB%B0%B0%ED%8F%AC%ED%95%98%EB%8A%94-%ED%8C%80%EC%9D%B4-%EB%90%98%EB%8A%94-%EC%97%AC%EC%A0%95-2-feature-toggle-%ED%99%9C%EC%9A%A9%ED%95%98%EA%B8%B0-b52c4a1810cd))

```python
class ExampleSerializer(serializer.Serializer):

		def validate(self, attr):
				# some logic
				ret = self.existing_func(attr['key1'], attr['key2'])
				# some logic
				return ret

    @feature_toggle_method(key='ExampleView_NEW_COOL_FEATURE', fallback_method=ExampleSerializer.new_func)
    def existing_func(self, arg_1, arg_2):
		    # this will fallback to new_func if toggle is set
        # old logic
        return None
    
    def new_func(self, arg_1, arg_2):
        # new logic
        return None
```

class decorator로 분기할 수도 있다(구현 필요).

```python

# Example usage
@feature_toggle_cls('ExampleFeatureToggle', fallback_class=NewSerializer)
class OldSerializer(serializer.Serializer):
    def __init__(self):
        print("OldSerializer instance created")

class NewSerializer(serializer.Serializer):
    def __init__(self):
        print("NewSerializer instance created")

# Depending on the toggle state, creating an instance of OldSerializer
# will actually create an instance of either OldSerializer or NewSerializer.
def ViewClass(view.APIView):
		serializer_class = OldSerializer
    ....

```

function decorator로 function을 분기한다(구현 필요).

```python

@feature_toggle_func('ExampleFeatureToggle', fallback_function=new_func)
def old_func(arg_1, arg_2):
		# old logic
		return None
		
def new_func(arg_1, arg_2):
		# new logic
		return None
```

django-waffle은 Django ORM migration과 admin을 지원해서, DB의 switch, flag 값을 Django migration으로 관리할 수 있다.

코드 배포 전에 배포 대상 admin에서 객체(flag, switch)를 미리 만들어 두거나, `AFFLE_CREATE_MISSING_SWITCHES`, `WAFFLE_CREATE_MISSING_FLAGS` 설정을 켜서 조회할 때 자동으로 만들게 할 수 있다. 만들어진 flag, switch는 admin에서 관리한다.

![Untitled](../images/feature_flags/Untitled%204.png)

![Untitled](../images/feature_flags/Untitled%205.png)

unittest 예시

```python
from waffle.testutils import override_flag, override_sample

with override_flag('flag_name', active=True):
    # Only 'flag_name' is affected, other flags behave normally.
    assert waffle.flag_is_active(request, 'flag_name')
    
...

@override_sample('sample_name', active=True)
def test_with_sample():
    # Only 'sample_name' is affected, and will always be True. Other
    # samples behave normally.
    assert waffle.sample_is_active('sample_name')
```

### 4. 예외

toggle을 적용하기 어려운 경우가 있다.

- toggle끼리 의존성이 있는 경우
- nested toggles:
    - toggle이 걸린 기능 안에 또 toggle이 있는 경우

이럴 때는 이렇게 풀 수 있다.

1. dependency graph를 문서로 남기고 toggled feature rollout 순서를 정리한다.
2. 서로 호환되도록 예외 처리 코드를 넣는다.
3. 리팩토링해서 feature toggle을 합친다.
4. function decorator나 class decorator로 toggle 분기를 모듈화해서 nested나 dependency를 줄인다.

아예 안 되는 경우도 있다.

- 시스템 구조 변경:
    - 구조가 바뀌거나 toggle로 버전을 바꿀 수 없는 경우, 연동 시스템과의 의존성 등
- binary 파일, json document 파일 형식이 바뀌는 경우
- DB 이전(예 MySQL → Postgres)
- 코드 구조 리팩토링

이럴 때는 major 버전 업데이트로 보고 기존 배포 방법을 쓴다.

### 5. clean-up

toggle을 남겨 두면 코드가 계속 커지고 DB 접근 overhead도 생긴다. 테스트 CI 부담도 무시할 수 없다. 릴리즈 후 검증이 끝나 더 안 쓰는 toggle은 빠른 시일 안에 정리해야 한다.

toggle을 만들 때 생성 시기와 기한을 적어 두고 추적한다. 기한이 지난 toggle은 팀에 알림을 보낸다.

기한이 지난 toggle이 있으면 CI를 실패시켜서 정리를 강제하는 방법도 있다.

### 6. 테스트

toggle을 추가한 기능은 전부 unit test나 수동 테스트를 해야 한다. toggle을 켜기 전에는 멀쩡하던 서버가 켜는 순간 syntax 에러 같은 문제로 다운될 수 있다. dynamic typed language라면 특히 그렇다.

## Endpoint versioning

feature toggle로 기능 버전을 고를 수도 있지만 REST API 구조를 이용하는 방법도 있다.

`/api/v3/ecg-tests/{tid}`처럼 새 endpoint를 추가해서 버전을 관리한다.

아래처럼 minor 버전, hotfix 버전까지 넣어서 최근 추가·수정한 기능을 분리할 수도 있다.

- `/api/v3.0.0/ecg-tests/{tid}`
- `/api/v3.1.0/ecg-tests/{tid}`

버전명을 날짜로 관리하는 방법도 있다.

- `/api/20240322/ecg-tests/{tid}`

view나 serializer를 따로 분리할 때 쓸 만하다.

## 하위호환 schema

라이브 서버에서는 DB schema 버전을 올렸다 내렸다 할 수 없다. 그래서 schema를 하위호환되게 설계해서, toggle을 어느 쪽으로 두든 이전 버전도 똑같이 동작하게 해야 한다.

1. 필드 삭제 지양:
필드를 쓰는 기능(toggle)이 있으면 삭제하지 않는다.
안 쓰게 되면 toggle clean-up을 할 때 같이 지운다.
2. 필드 기본값:
설계할 때 `null=True, default=None`처럼 항상 기본값이 있게 한다.
필드를 수정하면(아래 내용) 평소 꼭 들어오던 필드가 비어서 들어올 때가 있다.
3. 필드 수정 지양:
필드의 constraint나 type은 되도록 바꾸지 않는다. 바꿔야 하면 신규 필드를 만들고, 신규 버전 serializer에 호환을 고려한 getter, setter를 넣는다. 필요하면 수동 migration으로 동기화한다.
예를 들어 type을 바꿀 때(예. str → enum) 이전 버전 로직은 원래대로 저장하고, 신규 버전은 저장할 때 신규 필드에 쓴다. 읽을 때는 신규 필드에 값이 있는지 보고, 없으면 이전 필드 값을 쓰면서 신규 필드로 옮기는 로직이 필요하다. 신규 기능이 검증되면 기존 필드를 신규 필드로 옮기는 migration script를 돌려 데이터를 전부 동기화한다. 이전 toggle을 지울 때 기존 필드와 관련 코드도 같이 지우면 된다.

## PR 리뷰 간소화

지금처럼 release로 PR을 올려 리뷰하는 대신, develop으로 올리는 PR에서 리뷰하고 develop → release, release → main PR은 리뷰 없이 넘기는 방법이다.

GitHub Flow를 따라 release와 main으로 merge할 때 PR과 리뷰를 줄이면 개발자의 관리 부담이 준다.

hotfix처럼 release나 main으로 바로 PR을 올리는 경우는 예외로 리뷰를 거치게 하면 된다.

## 유지관리 비용

feature toggle은 처음 도입할 때 특히 빨리 늘어난다. 가장 단순하게 구현하면 초기 비용은 크지 않지만 유지하는 데 overhead가 든다. 코드에 새 추상화나 조건 분기를 넣어야 하고 테스트 부담도 늘어난다. [Knight Capital Group의 4억 6,000만 달러 실수](https://dougseven.com/2014/04/17/knightmare-a-devops-cautionary-tale/)가 feature toggle을 제대로 관리하지 않았을 때 어떻게 되는지 보여 준다.
(ref: [https://sungjk.github.io/2022/10/15/feature-toggles.html](https://sungjk.github.io/2022/10/15/feature-toggles.html))

## 장점

- 릴리즈 날짜나 FE 배포를 기다리지 않고 Dev, QA, Prod 환경에 언제든 배포할 수 있다. 배포와 릴리즈가 분리된다.
- 배포 순서 때문에 생기는 branch 관리 이슈가 사라진다.
- git 통합 cycle이 짧아진다.
- 장애나 버그가 나면 재배포 없이 바로 이전 버전으로 rollback한다.
- 특정 사용자나 케이스만 골라 Prod에서 테스트할 수 있다.
- 재배포 없이 canary 배포를 할 수 있다.
- A/B 테스트를 할 수 있다.

## 단점

- 신규 기능마다 버전 분기 코드를 넣어야 해서 개발 비용이 늘 수 있다.
- DB schema 하위호환에 비용이 든다.
- 안 쓰는 toggle을 주기적으로 정리해야 한다.
- DB 저장소를 쓰면 cache를 해도 toggle 분기를 확인하는 부하가 있다.
- 구조 변경이나 major 업데이트에는 쓸 수 없다.

## Case Study

### 11번가

[https://11st-tech.github.io/2023/11/07/openfeature/](https://11st-tech.github.io/2023/11/07/openfeature/)

### 당근

[https://medium.com/daangn/매일-배포하는-팀이-되는-여정-2-feature-toggle-활용하기-b52c4a1810cd](https://medium.com/daangn/%EB%A7%A4%EC%9D%BC-%EB%B0%B0%ED%8F%AC%ED%95%98%EB%8A%94-%ED%8C%80%EC%9D%B4-%EB%90%98%EB%8A%94-%EC%97%AC%EC%A0%95-2-feature-toggle-%ED%99%9C%EC%9A%A9%ED%95%98%EA%B8%B0-b52c4a1810cd)

### 배달의민족

[https://techblog.woowahan.com/9935/](https://techblog.woowahan.com/9935/)

### 구글

[https://medium.com/firebase-developers/remote-config-feature-flagging-a-full-walkthrough-9b2f2188bb47](https://medium.com/firebase-developers/remote-config-feature-flagging-a-full-walkthrough-9b2f2188bb47)

### 맘시터

[https://tech.mfort.co.kr/blog/2022-11-24-feature-toggle/](https://tech.mfort.co.kr/blog/2022-11-24-feature-toggle/)

### 그린랩스

[https://green-labs.github.io/feature-flags-1](https://green-labs.github.io/feature-flags-1)
