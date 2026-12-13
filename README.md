# mallog (말록)

> 말록 · 공식 인증 유튜버 대사 아카이브 · by Jjukku Studio

유튜브에서 실제로 들은 대사를 **초 단위 타임스탬프**와 함께 찾아 주는 사이트입니다.
지금은 침착맨 채널의 공개 영상 **75편 / 실제 자막 36,695문장**이 들어 있고,
`data/` 의 JSON만 바꾸면 채널을 얼마든지 늘릴 수 있습니다.

- 사이트: https://jjukkustudio.github.io/jjukku-quote/
- 저장소: https://github.com/jjukkustudio/jjukku-quote
- 만든 곳: Jjukku Studio (mallog 프로젝트)

## 화면

첫 화면은 **로고 · 검색창 · 8개 이용 항목(8다리)** 순서입니다. 문어 로고의 다리 8개에 맞춘 구성입니다.

| # | 이용 항목 | 설명 |
| --- | --- | --- |
| 1 | 대사 검색 | 문장·영상 제목·채널명·타임코드로 동시에 검색. 카드를 누르면 그 장면(`&t=초`)부터 재생 |
| 2 | 랜덤 어록 | 색인된 대사 중 한 문장을 뽑고, 카드를 누르면 그 장면으로 이동 |
| 3 | 조회수 VS | 영상 2편을 나란히 놓고 조회수가 더 높은 쪽을 고르는 10세트 게임. 고른 뒤에 실제 조회수가 공개 |
| 4 | 말버릇 TOP 5 | 자막 전체에서 가장 많이 나온 말 순위(조사·대명사 제외) |
| 5 | 대사 퀴즈 | 실제 자막 한 문장을 보여 주고 4지선다로 영상 맞히기. 정답을 고르면 그 타임스탬프로 이동 |
| 6 | 어록 카드 | 검색·랜덤으로 찾은 대사를 1080×1350 모노크롬 인용구 카드 PNG로 저장·복사 |
| 7 | 영상별 키워드 | 75편 중 한 편을 고르면 그 영상의 핵심 키워드 TOP 5와 주요 타임스탬프 목차 |
| 8 | 인증 유튜버 · 신청 | 등록된 유튜버와 색인 영상·문장 수, 채널 인증 신청(코드 → 메일) |

3번 아래 접어 둔 **직접 두 단어 비교**(자막에서 두 단어가 나온 횟수 비교)도 그대로 남아 있습니다.

검색 결과 카드에는 **영상 제목**과 **`&t=초` 링크**가 함께 붙어서, 여러 영상 중
원하는 장면을 바로 열 수 있습니다.

### 자막 분석 방식

말버릇·영상별 키워드는 `chimchakman.json` 의 대사만으로 계산합니다(더미 데이터 없음).

- 대사에서 `[웃음]` 같은 괄호 표기는 지우고 한글·영문·숫자 토큰만 뽑습니다.
- 조사·어미(은/는/이/가/을/를/에/에서/합니다/했다 …)를 떼고, 대명사·감탄사 같은 흔한 말은 뺍니다.
- **영상별 키워드**는 그 영상에서의 빈도 × (전체 75편 중 그 말을 쓴 영상 수의 역수)로 점수를 내서,
  그 영상에서 유난히 많이 나온 말이 위로 옵니다(TF-IDF).
- **주요 타임스탬프**는 영상 길이를 4~8구간으로 나누고, 구간 경계는 자막이 끊긴 곳(가장 긴 공백)에 맞춥니다.

## 구조

```
index.html                 사이트 (HTML+CSS+JS 한 파일, 빌드 없음)
data/index.json            채널 목록 (이름·핸들·영상 수·문장 수·데이터 경로)
data/channels/*.json       채널별 색인 (영상 목록 + 대사 + 타임스탬프)
data/raw/meta.json         채널/영상 메타데이터 (채널명, 영상 제목·길이·공개일·조회수)
data/raw/views.json        영상별 실제 조회수·공개일 수집 결과
data/raw/<영상ID>.txt      원본 자막 텍스트 (초<TAB>문장)
scripts/index_channel.py   자막 텍스트 → JSON 색인 스크립트
scripts/fetch_transcripts.py  호스팅 자막 API로 data/raw/*.txt 대량 수집 + 문장 합치기
scripts/list_channel.py    채널 영상 목록(길이·공개일·조회수) 수집
scripts/fetch_views.py     영상별 실제 조회수를 시청 페이지에서 모아 views.json에 저장
scripts/import_transcript_pdf.py  브라우저에서 저장한 스크립트 PDF → 자막 텍스트
```

`data/channels/chimchakman.json` 한 덩어리의 모양:

```json
{
  "channel": { "id": "chimchakman", "name": "침착맨", "handle": "ChimChakMan_Official" },
  "format": 2,
  "videos": [{ "id": "NdwVhAfvXMc", "title": "각 시대를 빛낸 최고의 역주행곡은 무엇일까?",
               "dur": 3293, "date": "2026-12-10", "quotes": 530, "views": 1345083 }],
  "quotes": [[0, 1281, "실제 자막 한 문장"]]
}
```

`quotes` 의 각 항목은 `[영상 인덱스, 시작 초, 대사]` 다. 3만 문장 규모에서
`{"v": "...", "t": ..., "q": "..."}` 로 쓰면 파일이 1MB 이상 커지고 파싱도 느려져서
배열로 줄였다(사이트는 `format: 2` 를 읽어 예전 형식으로 풀어 쓴다).

## 색인하기

```bash
# 0) 채널 영상 목록 받기 (최근순·인기순, 최대 150편)
python3 scripts/list_channel.py @ChimChakMan_Official latest 150 videos.tsv

# 0-1) 목록에 있는 영상 자막을 대량으로 받기 (이미 받은 건 건너뜀)
python3 scripts/fetch_transcripts.py --list videos.tsv --grind 240

# 1) 채널 최근 영상 10편 (플레이어가 열리는 네트워크에서)
python3 scripts/index_channel.py --handle @ChimChakMan_Official --limit 10

# 2) 영상 ID 직접 지정
python3 scripts/index_channel.py --videos KU6-OpnP0fY vQ4siKL73OU

# 3) 이미 받아 둔 data/raw/*.txt 로 색인만 다시 만들기
python3 scripts/index_channel.py --from-raw data/raw

# 4) 영상별 실제 조회수 모으기 (조회수 VS 게임용, 이미 모은 편은 건너뜀)
python3 scripts/fetch_views.py --sleep 0.8
#    모은 값을 채널 JSON·meta.json 에 반영 (--apply 만 주면 반영만 다시 함)
python3 scripts/fetch_views.py --apply
```

스크립트는 자막을 두 경로로 받습니다.

1. `youtube-transcript-api` 가 설치되어 있으면 그걸 먼저 사용
2. 안 되면 시청 페이지 HTML의 `captionTracks` + `timedtext(json3)` 직접 요청
3. 프록시가 필요하면 `--proxy http://host:port`

> **YouTube가 클라우드/데이터센터 IP를 막는 경우**
> `scripts/fetch_transcripts.py` 는 키 없이 열려 있는 호스팅 자막 API 세 곳을 돌아가며 씁니다.
> 무료라 429/502가 잦아서 `--grind <초>` 로 재시도 루프를 돌리면 이어서 받아집니다.
> 플레이어가 `로그인하여 봇이 아님을 확인하세요`(LOGIN_REQUIRED)로 막히면
> 2번 경로가 빈 응답을 돌려줍니다. 이때는 브라우저에서 직접 받습니다.
>
> 1. 유튜브 영상 페이지 → `더보기` → `스크립트 표시`
> 2. 인쇄(`Ctrl+P`) → PDF로 저장
> 3. `python3 scripts/import_transcript_pdf.py <pdf> -o data/raw`
> 4. `python3 scripts/index_channel.py --from-raw data/raw`
>
> 집 네트워크나 일반 회선에서는 1·2번 경로가 그대로 동작합니다.

## 로컬에서 보기

`fetch()` 로 JSON을 읽기 때문에 `file://` 로 열면 데이터가 안 실립니다. 정적 서버로 열어 주세요.

```bash
python3 -m http.server 8000
# http://localhost:8000/index.html
```

## 배포

`main` 브랜치 루트를 GitHub Pages로 올려 두었습니다. 커밋·푸시하면 1~2분 뒤 반영됩니다.

## 데이터 출처

- 자막: 유튜브 공개 영상의 한국어 자동 생성 자막 (침착맨 채널)
- 대사는 자동 자막이라 받아쓰기 오류가 섞여 있을 수 있습니다. 타임스탬프는 자막 구간의 시작 초입니다.
- 자막·영상의 권리는 원 저작권자(침착맨 / 각 출연자)에게 있습니다. 이 사이트는 대사를 **찾아 원본 영상으로 보내 주는** 용도입니다.
