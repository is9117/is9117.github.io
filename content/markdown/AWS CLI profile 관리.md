Title: AWS CLI profile 관리
Date: 2024-01-15 16:36
Modified: 2024-01-18 09:12
Category: infra
Tags: aws, infra
Author: Isaac Park
Summary: AWS CLI의 config·credentials 파일 구조와 profile 관련 환경변수를 정리하고, 환경변수와 옵션으로 profile을 전환하는 법, aws configure와 파일 수정으로 profile을 추가하는 법을 적었다.



## Abstract

로컬 AWS CLI에서 계정을 바꿔 가며 써야 할 때가 있다. dev, stage, prod 환경마다 계정이 다르면 명령 하나 칠 때마다 대상 계정을 신경 써야 한다.

env 파일을 바꿔 끼우는 것 말고, shell에서 바로 계정을 switch하는 방법을 정리해 둔다.

## AWS 설정파일

설정 파일은 여러 개 있지만 여기서는 가장 기본인 두 개만 본다. 둘 다 `aws configure`를 실행하면 자동으로 생긴다.

`~/.aws/config`

```bash
[default]
region = ap-northeast-2

[profile jessie]
region = ap-northeast-2

[profile isaac]
region = ap-northeast-2
```

region, output format 같은 설정이 들어간다. profile은 `[profile {profile_name}]` 형식으로 구분한다.

`~/.aws/credentials`

```bash
[default]
aws_access_key_id = AK....EW
aws_secret_access_key = XM....HY

[jessie]
aws_access_key_id = AK....EW
aws_secret_access_key = XM....HY

[isaac]
aws_access_key_id = AK....HF
aws_secret_access_key = Zs....uS
```

access key, secret access key 같은 credential 정보가 들어간다. 여기는 `profile` 접두어 없이 `[{profile_name}]` 형식이다.

## AWS 환경변수

AWS CLI가 읽는 환경변수 중 profile switching과 관련된 것만 본다.

`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`

`AWS_PROFILE`

위에 있는 것이 우선한다. 명령어 option으로 override하지 않으면 `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`가 `AWS_PROFILE`보다 먼저 적용된다.

`AWS_PROFILE`에는 config, credentials 파일에 적어 둔 profile 이름을 넣는다.

## Profile switching

### 환경변수

```bash
export AWS_PROFILE=jessie
aws sts get-caller-identity
{
    "UserId": "AIDAVGIMKKMMBD5INZV4W",
    "Account": "357044998936",
    "Arn": "arn:aws:iam::357044998936:user/jesse@huinno.com"
}
```

`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`가 설정돼 있으면 조심해야 한다. 이 둘이 `AWS_PROFILE`을 override해서, profile을 아무리 바꿔도 이 key 기준으로 AWS API를 호출한다.

### Option

```bash
export AWS_PROFILE=default   # 이 부분 무시 됨
aws sts get-caller-identity --profile isaac   # override
{
    "UserId": "AIDAVGIMKKMMDYH5AHYDB",
    "Account": "357044998936",
    "Arn": "arn:aws:iam::357044998936:user/isaac.park@huinno.com"
}
```

`—-profile` 옵션을 주면 환경변수 설정을 override한다.

## Profile 추가

### AWS CLI 사용

```bash
aws configure --profile {new_profile_name}
AWS Access Key ID [None]: ....
AWS Secret Access Key [None]: ....
Default region name [None]: ap-norteast-2
Default output format [None]:
```

### 설정 파일 수정

`~/.aws/config`

```bash
[default]
region = ap-northeast-2

[profile jessie]
region = ap-northeast-2

[profile isaac]
region = ap-northeast-2

[profile {new_profile_name}]
region = ap-notrheast-2
```

`~/.aws/credentials`

```bash
[default]
aws_access_key_id = AK....EW
aws_secret_access_key = XM....HY

[jessie]
aws_access_key_id = AK....EW
aws_secret_access_key = XM....HY

[isaac]
aws_access_key_id = AK....HF
aws_secret_access_key = Zs....uS

[{new_profile_name}]
aws_access_key_id = AK....HF
aws_secret_access_key = Zs....uS
```