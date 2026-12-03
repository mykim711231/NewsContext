# PostgreSQL VS Code 접속 방법

로컬 Docker PostgreSQL(`newscontext-pg`)을 VS Code의 PostgreSQL 확장(Microsoft)으로 여는 절차입니다.
비밀번호는 이 문서에 적지 않습니다. 저장소 밖 `.env.local`(gitignore)의 `PGPASSWORD` 값을 사용합니다.

## 1. 접속 정보

| 항목 | 값 |
|---|---|
| Host | `127.0.0.1` |
| Port | `5432` |
| Database | `newscontext` |
| Schema | `newscontext` (업무 테이블), `langgraph` |
| User | `postgres` (`.env.local`의 `PGUSER`가 있으면 그 값) |
| Password | `.env.local`의 `PGPASSWORD` |
| SSL | 끔 (`sslmode=disable`) |

컨테이너: `newscontext-pg`, 볼륨 `newscontext-pgdata`, `127.0.0.1`에만 바인딩(외부 접속 불가).

## 2. 사전 확인

```powershell
docker ps --filter name=newscontext-pg
```

컨테이너가 보이지 않으면 시작합니다.

```powershell
docker start newscontext-pg
```

## 3. 연결 (Parameters 탭)

확장 사이드바에서 연결 추가(Connect a Server)를 열어 입력합니다.

| 칸 | 입력값 |
|---|---|
| SERVER NAME | `127.0.0.1,5432` (안 되면 `127.0.0.1:5432`, 또는 `127.0.0.1`만) |
| AUTHENTICATION TYPE | Password |
| USER NAME | `postgres` |
| PASSWORD | `.env.local`의 `PGPASSWORD` |
| DATABASE NAME | `newscontext` |
| CONNECTION NAME | `newscontext-local` (임의) |
| SERVER GROUP | Servers |

**Advanced**를 열어 SSL 항목(`sslmode`)을 `disable`로 바꾼 뒤 **Test Connection**, 성공하면 **Save & Connect**를 누릅니다.

### Connection String 탭으로 연결

```
postgresql://postgres:<PASSWORD>@127.0.0.1:5432/newscontext?sslmode=disable
```

비밀번호에 `@ : / # %` 같은 특수문자가 있으면 URL 인코딩이 필요합니다. 이 경우 Parameters 탭을 쓰는 편이 간단합니다.

## 4. 자주 나는 오류

| 오류 | 원인 | 해결 |
|---|---|---|
| `server does not support SSL, but SSL was required` | 로컬 서버는 SSL 미지원인데 확장이 SSL을 요구 | Advanced에서 `sslmode`를 `disable`로 변경 |
| `password authentication failed` | 비밀번호·사용자 불일치 | `.env.local`의 `PGPASSWORD`·`PGUSER` 재확인 |
| `connection refused` | 컨테이너 중지 | `docker start newscontext-pg` |
| 테이블이 안 보임 | 기본 `public` 스키마만 보는 중 | `newscontext` 스키마를 펼침 |

## 5. 쿼리 작성

테이블은 `newscontext` 스키마에 있습니다. 둘 중 하나를 씁니다.

```sql
SET search_path = newscontext;
SELECT count(*) FROM articles;
```

```sql
SELECT count(*) FROM newscontext.articles;
```

2026-12-03 기준 `articles`는 484,297건입니다. 본문(`content`)이 큰 테이블이라 `SELECT *`에는 `LIMIT`을 붙입니다.

## 6. 주의

- 저장 비밀번호는 VS Code가 관리합니다. 화면 공유·캡처 때 입력칸의 눈 아이콘을 열지 않습니다.
- 쿼리 창은 쓰기 권한이 있는 `postgres` 계정입니다. `DROP`, `DELETE`, `TRUNCATE`는 실행 전에 대상을 확인합니다. 테이블 초기화는 `create_tables --reset --confirm articles` 절차를 따릅니다.
- 접속 정보 정본은 `.env.local`이고 이 문서는 사용법만 안내합니다.
