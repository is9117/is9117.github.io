Title: 맥북 화면 잠금 + 원격 제어: Claude Code 무인 실행 가이드
Date: 2026-03-09 19:00
Modified: 2026-03-10 11:39
Category: agent
Tags: ai, tools, macbook
Author: Isaac Park
Summary: 화면을 잠그고 자리를 비우면 MacBook이 슬립에 들어가 Claude Code도 멈췄다. caffeinate와 SessionStart hook으로 슬립을 막고, Remote Control로 스마트폰에서 세션을 보고 승인하는 구성을 정리했다.

---

자리를 비웠다 돌아와 보면 Claude Code가 그동안 아무것도 안 하고 멈춰 있는 일이 반복됐다. 보안 때문에 MacBook 화면은 잠가 두는데, 화면이 잠긴 사이에도 Claude Code는 계속 돌았으면 했다. 진행 상황은 스마트폰으로 보고, 필요하면 방향도 잡아 주고 싶었다.

그걸 해결한 과정을 적는다.

---

## 0. 문제 정의

상황은 이렇다.

* MacBook 화면을 잠그면 시스템이 유휴 상태로 판단하고 슬립에 들어간다.
* 슬립에 들어가면 Claude Code도 멈춘다.
* 그래서 자리를 비운 사이 Claude가 아무것도 하지 않았다는 걸 돌아와서야 안다.
* 화면 잠금을 풀지 않고 스마트폰으로 Claude에게 지시하거나 권한을 승인하고 싶다.
* Claude Code 세션이 여러 개 동시에 떠 있을 수도 있다.

해결 방향은 세 가지다.

1. `caffeinate`로 MacBook 슬립을 막는다
2. wrapper 스크립트와 `SessionStart` hook으로 caffeinate 생명주기를 관리한다
3. Claude Code Remote Control로 스마트폰에서 세션에 접속한다

---

## 1. MacBook 슬립 방지: caffeinate

### 1.1 caffeinate란?

`caffeinate`는 macOS에 기본으로 들어 있는 커맨드라인 도구다. 이름 그대로 카페인을 먹여 잠들지 못하게 한다.

```bash
man caffeinate
```

![image_01.png](../images/claude_code_rc/image_01.png)

주요 플래그는 이렇다.

* `-i`: idle sleep을 막는다. 시스템이 쓰이지 않는다고 판단해도 슬립하지 않는다.
* `-d`: 디스플레이 슬립을 막는다.
* `-s`: 시스템 슬립을 막는다. 전원이 연결돼 있을 때만 먹힌다.
* `-t <초>`: 지정한 시간이 지나면 스스로 종료한다.

화면은 잠기고 프로세스는 계속 돌아야 하니 `-i`가 맞다. 화면 잠금과 시스템 슬립은 별개다. `-i`는 화면 잠금은 그대로 두고 슬립만 막는다.

### 1.2 단순 사용법

```bash
# 슬립 방지 시작 (Ctrl+C로 종료)
caffeinate -i

# 백그라운드 실행
caffeinate -i &

# PID 확인
echo $!
```

그런데 이러면 Claude Code를 켜고 끌 때마다 caffeinate도 손으로 챙겨야 한다. 자동화가 필요하다.

---

## 2. 자동화: 래퍼 스크립트와 SessionStart 훅

caffeinate를 자동으로 켜고 끄려고 레이어 두 개를 둔다.

* **wrapper 스크립트**: Claude Code 실행 전후의 생명주기를 맡는다.
* **SessionStart hook**: 세션 재개, `/clear`, compaction 뒤에 caffeinate가 죽어 있을 때를 대비한 안전망이다.

두 레이어 모두 PID 파일(`/tmp/claude_caffeinate.pid`)로 중복 실행을 막는다.

### 2.1 SessionStart hook 스크립트

`~/.claude/hooks/caffeinate-start.sh`를 만든다.

```bash
#!/bin/bash

# PID 파일이 존재하고, 해당 프로세스가 실제로 caffeinate인지 확인
if [ -f /tmp/claude_caffeinate.pid ]; then
  existing_pid=$(cat /tmp/claude_caffeinate.pid)
  if ps -p "$existing_pid" -o args= 2>/dev/null | grep -q "caffeinate"; then
    echo "☕ caffeinate already running (PID $existing_pid), skipping"
    exit 0
  fi
fi

# 새로 caffeinate 시작
nohup caffeinate -i > /dev/null 2>&1 &
echo $! > /tmp/claude_caffeinate.pid
echo "☕ caffeinate started (PID $!)"
```

실행 권한을 준다.

```bash
chmod +x ~/.claude/hooks/caffeinate-start.sh
```

### 2.2 hook 등록

`~/.claude/settings.json`에 hook을 등록한다.

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "~/.claude/hooks/caffeinate-start.sh"
          }
        ]
      }
    ]
  }
}
```

`SessionStart`는 `startup`, `resume`, `/clear`, `compact` 이후에 모두 발생한다. 그래서 어떤 경우든 caffeinate가 살아 있지 않으면 새로 띄운다.

### 2.3 wrapper 스크립트

`~/claude-launch.sh`를 만든다. wrapper 스크립트는 실행 전과 종료 후를 처리한다.

실행 전에는 PID 파일이 없거나 프로세스가 죽어 있으면 caffeinate를 새로 띄운다. 이미 돌고 있으면 다른 Claude Code 세션이 caffeinate를 관리하는 중이니 건너뛴다.

종료 후에는 다른 Claude Code 세션이 아직 돌고 있으면 caffeinate를 그대로 둔다. 마지막 세션이 끝났을 때만 PID 파일을 읽어 caffeinate를 끄고 파일을 지운다.

```bash
#!/bin/bash

# ── 실행 전: caffeinate 상태 확인 및 시작 ──────────────────────────────

if [ -f /tmp/claude_caffeinate.pid ]; then
  existing_pid=$(cat /tmp/claude_caffeinate.pid)
  if ps -p "$existing_pid" -o args= 2>/dev/null | grep -q "caffeinate"; then
    echo "☕ caffeinate already running (PID $existing_pid), skipping"
    CAFF_OWNED=false
  else
    # PID 파일은 있으나 프로세스가 없는 경우 (stale)
    caffeinate -i &
    CAFF_PID=$!
    echo $CAFF_PID > /tmp/claude_caffeinate.pid
    echo "☕ caffeinate started (PID $CAFF_PID)"
    CAFF_OWNED=true
  fi
else
  # PID 파일 없음
  caffeinate -i &
  CAFF_PID=$!
  echo $CAFF_PID > /tmp/claude_caffeinate.pid
  echo "☕ caffeinate started (PID $CAFF_PID)"
  CAFF_OWNED=true
fi

# ── Claude Code 실행 (blocking) ─────────────────────────────────────────

claude "$@"

# ── 종료 후: 다른 claude 세션 확인 후 caffeinate 종료 ──────────────────

if pgrep -x "claude" > /dev/null 2>&1; then
  echo "⚠️  other claude sessions still running, leaving caffeinate alive"
  exit 0
fi

# 마지막 세션 종료 — PID 파일을 다시 읽어서 종료
# (다른 세션이 PID 파일을 덮어썼을 가능성에 대비)
if [ -f /tmp/claude_caffeinate.pid ]; then
  saved_pid=$(cat /tmp/claude_caffeinate.pid)
  kill "$saved_pid" 2>/dev/null
  rm -f /tmp/claude_caffeinate.pid
  echo "✅ caffeinate stopped (PID $saved_pid)"
fi
```

실행 권한을 주고 alias를 건다.

```bash
chmod +x ~/claude-launch.sh

# ~/.zshrc에 추가
alias claude='~/claude-launch.sh'
```

`source ~/.zshrc`를 하고 나면 `claude` 명령이 wrapper 스크립트를 거쳐 실행된다.

### 2.4 동작 확인

두 세션을 동시에 띄웠을 때 caffeinate가 하나만 뜨는지 본다.

```bash
ps -ef | grep caffe
```

```
501 41296 41291   0  4:30PM ttys003    0:00.00 caffeinate -i
```

`caffeinate -i` 프로세스가 하나면 정상이다.

---

## 3. 원격 제어: Claude Code Remote Control

### 3.1 Remote Control이란?

2026년 2월 Anthropic이 Claude Code에 Remote Control을 내놨다. 로컬에서 돌고 있는 Claude Code 세션을 스마트폰, 태블릿, 다른 브라우저에서 이어받는 기능이다.

세션이 클라우드로 옮겨 가지는 않는다. 세션은 계속 로컬 머신에서 돌고, 웹·모바일 화면은 그 세션을 원격으로 보고 조작하는 화면일 뿐이다. 파일시스템, MCP 서버, 커스텀 도구 같은 로컬 환경도 그대로다.

inbound 포트는 열리지 않는다. 모든 트래픽은 Anthropic API를 거쳐 TLS로 암호화된 채 중계된다.

Pro나 Max 플랜 구독이 있어야 하고, API 키만으로는 동작하지 않는다.

### 3.2 처음 Remote Control 시작하기 (QR 코드)

세션을 시작할 때부터 Remote Control을 켜려면 이렇게 실행한다.

```bash
claude remote-control
```

터미널에 세션 URL과 QR 코드가 뜬다.

```
╔══════════════════════════════════════════╗
║   Remote Control Session Active          ║
║   https://claude.ai/code/session/xxxxx   ║
║                                          ║
║   [QR CODE]                              ║
║                                          ║
║   Press SPACE to show/hide QR code       ║
╚══════════════════════════════════════════╝
```

스마트폰으로 QR 코드를 찍으면 Claude.ai 앱이나 브라우저에서 세션에 들어갈 수 있다.

세션 URL이 노출되면 누구든 접속할 수 있다. QR 코드나 URL을 공개된 자리에 띄워 두지 않도록 조심해야 한다.

### 3.3 실행 중인 세션에 Remote Control 연결하기

이미 돌고 있는 세션에 나중에 Remote Control을 붙일 수도 있다. 세션 안에서 아래 slash command를 입력한다.

```
/remote-control
```

줄여서 이렇게 써도 된다.

```
/rc
```

기존 대화 기록은 그대로 두고 Remote Control만 켜진다. 나는 wrapper 스크립트로 Claude를 띄워 두고, 자리를 비우기 전에 `/rc`를 입력해 QR을 찍는다.

모든 세션에서 Remote Control을 자동으로 켜려면 세션 안에서 이걸 실행한다.

```
/config
```

설정에서 Enable Remote Control for all sessions를 `true`로 바꾸면 매번 `/rc`를 입력하지 않아도 된다.

![image_04.png](../images/claude_code_rc/image_04.png)

### 3.4 앱에서 세션 연결

Claude iOS/Android 앱이나 `claude.ai/code`에서 Remote Control 세션 목록을 볼 수 있다. 온라인인 세션은 컴퓨터 아이콘에 초록색 점이 붙는다.

앱에서 할 수 있는 일은 이렇다.

* 새로운 프롬프트 전송
* 진행 상황 실시간 확인
* 도구 호출 승인 또는 거부
* 세션 이름 변경 및 관리


<img src="../images/claude_code_rc/image_02.png" width="300">
<img src="../images/claude_code_rc/image_03.png" width="300">


---

## 4. 전체 워크플로 정리

실제로 쓰는 흐름은 이렇다.

```
터미널에서 claude 실행
    │
    ▼
~/claude-launch.sh 실행
    │
    ├─ caffeinate 이미 실행 중? → 건너뜀
    └─ caffeinate 미실행? → caffeinate -i 시작, PID 파일 저장
    │
    ▼
Claude Code 세션 시작
    │
    ├─ SessionStart 훅 발생 → caffeinate-start.sh 실행 (중복 방지)
    │
    ├─ 자리 비우기 전: /rc 입력 → QR 코드 스캔 → 스마트폰 연결
    │
    ├─ MacBook 화면 잠금 (Cmd+Ctrl+Q)
    │     └─ caffeinate -i 덕분에 시스템 슬립 방지
    │     └─ Claude Code 계속 실행
    │     └─ 스마트폰으로 모니터링, 지시, 권한 승인
    │
    └─ 세션 종료 (exit 또는 Ctrl+C)
          │
          ├─ 다른 claude 세션 실행 중? → caffeinate 유지
          └─ 마지막 세션? → PID 파일 읽어서 caffeinate 종료
```

---

## 5. 알려진 제한 사항

* Remote Control은 아직 research preview다. 기능이나 제한이 언제든 바뀔 수 있다.
* 네트워크가 10분쯤 끊기면 세션이 타임아웃된다. `claude remote-control`을 다시 실행해 새 세션을 열어야 한다.
* `caffeinate -i`는 시스템 슬립만 막는다. MacBook 덮개를 닫으면(clamshell) 슬립에 들어갈 수 있다. 덮개를 닫은 채로 돌리려면 외부 모니터를 연결하거나 `-s` 플래그(전원 연결 상태)도 고려해야 한다.
* Remote Control에서는 도구 호출 자동 승인이 안 된다. `--dangerously-skip-permissions` 플래그가 Remote Control 세션에는 적용되지 않아서 도구 호출마다 손으로 승인해야 한다.

---

## 6. 마치며

이제 MacBook을 잠그고 자리를 비워도 Claude Code가 계속 돈다. 스마트폰으로 진행 상황을 보고, 승인하고, 새 지시를 준다.

VPS나 외부 서버 없이 macOS 기본 도구(`caffeinate`)와 Claude Code 내장 기능(`SessionStart` hook, Remote Control)만으로 된다.

OpenClaw처럼 24시간 혼자 도는 agent는 아니다. 그래도 자리를 비운 사이 Claude가 하던 작업을 이어 가고, 필요할 때 스마트폰으로 방향을 잡아 주는 데는 이걸로 충분하다.
