Title: OS API와 Overhead의 이해
Date: 2024-12-16 13:52
Modified: 2024-12-16 14:47
Tags: backend, performance
Author: 박이삭
Category: performance
Summary: user mode와 kernel mode를 나누는 이유와 kernel mode로 전환할 때 드는 비용을 Win32 syscall 기준으로 정리하고, 호출 빈도와 호출당 작업량으로 본 완화 방법, macOS에서 IPC와 shared memory를 비교한 결과를 적었다.


## Kernel space explained (Win32 kernel as example)

- **OS 계층(user, 권한 등)**: 현대 OS는 프로세스 실행을 user mode(ring 3)와 kernel mode(ring 0)로 나눈다. user mode에서는 하드웨어에 직접 접근할 수 없고, 특권 명령은 kernel mode를 거쳐야 한다. 이렇게 나눠 두면 장애가 격리되고 보안이 강해진다.
    
    ![image.png](../images/os_api/image.png)
    
- **Syscall 함수 테이블(IDT 또는 SSDT)**: Windows에서는 syscall이 SSDT(System Service Descriptor Table)를 거쳐 라우팅된다. CPU는 `syscall` 같은 특수 명령이나 interrupt gate로 제어를 커널에 넘기고, syscall마다 고유한 인덱스가 있다.
    
    ![image.png](../images/os_api/image%201.png)
    
    ![image.png](../images/os_api/image%202.png)
    
- **커널 객체(Win32)**: Windows는 프로세스, 스레드, 이벤트, 파일 등을 객체로 관리한다. 커널이 객체마다 참조 카운트와 권한을 추적해서 안전하게 접근하고 해제한다.
    
    ![image.png](../images/os_api/image%203.png)
    
- **드라이버(IRP 등)**: 디바이스 드라이버는 kernel mode에서 돌고, I/O 요청을 IRP(I/O Request Packet)로 처리한다. IRP는 읽기·쓰기·제어 요청을 표준화한 것이라 드라이버가 달라도 I/O를 같은 방식으로 다룬다.
    
    ![image.png](../images/os_api/image%204.png)
    

## User-Kernel Boundary Crossing

user mode에서 kernel mode로 넘어가는 mode switch에는 추가 비용이 든다. 넘어갈 때마다 하는 일은 이렇다.

- 레지스터 저장
- CPU 상태(privilege) 업데이트
- 함수 테이블 조회
- (optional) driver access

현대 CPU는 `syscall`, `sysenter` 같은 명령어로 user에서 kernel로 넘어가는 전환을 빠르게 하지만, 그래도 일반 함수 호출보다는 비싸다.

![image.png](../images/os_api/image%205.png)


## Frequency of Calls and Work Done Per Call

tight loop에서 syscall을 반복해서 부르면 커널 모드로 전환하는 비용이 쌓여서 느려진다. 작은 I/O를 여러 번 부르는 대신 큰 덩어리로 읽고 쓰면(batching, buffering) syscall 횟수가 줄어 overhead도 준다.

호출 한 번에 하는 일의 양도 따져야 한다. 디스크에서 데이터를 많이 가져오는 syscall이라면 mode switch 비용은 상대적으로 작다. 아주 작은 일을 자주 부르면 overhead가 크게 느껴진다.

## Mitigations and Best Practices

- **Syscall 횟수 줄이기**: memory mapping이나 대용량 일괄 읽기·쓰기로 커널 전환 횟수를 줄인다.
    
    ![image.png](../images/os_api/image%206.png)
    
- **사용자 공간 대안**: shared memory, user mode buffering, zero-copy 같은 기법으로 커널 호출을 피할 수 있는지 본다.
    
    ![image.png](../images/os_api/image%207.png)
    
- **Profiling과 측정**: `perf`, `strace`, Windows Performance Analyzer로 syscall 비중과 시간을 재면 어디를 고칠지 보인다.
- **커널 기능 활용**: 비동기 I/O(Windows I/O Completion Port, Linux io_uring)나 event·epoll은 동시에 많은 요청을 처리할 때 유리하다.
    
    ![image.png](../images/os_api/image%208.png)
    

## syscall (Win32) frequently used

- **프로세스와 스레드 관리**: `CreateProcess`, `CreateThread`, `TerminateProcess` 등은 커널 scheduler와 Object Manager를 직접 거치기 때문에 너무 자주 만들고 없애면 비용이 커진다.
- **메모리**: `VirtualAlloc`, `VirtualFree`, `VirtualProtect`는 memory mapping과 page 속성을 바꾼다. 자주 부르기보다 큰 단위로 묶어 쓰는 편이 낫다.
- **파일 I/O**: `CreateFile`, `ReadFile`, `WriteFile`, `CloseHandle` 등을 자주 부르면 커널 전환이 쌓인다. 비동기 I/O나 buffering으로 줄일 수 있다.
- **네트워크 I/O**: WinSock(`socket`, `connect`, `recv`, `send`)은 커널 드라이버를 거친다. Overlapped I/O나 비동기 방식으로 병목을 줄일 수 있다.
- **IPC**: named pipe, mailslot, event, semaphore 같은 IPC도 모두 커널 객체에 접근한다. 짧은 간격으로 반복하면 overhead가 커진다.
- **디바이스**: `DeviceIoControl`은 드라이버에 제어 코드를 보내 하드웨어를 직접 제어하므로 호출 비용이 클 수 있다.

## Relative Cost and Performance Considerations

- **Nanosecond to Microsecond Scale**: `gettimeofday()` 같은 시간 함수 호출은 비교적 가볍지만, 순수 사용자 함수보다는 비싸다.
- **Microseconds to Milliseconds**: 파일 I/O나 IPC처럼 기다려야 하는 작업은 하드웨어 latency가 더해져 밀리초 단위까지 간다.
- **Batching and Buffering**: syscall을 한 번 줄일 때마다 커널 전환의 고정 비용이 빠지니, 호출 빈도를 크게 낮추는 게 가장 효과가 크다.

| Operation | Time Scale |
| --- | --- |
| Single CPU instruction execution | 0.1 to 1 nanosecond (ns) |
| Level 1 (L1) cache access | 0.5 to 1 ns |
| Level 2 (L2) cache access | 3 to 10 ns |
| Branch mispredict penalty | 5 to 20 ns |
| Level 3 (L3) cache access | 10 to 20 ns |
| Main memory (RAM) access (memory miss) | 50 to 100 ns |
| Mutex lock/unlock | 25 to 50 ns (but can vary widely with contention) |
| Solid-State Drive (SSD) access | 50 to 150 microseconds (us) |
| Disk seek (Hard Drive) | 1 to 10 milliseconds (ms) (varies by drive type and age) |
| Round-Trip Time (RTT) in the same data center | 100 us to 1 ms |
| Sending 1KB packet over 1Gbps network | 10 us (not including propagation delays) |
| Round-Trip Time (RTT) on the Internet (cross-country) | 20 to 50 ms |
| Round-Trip Time (RTT) on the Internet (global/international) | 100 to 300 ms |
| Disk read (CD-ROM, older media) | 100 to 300 ms |

## Why Knowing API Overhead Is Important for Python Developers

Python의 고수준 함수(`open()`, `read()`, `os.fork()` 등) 안에서도 syscall이 여러 번 일어날 수 있다. 이걸 모르면 느려진 원인을 찾기 어렵다.

파일을 한 줄씩 읽는 식으로 반복 접근하면 syscall 빈도가 높아질 수 있다. buffering이나 대량 읽기가 낫다. 다만 Python 라이브러리나 OS가 I/O를 기본으로 caching하고 buffering하는 경우가 있으니, 그걸 알고 최적화해야 한다.

buffering과 대량 읽기로 API 호출 빈도를 낮추면 syscall 빈도는 줄지만, 버퍼가 너무 크면 메모리 overhead가 생긴다. 둘 사이의 적정점을 찾아야 한다.

라이브러리나 프레임워크도 마찬가지라서, 어디서 syscall이 일어나는지 알아야 줄일 수 있다.

## API 최적화 실험

API 호출을 줄이면 얼마나 빨라지는지 테스트해봤다. 같은 host에서 server와 client 프로세스가 통신하는 시간을 잰다. 언어는 C이고 macOS에서 돌렸다.

한쪽은 System V message queue(`msgsnd`, `msgrcv`) IPC로 통신해서 메시지마다 syscall이 일어난다.

다른 쪽은 shared memory를 쓴다. 메모리를 만들고 연결할 때만 syscall이 일어나고, 그 뒤로는 공유된 메모리 위에서 서로 동기화하며 메시지를 주고받는다.

client와 server는 1씩 증가하는 sequence 번호를 주고받는다.

- shared_mem_client.c

```c
#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h>    // O_RDWR
#include <sys/mman.h> // shm_open, mmap
#include <sys/stat.h> // For mode constants
#include <unistd.h>   // ftruncate, close

#define SHM_NAME   "/my_shm_example"
#define SHM_SIZE   sizeof(SharedData)

typedef struct {
    volatile int request_count;
    volatile int total_requests;
    volatile int ready_flag;
    volatile int done_flag;
} SharedData;

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: %s <num_requests>\n", argv[0]);
        return 1;
    }
    int num_requests = atoi(argv[1]);
    if (num_requests <= 0) {
        fprintf(stderr, "Invalid number of requests.\n");
        return 1;
    }

    // Open existing shared memory
    int fd = shm_open(SHM_NAME, O_RDWR, 0666);
    if (fd < 0) {
        perror("shm_open");
        return 1;
    }

    void *addr = mmap(NULL, SHM_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (addr == MAP_FAILED) {
        perror("mmap");
        return 1;
    }
    close(fd);

    SharedData *shared = (SharedData *)addr;

    // Signal server that client is ready
    shared->ready_flag = 1;

    printf("[Client] Sending %d requests...\n", num_requests);
    for (int i = 1; i <= num_requests; i++) {
        shared->request_count = i;
        // Simulate some small delay
        usleep(10);
    }

    // Wait for server to finish
    while (!shared->done_flag) {
        usleep(10);
    }

    printf("[Client] All requests done.\n");

    munmap(addr, SHM_SIZE);
    return 0;
}

```

- shared_mem_server.c

```c
#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h>    // For O_* constants
#include <sys/mman.h> // shm_open, mmap
#include <sys/stat.h> // For mode constants
#include <unistd.h>   // ftruncate, close
#include <time.h>

#define SHM_NAME   "/my_shm_example"
#define SHM_SIZE   sizeof(SharedData)

typedef struct {
    volatile int request_count;   // Number of requests received
    volatile int total_requests;  // Target number of requests
    volatile int ready_flag;      // Indicates client has started
    volatile int done_flag;       // Indicates server has processed last request
} SharedData;

double get_time_seconds(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: %s <num_requests>\n", argv[0]);
        return 1;
    }
    int num_requests = atoi(argv[1]);
    if (num_requests <= 0) {
        fprintf(stderr, "Invalid number of requests.\n");
        return 1;
    }

    // Create & initialize shared memory
    int fd = shm_open(SHM_NAME, O_CREAT | O_RDWR, 0666);
    if (fd < 0) {
        perror("shm_open");
        return 1;
    }
    if (ftruncate(fd, SHM_SIZE) < 0) {
        perror("ftruncate");
        return 1;
    }

    void *addr = mmap(NULL, SHM_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (addr == MAP_FAILED) {
        perror("mmap");
        return 1;
    }
    close(fd);

    SharedData *shared = (SharedData *)addr;
    shared->request_count = 0;
    shared->total_requests = num_requests;
    shared->ready_flag = 0;
    shared->done_flag = 0;

    printf("[Server] Waiting for client to start...\n");

    // Wait until client signals readiness
    while (!shared->ready_flag) {
        // busy-wait
        usleep(10);
    }

    printf("[Server] Client connected. Expecting %d requests.\n", num_requests);

    double t_start = 0;
    double t_end   = 0;
    int first_request_seen = 0;

    // Process requests
    while (1) {
        int current_count = shared->request_count;
        if (current_count > 0 && !first_request_seen) {
            t_start = get_time_seconds();
            first_request_seen = 1;
        }
        if (current_count >= num_requests) {
            t_end = get_time_seconds();
            break;
        }
        usleep(10); // small sleep to reduce CPU usage in busy loop
    }

    shared->done_flag = 1;

    double elapsed = t_end - t_start;
    printf("[Server] Received %d requests. Total time: %.6f seconds\n",
            num_requests, elapsed);

    // Cleanup
    munmap(addr, SHM_SIZE);
    shm_unlink(SHM_NAME); // remove shared memory

    return 0;
}

```

- ipc_client.c

```c
#include <stdio.h>
#include <stdlib.h>
#include <sys/ipc.h>
#include <sys/msg.h>
#include <unistd.h>
#include <string.h>

#define MSG_KEY  0x1234
#define MSG_TYPE 1

typedef struct {
    long mtype;
    int  sequence;
} MsgData;

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: %s <num_requests>\n", argv[0]);
        return 1;
    }
    int num_requests = atoi(argv[1]);
    if (num_requests <= 0) {
        fprintf(stderr, "Invalid number of requests.\n");
        return 1;
    }

    int msqid = msgget(MSG_KEY, 0666);
    if (msqid == -1) {
        perror("msgget");
        return 1;
    }

    printf("[Client] Sending %d messages...\n", num_requests);

    for (int i = 1; i <= num_requests; i++) {
        MsgData msg;
        msg.mtype = MSG_TYPE;
        msg.sequence = i;
        if (msgsnd(msqid, &msg, sizeof(msg.sequence), 0) == -1) {
            perror("msgsnd");
            return 1;
        }
        // Some small delay
        usleep(1000);
    }

    printf("[Client] All messages sent.\n");
    return 0;
}

```

- ipc_server.c

```c
#include <stdio.h>
#include <stdlib.h>
#include <sys/ipc.h>
#include <sys/msg.h>
#include <time.h>
#include <unistd.h>
#include <string.h>

#define MSG_KEY     0x1234
#define MSG_TYPE    1

typedef struct {
    long mtype;
    int  sequence;
} MsgData;

double get_time_seconds(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: %s <num_requests>\n", argv[0]);
        return 1;
    }
    int num_requests = atoi(argv[1]);
    if (num_requests <= 0) {
        fprintf(stderr, "Invalid number of requests.\n");
        return 1;
    }

    // Create message queue
    int msqid = msgget(MSG_KEY, IPC_CREAT | 0666);
    if (msqid == -1) {
        perror("msgget");
        return 1;
    }

    printf("[Server] Waiting for %d messages...\n", num_requests);

    double t_start = 0;
    double t_end   = 0;
    int first_msg_received = 0;
    int count = 0;

    while (count < num_requests) {
        MsgData msg;
        if (msgrcv(msqid, &msg, sizeof(msg.sequence), MSG_TYPE, 0) == -1) {
            perror("msgrcv");
            return 1;
        }

        if (!first_msg_received) {
            t_start = get_time_seconds();
            first_msg_received = 1;
        }

        count++;
    }

    t_end = get_time_seconds();
    double elapsed = t_end - t_start;
    printf("[Server] Received %d messages. Total time: %.6f seconds\n", num_requests, elapsed);

    // Cleanup
    if (msgctl(msqid, IPC_RMID, NULL) == -1) {
        perror("msgctl");
        return 1;
    }

    return 0;
}

```

- Makefile

```makefile
CC = gcc
CFLAGS = -Wall -O2

all: shared_mem_server shared_mem_client ipc_server ipc_client

shared_mem_server: shared_mem_server.c
    $(CC) $(CFLAGS) -o shared_mem_server shared_mem_server.c

shared_mem_client: shared_mem_client.c
    $(CC) $(CFLAGS) -o shared_mem_client shared_mem_client.c

ipc_server: ipc_server.c
    $(CC) $(CFLAGS) -o ipc_server ipc_server.c

ipc_client: ipc_client.c
    $(CC) $(CFLAGS) -o ipc_client ipc_client.c

clean:
    rm -f shared_mem_server shared_mem_client ipc_server ipc_client

```


### 테스트 실행:

```bash
# 빌드
make

# ipc server
./ipc_server 10000 &

# ipc client
./ipc_client 10000

# shared memory server
./shared_mem_server 10000 &

# shared memory client
./shared_mem_client 10000
```

### 결과:

![image.png](../images/os_api/image%209.png)

단적인 케이스이긴 하지만 shared memory를 쓴 쪽이 System V message queue보다 약 85배 빨랐다.

## Summary

OS API 호출은 mode switch와 그 밖의 비용 때문에 상대적으로 무겁다. 호출 횟수를 줄이거나 일괄 처리, 비동기 I/O를 쓰면 빨라진다. Python 같은 고수준 언어를 쓰더라도 profiling으로 syscall overhead가 어디서 나는지 찾으면 줄일 수 있다.
