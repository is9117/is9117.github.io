Title: How OS Boots Up - Part 1
Date: 2025-09-08 11:59
Modified: 2025-09-08 14:59
Tags: os, system
Author: 박이삭
Category: os
Summary: BIOS와 MBR을 쓰는 x86-32 레거시 부팅 과정을 Windows NT 기준으로 따라간다. power-on 뒤 BIOS ROM 초기화, real mode에서 MBR 실행과 IVT, NTLDR의 protected mode 전환과 IDT 설정까지 다룬다.


## Introduction

OS 부팅 과정을 다루는 시리즈를 시작한다. Part 1은 x86-32 아키텍처에서 BIOS와 MBR(Master Boot Record)로 부팅하는 Windows NT 계열(Windows NT 4.0, 2000, XP, 7)의 레거시 부팅 과정을 따라가고, NT bootloader(NTLDR)가 32비트 protected mode로 전환하는 데까지 다룬다. UEFI 이전의 부팅 방식이고, 하드웨어 초기화부터 커널을 올리기 직전까지의 저수준 동작이 대상이다.

시리즈는 부팅 과정을 단계별로 나눠서 설명한다. 이 글은 x86-32비트 PC와 MBR 파티셔닝을 가정한다.

## BIOS ROM과 Power-On 초기화

PC가 켜지면 가장 먼저 BIOS(Basic Input/Output System) ROM이 실행된다. BIOS ROM은 마더보드의 비휘발성 메모리(EEPROM이나 플래시 메모리)에 저장된 펌웨어다. CPU는 전원이 들어오자마자 고정 주소(보통 0xFFFF0)의 코드를 실행한다. OS가 올라오기 전에 하드웨어를 초기화하는 단계다.

![image.png](../images/os_bootup_p1/image.png)

- **POST(Power-On Self-Test)**: BIOS가 RAM, CPU, 키보드, 디스크 컨트롤러 같은 하드웨어를 테스트한다. 문제가 있으면 비프음이나 화면 메시지로 알린다.

![image.png](../images/os_bootup_p1/image%201.png)

- **하드웨어 초기화**: 비디오 어댑터, 키보드, 디스크 드라이브의 기본 설정을 한다. BIOS에 내장된 드라이버로 한다.
- **부팅 장치 검색**: BIOS 설정의 부팅 순서(하드 디스크, 플로피, CD 등)를 보고 부팅 가능한 장치를 찾는다.

BIOS는 16비트 real mode에서 돈다. real mode는 x86의 레거시 모드로, 메모리를 segment:offset 방식으로 접근해서 1MB(2^20 바이트)까지만 쓸 수 있다. 16bit segment register와 16bit offset register로 20bit 주소를 만든다. BIOS ROM은 보통 64KB~256KB 정도로 작아서 필수 코드와 기본 I/O 서비스만 들어 있다.

![segment + offset address](../images/os_bootup_p1/image%202.png)

segment + offset address

BIOS가 부팅 디스크를 찾으면 디스크의 첫 번째 섹터(섹터 0, 512바이트)인 MBR을 메모리 주소 0x7C00에 올리고 제어를 넘긴다. 이 과정에서 BIOS는 IVT(Interrupt Vector Table)를 초기화해서 디스크 읽기(INT 0x13)나 화면 출력(INT 0x10) 같은 기본 서비스를 쓸 수 있게 한다.

![메모리 주소와 데이터](../images/os_bootup_p1/image%203.png)

메모리 주소와 데이터

## Real Mode와 MBR 실행

![image.png](../images/os_bootup_p1/image%204.png)

BIOS가 올린 MBR은 real mode에서 실행된다. real mode는 16비트 레지스터를 쓰고 메모리 보호가 없다. 모든 메모리에 직접 접근할 수 있는 대신 시스템이 불안정해질 수 있다.

- **MBR 구조**: 512바이트 섹터 하나다. 앞부분은 bootstrap 코드(보통 446바이트), 뒷부분은 파티션 테이블(기본 파티션 4개)과 시그니처(0xAA55)다.
- **MBR 동작**: MBR 코드는 파티션 테이블을 훑어 활성(bootable) 파티션을 찾고, 그 파티션의 첫 번째 섹터인 PBR(Partition Boot Record, Volume Boot Sector라고도 한다)을 메모리에 올린다.
- **PBR 역할**: PBR은 파일 시스템(FAT 또는 NTFS)에 맞춘 코드로, 루트 디렉터리에서 Windows NT의 bootloader 파일인 NTLDR(NT Loader)을 올린다. NTLDR이 없거나 깨졌으면 "BOOT: Couldn't find NTLDR" 같은 오류가 난다.

real mode는 메모리가 1MB뿐이고 보호도 없어서, 부팅 과정의 간단한 I/O는 BIOS interrupt에 기댄다.

## IVT(Interrupt Vector Table)와 interrupt 호출

![image.png](../images/os_bootup_p1/image%205.png)

IVT는 real mode에서 interrupt를 처리하는 데이터 구조다. 메모리 주소 0x0000:0x0000(처음 1KB)에 있고 엔트리 256개(interrupt 0x00~0xFF)로 이뤄진다. 각 엔트리는 4바이트 포인터(segment:offset)로, ISR(Interrupt Service Routine)의 주소를 가리킨다. BIOS가 초기화하면서 IVT를 채워 두기 때문에 INT 0x10(비디오), INT 0x13(디스크 I/O), INT 0x16(키보드) 같은 기본 서비스를 쓸 수 있다.

interrupt는 하드웨어 이벤트(키보드 입력 등)나 소프트웨어 요청(INT 명령어)으로 걸린다. 처리 과정은 이렇다.

![8086 INT Opcode](../images/os_bootup_p1/image%206.png)

8086 INT Opcode

1. interrupt 번호가 정해진다(하드웨어 IRQ, 소프트웨어 INT, 또는 예외).
2. CPU가 IVT에서 해당 엔트리의 주소를 찾는다.
3. 현재 상태(플래그, CS:IP)를 stack에 저장하고 handler로 점프한다.
4. handler를 실행한 뒤 IRET으로 돌아온다.

부팅 중에 MBR이나 PBR은 IVT를 거쳐 BIOS interrupt를 호출해서 디스크 섹터를 읽는다. 예를 들어 INT 0x13(AH=0x02는 읽기, DL은 드라이브 번호)으로 PBR을 올린다. real mode가 단순한 만큼 IVT는 BIOS에 의존하고, 느리고 제한적이다.

![image.png](../images/os_bootup_p1/image%207.png)

## NTLDR 초기화와 Protected Mode 전환

PBR이 올린 NTLDR은 real mode에서 시작하지만 곧 32비트 protected mode로 전환한다. Windows NT는 32비트 OS라서 더 큰 메모리와 보호 기능을 써야 한다.

![Protected Mode Traditional Segmentation Addressing](../images/os_bootup_p1/image%208.png)

Protected Mode Traditional Segmentation Addressing

- **NTLDR 초기 동작**: real mode에서 미니 파일 시스템 드라이버를 올려 부트 파티션(FAT/NTFS)을 읽는다. 그다음 루트 디렉터리의 BOOT.INI를 파싱한다. BOOT.INI는 ASCII 텍스트 파일이고, ARC(Advanced RISC Computing) 경로(예: multi(0)disk(0)rdisk(0)partition(1)\WINDOWS)로 OS 위치를 지정한다. OS가 여러 개면 부트 메뉴를 띄운다.
- **특수 케이스 처리**: SCSI 드라이브라면 NTBOOTDD.SYS(SCSI 드라이버 복사본)를 올려 디스크에 접근한다.
- **Protected Mode 전환**: NTLDR은 real mode에서 protected mode로 넘어간다. 순서는 이렇다.
    - **GDT(Global Descriptor Table) 설정**: code, data, stack segment를 정의한다.
    - **A20 라인 활성화**: 1MB 이상 메모리에 접근하려면 켜야 하는 레거시 핀이다.
    - **CR0 레지스터 설정**: PE(Protected Enable) 비트를 1로 바꿔 protected mode를 켠다.
    - 전환하고 나면 32비트 flat memory model로 4GB(2^32 바이트)에 접근할 수 있다. 현대 OS는 여기서 flat segmentation을 써서 메모리 관리를 단순하게 만든다. 메모리 보호와 privilege level(ring 0~3)이 적용돼 안정성이 올라간다.

이 단계에서 NTLDR은 하드웨어 감지 프로그램([NTDETECT.COM](http://ntdetect.com/))을 실행해서 레지스트리 키(HKEY_LOCAL_MACHINE\HARDWARE)를 만든다. 그 뒤 커널(NTOSKRNL.EXE)과 HAL.DLL을 올릴 준비를 마친다.

## IDT(Interrupt Descriptor Table)와 interrupt 처리

IDT는 protected mode에서 interrupt와 예외를 처리하는 테이블이다. IVT보다 복잡하고, NTLDR이나 커널이 설정한다. 각 엔트리에는 segment selector, offset, 속성(privilege level 등)이 들어 있어서 32비트 주소와 보호 기능을 지원한다.

![image.png](../images/os_bootup_p1/image%209.png)

protected mode에서 interrupt를 처리하는 과정은 이렇다.

1. interrupt가 발생한다(하드웨어, 소프트웨어 system call, 또는 예외).
2. CPU가 IDT에서 엔트리를 찾고 privilege level을 확인한다.
3. 프로세서 상태(EFLAGS, CS:EIP)를 저장하고 handler의 code segment로 전환한다.
4. handler를 실행한 뒤 IRETD(32비트 return)로 돌아온다.

부팅이 끝나면 IDT가 BIOS interrupt를 대신하고, 네이티브 드라이버로 넘어간다. NTLDR도 protected mode로 넘어간 뒤 임시 IDT를 설정해서 하드웨어 이벤트나 system call을 처리한다.

![INT 2e로 kernal API호출 방법](../images/os_bootup_p1/image%2010.png)

INT 2e로 kernel API를 호출하는 방법

## Key Files and Concepts Summary

이 과정에 나온 파일과 개념을 표로 정리했다.

| 항목 | 설명 |
| --- | --- |
| BIOS ROM | 초기 코드와 IVT 제공, POST와 부팅 장치 로드. |
| MBR | 파티션 테이블 스캔, PBR 로드. |
| PBR | 파일 시스템별 boot code, NTLDR 로드. |
| NTLDR | BOOT.INI 파싱, protected mode 전환, [NTDETECT.COM](http://ntdetect.com/) 실행. |
| Real Mode | 16비트, 1MB 메모리, IVT 기반 interrupt. |
| Protected Mode | 32비트, 4GB 메모리, IDT와 메모리 보호. |
| IVT | Real mode interrupt 테이블, BIOS 서비스 제공. |
| IDT | Protected mode interrupt 테이블, privilege level 검사를 거치는 처리. |

## Considerations

16비트 real mode, BIOS, IVT, IDT 같은 저수준 동작을 왜 알아야 하나 싶을 수 있다. 실무에서는 이런 데 쓸모가 있다.

- **시스템 크래시나 부팅 실패의 원인 분석과 디버깅**: 오류의 근본 원인을 빨리 찾는다.
- **보안 취약점 이해와 방어**: 루트킷 같은 BIOS 기반 공격을 알아보고 대응할 수 있다.
- **저수준 최적화와 커스텀 bootloader 개발**: 성능 튜닝이나 맞춤형 부팅 시스템을 만들 때 쓴다.
- **가상 환경 최적화**: 부팅과 OS 원리를 알면 VM 설정에서 메모리 관리나 hypervisor를 튜닝할 때 도움이 된다.
- **메모리 가상화 이해(Protected Mode)**: protected mode의 segmentation과 paging을 알면 가상 메모리 같은 현대 메모리 관리 기술이 더 잘 보인다.
- **기술 변화 추적**: BIOS/MBR에서 UEFI/GPT로 넘어온 과정을 알면 OS와 하드웨어가 어디로 가는지 가늠할 수 있다.
