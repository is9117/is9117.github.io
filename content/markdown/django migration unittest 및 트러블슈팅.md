Title: django migration unittest 및 트러블슈팅
Date: 2025-04-03 16:47
Modified: 2025-04-07 07:32
Tags: backend, database, django, migration, unittest, pytest, pytest-django
Author: 박이삭
Category: backend
Summary: pytest-django로 Django 마이그레이션 스크립트를 검증하는 방법을 정리했다. 스키마·데이터 마이그레이션 테스트 코드와 pytest 설정, 그리고 테스트하면서 만난 에러를 소스까지 따라가 해결한 과정을 적었다.


## Introduction

스키마·데이터 마이그레이션은 서비스 운영에서 빠질 수 없다. 마이그레이션 스크립트가 제대로 동작하는지 검증하려면 테스트 코드가 있어야 한다. 테스트 코드를 써 두면 이런 점이 좋다.

1. **버그 사전 발견**
    - 테스트 케이스를 미리 고민해서 테스트 코드를 쓰면, 라이브 서비스에서야 드러날 버그를 배포 전에 찾아 고칠 수 있다.
2. **재현성 확보 및 외부 종속성 관리**
    - 마이그레이션 스크립트가 외부 함수나 라이브러리에 의존하면, 그쪽이 바뀌어서 생기는 이슈를 테스트로 미리 잡을 수 있다.
    - 라이브 서버에서는 마이그레이션 스크립트가 한 번 배포되면 다시 돌 일이 없다. 하지만 개발 중에 스크립트를 고치거나 커밋이 더 쌓이면 배포 전에 매번 다시 테스트해야 해서 번거롭다. 다른 환경과 라이브 환경의 형상 차이가 커질수록 배포 때 이슈가 날 가능성도 커진다.

## pytest-django

[pytest-django documentation](https://pytest-django.readthedocs.io/en/stable/index.html)

이 글은 Django와 pytest를 쓴다고 가정한다.

### 시나리오

기존 `Person` 모델에 있던 `email` 필드를 새 모델 `Profile`로 분리하고 데이터를 옮긴다.

### 초기 모델 (`0001_initial.py`)

```python
from django.db import migrations, models

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name='Person',
            fields=[
                ('id', models.AutoField(primary_key=True)),
                ('name', models.CharField(max_length=100)),
                ('age', models.IntegerField(default=0)),
                ('email', models.EmailField(max_length=254)),
            ],
        ),
    ]

```

### 새 모델 생성  (`0002_add_profile_model.py`)

```python
from django.db import migrations, models

class Migration(migrations.Migration):

    dependencies = [
        ('person', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Profile',
            fields=[
                ('id', models.AutoField(primary_key=True)),
                ('email', models.EmailField(max_length=254)),
                ('person', models.OneToOneField(on_delete=models.CASCADE, to='your_app.Person')),
            ],
        )
    ]

```

### 데이터 마이그레이션 (`0003_data_migration`.py)

```python
from django.db import migrations, models

def forward_migrate_email(apps, schema_editor):
    Person = apps.get_model('person', 'Person')
    Profile = apps.get_model('person', 'Profile')

    for person in Person.objects.all():
        Profile.objects.create(person=person, email=person.email)

def backward_migrate_email(apps, schema_editor):
    Person = apps.get_model('person', 'Person')
    Profile = apps.get_model('person', 'Profile')

    for profile in Profile.objects.all():
        person = profile.person
        person.email = profile.email
        person.save()

class Migration(migrations.Migration):

    dependencies = [
        ('person', '0002_add_profile_model'),
    ]

    operations = [
        migrations.RunPython(forward_migrate_email, backward_migrate_email),
    ]

```

### 마이그레이션 테스트 코드 (Pytest 사용)

데이터가 손실 없이 옮겨졌는지, rollback하면 원래대로 돌아오는지 확인한다.

```python
import pytest
from django.db import connection
from person.utils import migrate, load_class

@pytest.mark.django_db
def test_profile_migration():
    app_name = 'person'

    # rollback
    migrate(connection, app_name, '0002_remove_person_email_profile')

    PersonOld = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Person')

    # 초기 데이터 생성
    PersonOld.objects.create(name='Alice', age=28, email='alice@example.com')

    # 마이그레이션 실행
    migrate(connection, app_name, '0003_data_migration')

    # 마이그레이션 후 데이터 확인
    ProfileNew = load_class(connection, app_name, '0003_data_migration', app_name, 'Profile')

    # 데이터 이전 확인
    alice_profile = ProfileNew.objects.get(person__name='Alice')
    assert alice_profile.email == 'alice@example.com'

@pytest.mark.django_db
def test_profile_rollback():
    app_name = 'person'

    # 롤백 테스트
    PersonNew = load_class(connection, app_name, '0003_data_migration', app_name, 'Person')
    ProfileNew = load_class(connection, app_name, '0003_data_migration', app_name, 'Profile')

    # 초기 데이터 생성
    person = PersonNew.objects.create(name='Alice', age=28)
    ProfileNew.objects.create(person_id=person.id, email='alice@example.com')

    assert person.email == ''

    # 롤백 후 데이터 확인
    migrate(connection, app_name, '0002_remove_person_email_profile')

    # 데이터 확인
    PersonOld = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Person')
    person = PersonOld.objects.get(name='Alice')
    assert person.email == 'alice@example.com'

```

person/utils.py

```python

from django.db.migrations.executor import MigrationExecutor
from django.db.models import Model

def load_class(connection, app_name, migration_name, model_app_name, model_name) -> Model:
    """
    Params:
      - app_name: ex. proposal, account, ...
      - migration_name: ex: 0096_remove_assessmentversion_after_commission_price_and_more
      - model_app_name: like app_name
      - model_name: Model class name. ex: Assessment, Order
    """
    executor = MigrationExecutor(connection)
    old_state = executor.loader.project_state((app_name, migration_name))

    # Load the old version of the model dynamically
    return old_state.apps.get_model(model_app_name, model_name)

def migrate(connection, app_name=None, migration_name=None):
    """
    Params:
        - app_name: ex. proposal, account, ...
        - migration_name: ex: 0096_remove_assessmentversion_after_commission_price_and_more
    """
    executor = MigrationExecutor(connection)

    if app_name is None and migration_name is None:
        # Migrate to the latest version
        targets = executor.loader.graph.leaf_nodes()
    else:
        targets = [(app_name, migration_name)]

    executor.migrate(targets)

```

### pytest 설정 (pytest.ini)

```ini
[pytest]
DJANGO_SETTINGS_MODULE=test_project.settings
addopts = --reuse-db --disable-warnings --nomigrations
python_files = test*.py
python_functions = test*

```

Django 마이그레이션으로 모델 구조가 바뀔 때 데이터를 옮기고 되돌릴 수 있고, pytest 테스트로 그 과정에서 데이터가 깨지지 않는지 확인한다.

## Troubleshooting

위 테스트 코드는 잘 동작할 것 같지만, 아래 에러가 난다.

`MigrationExecutor` 내

![image.png](../images/pytest_django_migration/image.png)

`MigrationExecutor`의 `self.loader.graph.node_map`이 비어 있어서 나는 에러다.

`node_map`은 `MigrationLoader`의 `load_disk` 함수에서 만들어진다.

(MigrationLoader class 내)

![image.png](../images/pytest_django_migration/image%201.png)

그중 `migrations_module` 함수에서 `settings.MIGRATION_MODULES`에 값이 있는 것처럼 보이는데 `None`을 반환한다. 여기서 문제가 생기는 것으로 보인다.

![image.png](../images/pytest_django_migration/image%202.png)

`settings.MIGRATION_MODULES`를 확인해 보면 `pytest_django`의 fixture가 mocking해 두었다.

![image.png](../images/pytest_django_migration/image%203.png)

![스크린샷 2025-04-03 오후 3.08.08.png](../images/pytest_django_migration/image%208.png)

`pytest_django`에서 `settings.MIGRATION_MODULES`를 mocking하는 코드:

![image.png](../images/pytest_django_migration/image%204.png)

[pytest-django fixtures source code (GitHub)](https://github.com/pytest-dev/pytest-django/blob/main/pytest_django/fixtures.py#L340)

`django_db_use_migrations`가 True가 아닐 때 적용되는 설정이다.

![image.png](../images/pytest_django_migration/image%205.png)

`—-no-migrations`를 쓰면 이렇게 된다.

![image.png](../images/pytest_django_migration/image%206.png)

[Disabling migrations with pytest-django](https://pytest-django.readthedocs.io/en/stable/database.html#disable-migrations)

테스트 때 쓰던 `pytest.ini`를 보니 `—-nomigrations`가 들어 있었다.

![스크린샷 2025-04-03 오후 5.30.11.png](../images/pytest_django_migration/image%209.png)

## Alternatively

로컬에서 테스트할 때마다 `—-migrations` 옵션을 붙이기는 번거로워서 다른 방법을 찾았다.

```python
...
from django.test.utils import override_settings
...

@pytest.mark.django_db
@override_settings(MIGRATION_MODULES={})
def test_profile_rollback():
    app_name = 'person'

    # 롤백 테스트
    PersonNew = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Person')
    ProfileNew = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Profile')

    # 초기 데이터 생성
    person = PersonNew.objects.create(name='Alice', age=28)
    ProfileNew.objects.create(person_id=person.id, email='alice@example.com')

    assert person.email == ''

    # 롤백 후 데이터 확인
    migrate(connection, app_name, '0001_initial')

    # 데이터 확인
    PersonOld = load_class(connection, app_name, '0001_initial', app_name, 'Person')
    person = PersonOld.objects.get(name='Alice')
    assert person.email == 'alice@example.com'

```

`pytest_django`가 `settings.MIGRATION_MODULES`를 mocking하는 부분을 거꾸로 이용한 방법이다.

mocking된 값을 기본값으로 돌려놓으면 원래대로 동작한다.

## Troubleshooting 2

### 새 모델 생성  (`0002_add_profile_model.py`)

```python
# Generated by Django 5.2 on 2025-04-03 09:04

import django.db.models.deletion
from django.db import migrations, models

def forward_migrate_email(apps, schema_editor):
    Person = apps.get_model('person', 'Person')
    Profile = apps.get_model('person', 'Profile')

    for person in Person.objects.all():
        Profile.objects.create(person=person, email=person.email)

def backward_migrate_email(apps, schema_editor):
    Profile = apps.get_model('person', 'Profile')

    for profile in Profile.objects.all():
        person = profile.person
        person.email = profile.email
        person.save()

    Profile.objects.all().delete()

class Migration(migrations.Migration):

    dependencies = [
        ('person', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Profile',
            fields=[
                ('id', models.AutoField(primary_key=True, serialize=False)),
                ('email', models.EmailField(max_length=254)),
                ('person', models.ForeignKey(default=None, null=True, on_delete=django.db.models.deletion.CASCADE, to='person.person')),
            ],
        ),
        migrations.RunPython(forward_migrate_email, backward_migrate_email)
    ]

```

위처럼 RunPython migration 파일 안에 schema migration이 같이 있으면 `pytest_django`는 DDL을 rollback하려고 한다.

그래서 아래 에러가 난다.

![image.png](../images/pytest_django_migration/image%207.png)

에러 메시지:

`django.db.transaction.TransactionManagementError: Executing DDL statements while in a transaction on databases that can't perform a rollback is prohibited.`

MySQL은 DDL을 rollback하지 못한다.

[MySQL rollback limitations](https://dev.mysql.com/doc/refman/8.0/en/cannot-roll-back.html)

### 해결방안

`django_db(transaction=True)`를 쓰면 자동으로 rollback되는 transaction 대신 main transaction에서 테스트한다. 대신 rollback을 schema, data 모두 직접 관리해야 한다.

```python
import pytest
from django.db import connection
from person.utils import migrate, load_class
from django.test.utils import override_settings

# migration teardown
@pytest.fixture(autouse=True)
def migration_teardown():
    # Ensure that the database is rolled back after each test
    yield
    migrate(connection)

@pytest.mark.django_db(transaction=True)
@override_settings(MIGRATION_MODULES={})
def test_profile_migration(migration_teardown):
    app_name = 'person'

    # rollback
    migrate(connection, app_name, '0001_initial')

    PersonOld = load_class(connection, app_name, '0001_initial', app_name, 'Person')

    # 초기 데이터 생성
    PersonOld.objects.create(name='Alice', age=28, email='alice@example.com')

    # 마이그레이션 실행
    migrate(connection, app_name, '0002_remove_person_email_profile')

    # 마이그레이션 후 데이터 확인
    ProfileNew = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Profile')

    # 데이터 이전 확인
    alice_profile = ProfileNew.objects.get(person__name='Alice')
    assert alice_profile.email == 'alice@example.com'

    # 테스트 데이터 정리
    alice_profile.person.delete()
    alice_profile.delete()

@pytest.mark.django_db(transaction=True)
@override_settings(MIGRATION_MODULES={})
def test_profile_rollback(migration_teardown):
    app_name = 'person'

    # 롤백 테스트
    PersonNew = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Person')
    ProfileNew = load_class(connection, app_name, '0002_remove_person_email_profile', app_name, 'Profile')

    # 초기 데이터 생성
    person = PersonNew.objects.create(name='Alice', age=28)
    ProfileNew.objects.create(person_id=person.id, email='alice@example.com')

    assert person.email == ''

    # 롤백 후 데이터 확인
    migrate(connection, app_name, '0001_initial')

    # 데이터 확인
    PersonOld = load_class(connection, app_name, '0001_initial', app_name, 'Person')
    person = PersonOld.objects.get(name='Alice')
    assert person.email == 'alice@example.com'

    # 테스트 데이터 정리
    migrate(connection)
    PersonNew.objects.get(name='Alice').delete()

```

[Testing transactions with pytest-django](https://pytest-django.readthedocs.io/en/latest/database.html#testing-transactions)

[pytest-django helper markers](https://pytest-django.readthedocs.io/en/latest/helpers.html#pytest.mark.django_db)


### 해결방안 2

아니면 아래처럼 RunPython과 schema migration을 파일로 나누는 방법이 있다.

```python

# 0002_add_profile_model.py
import django.db.models.deletion
from django.db import migrations, models

class Migration(migrations.Migration):

    dependencies = [
        ('person', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Profile',
            fields=[
                ('id', models.AutoField(primary_key=True, serialize=False)),
                ('email', models.EmailField(max_length=254)),
                ('person', models.ForeignKey(default=None, null=True, on_delete=django.db.models.deletion.CASCADE, to='person.person')),
            ],
        )
    ]

---

# 0003_profile_migration.py
from django.db import migrations

def forward_migrate_email(apps, schema_editor):
    Person = apps.get_model('person', 'Person')
    Profile = apps.get_model('person', 'Profile')

    for person in Person.objects.all():
        Profile.objects.create(person=person, email=person.email)

def backward_migrate_email(apps, schema_editor):
    Profile = apps.get_model('person', 'Profile')

    for profile in Profile.objects.all():
        person = profile.person
        person.email = profile.email
        person.save()

    Profile.objects.all().delete()

class Migration(migrations.Migration):

    dependencies = [
        ('person', '0002_add_profile_model'),
    ]

    operations = [
        migrations.RunPython(forward_migrate_email, backward_migrate_email)
    ]

```