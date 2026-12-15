Title: DRF에서 OpenAPI(a.k.a Swagger) 3.0 활용 API 문서화
Date: 2023-12-06 21:21
Modified: 2024-12-16 16:27
Category: api
Tags: api, backend, python, django, document
Author: Isaac Park
Summary: DRF 코드에서 OpenAPI 3.0 schema를 자동 생성해 API 문서를 관리하자는 제안 메모다. 자동 생성되는 정보, extension으로 schema를 보강하는 법, drf-spectacular와 3rd party 문서 UI를 정리했다.



### 개요

OpenAPI 3.0(a.k.a. swagger)을 써서 API 문서 작업을 조금 덜 귀찮게 만들자는 제안이다.

처음 셋업하고 learning curve만 넘기면 이런 점이 좋아진다.

1. DRF 코드로 schema가 자동 생성된다.
    1. 추가·수정한 코드가 문서에 바로 반영되니 같은 작업을 두 번 안 한다.
    2. 문서 업데이트를 빼먹어서 생기는 이슈가 줄어든다.
2. 형상관리가 된다.
git으로 문서를 관리하니 누가, 언제, 어디까지 고쳤는지 기록이 남는다.
3. 무료다.
Postman에 나가던 비용을 아낄 수 있다.

### 기본

keypoints

1. swagger 라이브러리가 DRF model, serializer, view, auth, url, pagination 같은 코드를 읽어 OpenAPI 3.0 형식의 schema(json or yaml 파일)를 만든다.
2. swagger client에 schema 파일을 로드하면 웹 UI로 API 문서를 볼 수 있다.

![swagger 예시](../images/openapi/Untitled.png)

swagger 예시

request/response 형식은 model이나 serializer의 필드를 보고 자동으로 만들어진다. 들어가는 정보는 이렇다.

1. type
2. read only, write only
3. required
4. constraint(nullable, max value, regex, etc.)
5. description(help_text)
6. …

![response example](../images/openapi/Untitled%201.png)

response example

request parameter도 url pattern을 보고 자동으로 만들어지고, 필요하면 직접 추가할 수도 있다. parameter 종류는 네 가지다.

1. cookie
2. path
3. query
4. header

![GET example](../images/openapi/Untitled%202.png)

GET example

### Extension

자동 생성된 schema가 부정확하거나 내용을 더 넣고 싶으면 extension으로 보강한다. request나 response example도 추가할 수 있다.

![Untitled](../images/openapi/Untitled%203.png)

```jsx
STAFF_POST_EXAMPLES = [
   OpenApiExample('관리자 생성', 
                  {
                     "username": "test_admin",
                     "email": "admin@example.com",
                     "password": "password",
                     "groups" : [],
                     "user_permissions" : [],
                     "name": "admin",
                     "is_staff": True,
                     "is_superuser": True,
                     "katalk_id": "",
                     "phone_num": "",
                     "description": ""},
                  request_only=True),
   OpenApiExample('OV 계정 생성', 
                  {
                     "username": "test_staff",
                     "email": "test_staff@onvacation.life",
                     "password": "password",
                     "groups" : [globals.GROUP_OV],
                     "user_permissions" : [globals.PERMISSION_EDIT],
                     "name": "홍길동",
                     "is_staff": True,
                     "is_superuser": False,
                     "katalk_id": "",
                     "phone_num": "",
                     "description": ""},
                  request_only=True),
   OpenApiExample('파트너 계정 생성', 
                  {
                     "username": "test_staff",
                     "email": "test_staff@tourcompany.com",
                     "password": "password",
                     "groups" : [globals.GROUP_PARTNER],
                     "user_permissions" : [],
                     "name": "홍길동",
                     "is_staff": True,
                     "is_superuser": False,
                     "katalk_id": "",
                     "phone_num": "",
                     "description": ""},
                  request_only=True),
]

@extend_schema_view(post=extend_schema(
                            description=STAFF_POST_DESCRIPTION,
                            examples=STAFF_POST_EXAMPLES))
class StaffListCreateView(generics.ListCreateAPIView):
		...
```

serializer method field처럼 type이 없는 필드는 decorator로 type을 적어 준다.

```jsx
@extend_schema_field(field={'type': 'boolean'})
def get_kakao_linked(self, obj):
    if not hasattr(obj, 'client_profile'):
        return False
    return bool(obj.client_profile.kakao_id)
```

좀 더 복잡한 케이스:

아래는 serializer `to_representation` 메소드에서 만들어져 schema에서 빠진 필드를 추가하는 예제다.

```jsx
class Fix13(OpenApiSerializerExtension):
    target_class = AirlineCardSerializer
    def map_serializer(self, auto_schema, direction):
        class Fixed(self.target_class):
            subtype = serializers.ChoiceField(choices=globals.CARD_TYPE_AIRLINE_SUBTYPE_CHOICES, required=False)
            via_direction = serializers.ChoiceField(choices=globals.AIRLINE_CARD_VIA_DIRECTION_CHOICES, required=False)
        return auto_schema._map_serializer(Fixed, direction)
```

### API Client

Postman처럼 API를 호출해 볼 수 있는 client도 있다.

![Untitled](../images/openapi/Untitled%204.png)

### Library

Python, Django, django-rest-framework용 swagger 라이브러리는 몇 개 있는데, 지금도 유지보수되고 있고 가장 많이 쓰는 것은 `drf-spectacular`다.

![Untitled](../images/openapi/Untitled%205.png)

### 3rd party UI

기본으로 딸려 오는 swagger-ui 말고도, schema 파일만 연동하면 웹 문서를 만들어 주는 SaaS가 있다. CI 툴과 연동하면 문서 배포도 자동화할 수 있다. 이런 SaaS는 검색 같은 편의 기능이 있고 UI도 괜찮다.

**readme**

link: [https://readme.com/documentation](https://readme.com/documentation)

**stoplight**

link: [https://stoplight.io/drive-api-results](https://stoplight.io/drive-api-results)

**Document360**

**SwaggerHub**

**Redocly**

…

ref: [https://document360.com/blog/api-documentation-tools/](https://document360.com/blog/api-documentation-tools/)
