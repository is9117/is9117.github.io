Title: Model Context Protocol(MCP) 소개: 개념, 기술 구조와 활용 사례
Date: 2025-03-24 14:47
Modified: 2025-03-24 15:01
Tags: backend, llm
Author: 박이삭
Category: ai
Summary: Anthropic이 공개한 MCP가 AI 앱과 데이터 소스 사이의 M×N 통합 문제를 어떻게 푸는지, 프로토콜의 primitive와 컨텍스트 표현 방식, 날씨 정보를 가져오는 JSON-RPC 요청/응답 예시, 최근 주목받는 이유와 활용 사례를 정리했다.


2024년 11월 말 Anthropic이 MCP(Model Context Protocol)를 오픈소스로 공개했다. 처음에는 조용했는데, 점차 개발자 커뮤니티와 소셜 미디어에서 화제가 됐다. AI 모델이 질문에 답하는 데서 그치지 않고, 업무에 필요한 외부 데이터에 직접 붙어서 일할 수 있게 됐다. MCP의 개념과 등장 배경, 구조와 동작 방식, 활용 사례, 최근 주목받는 이유 순서로 정리해 둔다.

## MCP란 무엇이며 왜 등장했나?

MCP는 LLM이 외부 데이터 소스와 도구에 표준화된 방식으로 연결되도록 만든 개방형 프로토콜이다. 흔히 AI용 USB-C 포트에 비유한다. 기기 여러 개를 포트 하나로 연결하듯, 서로 다른 AI 모델과 데이터 소스를 인터페이스 하나로 연결한다. 아래 그림이 이 범용 커넥터 역할을 보여준다.

![image.png](../images/MCP/image.png)

*MCP를 USB-C 허브에 비유한 아키텍처 개념도. 오른쪽 위의 Claude 같은 MCP host(AI 앱)가 MCP client로 왼쪽 아래의 Slack, Gmail, 파일 시스템 같은 MCP server(데이터 소스 서비스)에 연결해 컨텍스트를 주고받는다.*

### 등장 배경: 단절된 정보와 M×N 문제

AI 모델은 능력이 좋아도 필요한 데이터에 직접 접근하기 어려웠다. 데이터 소스가 새로 생길 때마다 커넥터를 따로 만들어야 했고, 벤더와 애플리케이션마다 통합 방식이 제각각이라 호환성과 확장성이 떨어졌다. AI 애플리케이션 M개와 데이터 소스·도구 N개를 모두 연결하려면 M×N에 비례하는 통합 작업이 든다. 개발 도구 분야에서 말하던 M×N 문제와 같은 상황이다. 어떤 AI 앱은 특정 데이터베이스와는 잘 붙지만 다른 데이터에는 약하고, 앱마다 비슷한 기능을 서로 호환되지 않게 따로 구현하는 식으로 생태계가 파편화되고 있었다.

MCP는 이 문제를 풀려고 나왔다. LSP(Language Server Protocol)가 에디터와 프로그래밍 언어의 통합을 표준화로 풀었던 것처럼, MCP는 AI 애플리케이션과 외부 도구의 연결을 표준화해서 M×N 문제를 M+N 문제로 줄인다. AI 애플리케이션은 MCP 하나만 구현하면 되고, 도구와 데이터 소스는 MCP server로 구현되면 된다. Anthropic은 발표에서 MCP의 목표를 "단절된 정보 섬을 연결하고, 개별 통합에 들이던 노력을 하나의 프로토콜로 대체한다"라고 설명한다.

### MCP의 정의와 목적

MCP는 AI 모델과 외부 세계를 잇는 범용 연결 프로토콜이다. 챗봇이나 코딩 도우미 같은 AI 모델이 이 프로토콜로 파일 시스템, 데이터베이스, API, 사내 문서, 업무 툴의 데이터에 안전하게 접근하고 상호작용한다. 전에도 API 호출이나 플러그인으로 비슷한 통합을 했지만, MCP는 이를 더 표준적이고 유연하게 추상화했다.

"지금 뉴욕 날씨 알려줘"라는 질문을 받으면, 예전에는 AI가 학습된 지식만으로 답하거나 개발자가 날씨 API를 호출하도록 미리 프로그래밍해 둬야 했다. MCP를 쓰면 AI가 외부 날씨 서비스에 실시간으로 질의해서 최신 정보로 답한다. "이 대화를 내 구글 드라이브에 저장해줘"처럼 AI가 외부 프로그램을 실행하거나 파일을 불러오는 양방향 작업도 같은 표준으로 처리한다.

---

## MCP의 기술 구조와 동작 방식

MCP는 client-server 아키텍처를 따른다. 구성 요소는 셋이다.

- **Host**: MCP를 쓰는 AI 애플리케이션이다. Claude Desktop이나 IDE의 AI 비서가 host다. AI 모델과 사용자 인터페이스를 포함하고, 외부 MCP server와 연결해 데이터를 주고받는다.
- **Client**: host 안에서 도는 MCP 프로토콜 client다. host와 MCP server 하나 사이의 1:1 연결을 맡는다. host는 server 여러 개에 붙을 수 있으니 server마다 client 인스턴스가 하나씩 생긴다.
- **Server**: 외부 데이터 소스나 기능을 노출한다. 파일 시스템 접근, 데이터베이스 조회, Slack 같은 서비스 연결, 커스텀 비즈니스 로직 실행용 server를 만들 수 있다. 각 server는 표준 MCP 인터페이스로 자기 데이터와 기능(capabilities)을 내놓는다.

![image2.png](../images/MCP/image2.png)

host(예: Claude AI)는 MCP client로 server 하나 이상에 연결하고, 각 server는 자기 데이터와 도구를 AI 모델이 쓸 수 있게 내준다. 메시지는 JSON-RPC 2.0으로 인코딩하고, client와 server 사이 전송에는 stdin/stdout이나 HTTP(S)(SSE 방식)를 쓴다. LSP가 에디터와 language server 사이에서 JSON-RPC로 통신하는 것과 비슷하다.

### MCP 프로토콜의 primitive 개념

MCP는 기능을 몇 가지 primitive로 나눈다. server 쪽에 셋, client 쪽에 둘이다.

- **Prompt**: server가 AI 모델에 줄 prompt 템플릿이나 지침을 제공한다. 코드 리뷰 봇이라면 "이 프로젝트의 코딩 컨벤션을 설명하고 코드에 적용하라" 같은 템플릿을 MCP server가 prompt로 줄 수 있다. prompt는 AI에 주입되는 맥락이 되고, 잘 설계한 prompt는 API를 미리 정의해 두는 것과 비슷한 역할을 한다.
- **Resource**: AI 모델이 참고할 정적·동적 데이터다. 파일 내용, 데이터베이스 레코드, 문서, 이미지, 로그를 형식에 관계없이 resource로 노출할 수 있다. 읽기 전용이고, 모델의 prompt 맥락에 들어갈 수 있는 자료를 말한다. "매뉴얼 PDF 내용"이나 "최근 고객 문의 로그"를 resource로 주면 모델이 답변할 때 근거 자료로 쓴다.
- **Tool**: AI 모델이 호출할 수 있는 실행 함수나 액션이다. 모델이 텍스트로 답하는 것 말고 외부 연산도 할 수 있는 인터페이스로, 계산기, 웹 검색, DB 질의, 이메일 전송 같은 기능을 MCP tool로 구현한다. LLM은 tool로 자기가 직접 못 하는 작업을 외부 시스템에 맡기고 결과를 받는다.
- **Root**: (client 쪽) server가 접근할 수 있는 파일 시스템 같은 자원의 root 경로다. host 애플리케이션이 `/project` 폴더를 root로 공유하면, server는 그 아래 파일을 resource로 노출한다. client(host) 쪽 자원의 entry point를 server에 알려주는 개념이다.
- **Sampling**: (client 쪽) 거꾸로 server가 client의 LLM에 prompt를 보내 답을 받아오는 작업이다. MCP server 쪽에서 LLM 응답 생성이 더 필요할 때 client에 요청을 보낸다. 이걸 쓰면 agent가 작업 중에 모델에게 다시 질문을 던져 추론을 이어가는 (이른바 self-ask) 동작도 할 수 있다. 다만 Anthropic은 sampling을 남용하면 모델이 스스로 루프에 빠질 수 있으니, 사람 승인을 거치게 하는 식의 안전장치를 두라고 권고한다.

server는 prompt, resource, tool 세 가지를 제공하고, client(host)는 root와 sampling을 제공한다. 모두 결국 LLM의 context window를 채우고, 의도에 따라 나뉜다. 단순 참고 자료면 resource, API 호출이면 tool이다.

### 컨텍스트 데이터의 표현과 참조 방식

MCP에서 오가는 데이터는 JSON-RPC 메시지에 담긴다. server가 resource 목록을 보낼 때도, client가 tool 호출을 요청할 때도 JSON 요청/응답이 오간다. 메시지마다 `"jsonrpc": "2.0"`, 메소드 이름(`"method"`), 파라미터(`"params"`)가 들어가고, 응답이면 결과나 에러가 들어간다.

resource는 MCP에서 컨텍스트 데이터를 다루는 기본 단위이고, 각 resource는 고유한 URI로 식별한다. 파일 resource는 `file://` 스킴으로 경로를 표시하고, 데이터베이스 항목은 `postgres://`나 `db://` 같은 커스텀 스킴을 쓸 수 있다. URI는 자원의 위치나 종류를 나타내고, 실제 내용은 텍스트나 바이너리(blob)로 온다. client(host 애플리케이션)는 resource URI 목록을 보고 어떤 것을 모델의 맥락에 넣을지 고르거나 자동으로 고른다. Claude Desktop에서는 사용자가 UI에서 resource를 골라야 모델이 그 내용을 읽는다. 앞으로 일부 client는 휴리스틱이나 AI 판단으로 resource를 자동 선택하게 할 수도 있다고 한다. resource 사용을 client 앱이 제어하니, 모델이 어떤 자료를 참고하는지 투명하게 관리된다.

tool의 실행 결과는 전달 방식이 따로 있다. tool은 함수 호출이니 반환값이 있다. MCP server는 이걸 모델 답변에 바로 섞지 않고 `content` 필드에 담아 모델에게만 전달되는 숨겨진 응답으로 보낸다. `get_weather` tool을 호출한 결과(현재 날씨 JSON)는 사용자에게 바로 보이지 않고, 모델만 참고하도록 `audience: ["assistant"]` annotation과 함께 컨텍스트로 들어간다. 모델은 이 정보로 최종 답변을 만든다. 사용자에게는 자연어 답변만 보이고, MCP로 주고받은 데이터는 내부에서만 쓰인다.

### 요청/응답 예시: 날씨 정보를 가져오는 MCP 활용

AI 비서가 "현재 뉴욕의 날씨가 어떤지 알려줘"라는 질문을 받았다고 하자. 이 비서는 날씨 API에 접근하는 MCP server와 연결돼 있고, 그 server에는 `get_weather`라는 tool이 있다. 아래는 MCP client(host)와 MCP server 사이에 오가는 JSON-RPC 메시지다.

```json
// (1) 클라이언트 → 서버 : 사용 가능한 도구 목록 요청
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/list",
  "params": {}
}

// (서버 → 클라이언트 응답) : 사용 가능한 도구 목록
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "tools": [
      {
        "name": "get_weather",
        "description": "Returns current weather conditions for the specified location.",
        "inputSchema": {
          "type": "object",
          "properties": {
            "latitude": { "type": "number" },
            "longitude": { "type": "number" }
          },
          "required": ["latitude", "longitude"]
        }
      }
      //...다른 툴들 목록...
    ]
  }
}

// (2) 클라이언트 → 서버 : 사용자가 get_weather 도구 사용을 승인하면, 해당 툴 호출 요청
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "get_weather",
    "arguments": {
      "latitude": 40.7128,
      "longitude": -74.0060
    }
  }
}

// (서버 → 클라이언트 응답) : get_weather 실행 결과 (모델에게 전달될 content)
{
  "jsonrpc": "2.0",
  "id": 2,
  "content": [
    {
      "type": "text",
      "text": "{\"temperature\": 12, \"conditions\": \"cloudy\", \"humidity\": 85}",
      "annotations": {
        "audience": ["assistant"]
      }
    }
  ]
}
```

client가 먼저 `tools/list`를 호출해 server의 tool 목록을 받는다. 여기서는 `get_weather`가 있고, 필요한 입력(latitude, longitude)이 스키마로 적혀 있다. AI 모델이 이 tool을 쓰려고 하면 사용자 승인("사용해도 될까요?")을 거쳐 `tools/call` 요청을 server에 보낸다. server는 내부에서 실제 날씨 API를 호출하고, 결과(기온 12도, 흐림)를 `content`로 client에 돌려준다. 이 `content`는 모델만 볼 수 있는 컨텍스트로 전달되고, AI 모델은 이를 참고해 "현재 뉴욕은 기온 12도에 흐린 날씨이며, 습도는 85%입니다"처럼 답한다. 사용자는 AI가 외부 정보를 썼다는 걸 모를 수도 있다. Anthropic도 Python으로 MCP server를 간단히 구현해 날씨 정보를 가져오는 quickstart 데모를 보여준다.

---

## 실제 및 잠재적인 활용 사례

MCP로 AI가 쓸 수 있는 맥락이 넓어지면서 활용할 곳도 많아진다. 지금 쓰이고 있거나 앞으로 기대되는 것을 몇 가지 꼽으면 이렇다.

- **IDE 코딩 비서와 개발 도구 통합**: 여러 개발 도구 회사가 MCP를 채택하고 있다. Sourcegraph Cody, Replit, Zed 에디터는 MCP로 프로젝트 코드, git 이력, 문서 같은 개발 맥락을 AI에 넘긴다. AI 코딩 비서는 MCP server로 저장소의 관련 코드를 검색하고, 에러 로그를 읽고, CI 결과를 가져와 참고하면서 코드를 만들고 문제를 푼다. 개발자가 문서를 일일이 찾지 않아도 AI가 지금 편집 중인 코드와 관련된 정보를 찾아온다.
- **엔터프라이즈 데이터 접근과 업무 자동화**: 사내 지식 저장소, 업무 도구, 협업 툴에 AI를 붙이는 데 MCP를 쓸 수 있다. Anthropic은 Google Drive, Slack, GitHub, Git, Postgres용 MCP server 예시를 공개했다. 이걸 응용하면 사내 문서 요약, Slack 대화 모니터링과 요약, 고객 티켓 분류 같은 작업을 AI agent에게 맡길 수 있다. "우리 팀 Slack 채널에서 지난주 중요한 이슈 요약해줘"라고 하면 AI가 Slack MCP server로 채널 메시지를 읽어 요약하고, "이 보고서를 내 드라이브에 저장해줘"라고 하면 Drive MCP server로 파일을 올린다. 읽기와 쓰기가 둘 다 되니 반복 업무를 AI에게 넘길 수 있다.
- **agent 협업과 다중 모델 컨텍스트 공유**: MCP로 agent 여러 개가 협업하는 시스템을 만들 수도 있다. 데이터 분석 agent와 리포트 작성 agent가 있다고 하자. 분석 agent가 결과를 MCP resource로 올려두면 리포트 agent가 그 resource를 읽어 보고서를 쓴다. Anthropic Claude와 다른 오픈소스 LLM처럼 모델이 달라도, 한 번 설정한 컨텍스트를 여러 모델이 같이 쓸 수 있다. 전에는 모델마다 정보를 따로 주입해야 했다. `resources/subscribe`로 변경을 감지하면 한 모델이 갱신한 정보를 다른 모델이 바로 받아 같은 최신 정보를 유지할 수도 있다. 협업 agent나 멀티모달 AI 시스템에서 쓸모가 있고, 연구와 실험이 더 이어질 부분이다.
- **그 밖의 맞춤 확장**: 표준만 따르면 AI 쪽이든 데이터 쪽이든 누구나 자기 MCP server나 client를 구현해 연결할 수 있다. IoT·엣지 디바이스의 센서 데이터를 MCP로 연결해 AI가 실시간으로 제어하게 하거나, 게임 엔진 내부 상태를 MCP로 노출해 AI NPC가 참고하게 할 수도 있다. 오픈소스로 공개된 참조 구현과 SDK(Python, TypeScript 등)를 쓰면 코드 몇 줄로 간단한 MCP server를 만들 수 있고, LLM에게 MCP server 코드를 짜게 해서 빠르게 고쳐 쓰기도 한다. 진입장벽이 낮아서 커뮤니티에서도 MCP 프로젝트가 많이 나오고 있다.

### MCP가 최근 주목받는 이유

MCP가 하필 최근에 주목받는 데는 몇 가지 배경이 있다.

- **Anthropic의 공개와 Claude 통합**: 가장 직접적인 계기는 Anthropic의 공식 발표와 오픈소스화다. 2024년 말 Claude 3 모델 패밀리를 발표한 Anthropic은 곧이어 MCP를 공개하고 Claude Desktop 앱에 MCP client를 넣었다. 사용자는 Claude Desktop에서 코딩 없이 설정만으로 MCP server에 연결해 쓸 수 있게 됐다. 앞의 날씨 예시도 Claude Desktop과 간단한 Python MCP server로 금방 만들 수 있다. Anthropic은 Claude 3.5 Sonnet으로 MCP server를 빠르게 구현할 수 있다며, Google Drive, Slack 같은 레퍼런스 MCP server를 직접 작성해 공개하기도 했다. Block, Apollo 같은 초기 도입 사례도 나왔다. Claude와 개방형 MCP가 같이 나오면서 누구나 쉽게 실험해 볼 수 있게 됐고, 관심이 빠르게 늘었다.
- **기존 접근법의 한계 극복**: OpenAI의 function calling이나 ChatGPT 플러그인은 특정 모델에 묶이고 포맷도 제각각이다. MCP는 특정 벤더에 묶이지 않은 오픈 표준이라 Claude 말고 다른 모델이나 애플리케이션도 채택할 수 있고, 한 번 만든 MCP server를 여러 곳에서 재사용한다. API 키 발급이나 프롬프트 엔지니어링처럼 개발자만 하던 설정을 줄이고, 일반 사용자가 "이 파일 읽어봐"라고 말하면 실제 연결은 MCP와 AI가 알아서 처리하게 할 수도 있다. 예전에는 엑셀 데이터를 AI에 쓰려면 매크로나 API로 코딩해야 했는데, "엑셀 파일 내용을 요약해줘"라고 하면 AI가 MCP로 데이터를 가져와 처리하는 데모도 공유되고 있다.
- **agent·멀티턴 AI 흐름과의 접목**: 2023년 이후 AI 비서는 한 번 답하고 끝나는 데서 연속 대화와 작업(멀티턴), 자동화 agent로 옮겨 가고 있다. 이메일을 써서 보내거나 일정을 조율하는 일을 챗봇에게 맡기는 시나리오가 현실이 되면서, AI가 맥락을 유지하고 필요한 액션을 실행하는 능력이 중요해졌다. MCP는 컨텍스트 공유와 tool 사용을 하나의 표준 프레임워크로 묶는다. 멀티턴 시나리오에서 AI가 이전 턴에서 얻은 정보를 다음 턴에 이어 쓰고, 외부 도구도 자연스럽게 이어서 쓴다. 첫 대화에서 웹에서 정보를 찾고, 두 번째에서 그 결과를 요약하고, 세 번째에서 보고서로 정리해 드라이브에 저장하는 흐름을 MCP 기반 agent로 구현할 수 있다.
- **커뮤니티와 생태계의 성장**: MCP가 오픈소스라는 점도 생태계를 키우고 있다. 누구나 MCP에 기여하거나 자기 서비스에 맞게 고칠 수 있어서, 한두 기업에 기대지 않고 여러 아이디어가 빠르게 시도된다. GitHub에는 벌써 커뮤니티가 만든 MCP server(Notion 연동, Jira 연동 등)가 올라와 있고, 개발 블로그와 유튜브에도 MCP 튜토리얼과 후기가 많다. 오픈 표준의 네트워크 효과가 붙으면 MCP가 업계 표준으로 자리 잡을 가능성도 커진다.

### 마치며: MCP가 가져올 변화

MCP는 LLM 시대의 데이터·도구 통합 표준이다. 개발자는 API 연동을 하나하나 붙이지 않고 AI 기능을 넓힐 수 있고, 사용자는 더 많은 일을 맡길 수 있는 AI 비서를 쓰게 된다. 아직 초기라 보안, 권한 관리, 표준의 성숙도 같은 과제가 남아 있다.

LSP가 에디터와 언어 사이의 통합을 표준화했던 것처럼, MCP는 AI와 데이터·도구 사이의 연결을 표준화하려 한다.

---

참고 자료: Anthropic 공식 블로그의 [MCP 발표 글](https://www.anthropic.com/news/model-context-protocol), [MCP 공식 사이트](https://modelcontextprotocol.io), InfoQ 뉴스. 구현 가이드는 위키독스 [MCP 실무 가이드](https://wikidocs.net/268601)에 자세히 정리돼 있다.
