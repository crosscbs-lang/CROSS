# CBS 크리스천노컷뉴스 → 인스타그램 자동화

크리스천노컷뉴스(`christian.nocutnews.co.kr/news/latest`)에 새 기사가 올라오면
**카드뉴스(4:5, 6장) + 릴스(9:16 영상)** 초안을 자동으로 만들어 텔레그램으로 보내고,
담당자가 버튼을 누르면 인스타그램에 게시합니다. 서버 없이 **GitHub Actions(무료)** 로 돌아갑니다.

```
[10분마다 GitHub Actions]
  ① 최신기사 목록 확인 → 새 기사 ID 감지
  ② 기사 본문·대표사진 수집
  ③ Claude 가 카드 문구·캡션·해시태그 작성 (기사 사실만 사용)
  ④ 카드뉴스 6장(1080×1350) + 릴스(1080×1920, 약 20초) 렌더링
  ⑤ 텔레그램으로 미리보기 + [카드뉴스 게시] [릴스 게시] [둘 다] [건너뛰기] 버튼
  ⑥ 버튼 누르면 다음 실행 때 Instagram Graph API 로 게시 → 게시 링크 회신
```

- 캡션 수정: 텔레그램의 '캡션 초안' 메시지에 **답장**으로 새 캡션 전체를 보내면 교체됩니다.
- 첫 실행 때는 기존 기사를 모두 건너뛰고 **가장 최신 1건만** 시연용 초안을 만듭니다.
- 제외할 기사(예: `[새로 나온 책]`, `[부고]`)는 `config.json` 의 `exclude_title_keywords` 로 지정.

---

## 1. 준비물 (한 번만)

| 항목 | 용도 | 비용 |
|---|---|---|
| GitHub 계정 | 자동 실행 + 이미지 공개 호스팅(Pages) | 무료 |
| 인스타그램 **프로페셔널(비즈니스/크리에이터) 계정** | 게시 대상 | 무료 |
| Meta 개발자 앱 | 게시 권한 토큰 발급 | 무료 |
| 텔레그램 봇 | 미리보기·승인 | 무료 |
| Anthropic API 키 | 카드 문구 작성 | 기사당 약 10~20원 수준 |

## 2. 설정 순서

### ① GitHub 저장소 만들기
1. 이 폴더 전체를 새 저장소에 올립니다. **Public** 저장소여야 GitHub Pages 로 이미지가 공개됩니다
   (코드와 생성 이미지뿐이며, 비밀값은 모두 Secrets 에 저장되므로 노출되지 않습니다).
   Private 을 원하면 별도 공개 스토리지(예: Cloudflare R2 공개 버킷)를 쓰고 저장소 Variables 에 `MEDIA_BASE_URL` 을 지정하세요.
2. 저장소 **Settings → Pages → Build and deployment → Source: GitHub Actions** 선택.
3. **Settings → Actions → General → Workflow permissions: Read and write** 선택.

### ② 텔레그램 봇
1. 텔레그램에서 `@BotFather` → `/newbot` → **봇 토큰** 받기 → `TELEGRAM_BOT_TOKEN`
2. 승인 담당자들이 있는 그룹을 만들고 봇을 초대 (혹은 봇과 1:1 대화).
3. 그룹에서 아무 메시지나 보낸 뒤 브라우저로
   `https://api.telegram.org/bot<토큰>/getUpdates` 열기 → `"chat":{"id": -100…}` 값 → `TELEGRAM_CHAT_ID`
   - 그룹에서 쓰려면 BotFather `/setprivacy` → **Disable** (캡션 수정 답장을 봇이 읽기 위해)
   - 이 채팅방 외의 버튼/메시지는 무시하므로, 승인 권한 = 이 방의 멤버입니다.

### ③ 인스타그램 게시 토큰 (Instagram API with Instagram Login)
1. 인스타 계정을 **프로페셔널 계정**으로 전환 (설정 → 계정 유형).
2. https://developers.facebook.com → 앱 만들기 → 유형 **비즈니스** → 제품 **Instagram** 추가
   → "Instagram 로그인을 통한 API 설정".
3. **액세스 토큰 생성**에서 CBS 인스타 계정을 추가·로그인 → 권한
   `instagram_business_basic`, `instagram_business_content_publish` 허용 → 토큰 발급.
   - 앱이 '개발 모드'여도, 앱 역할(관리자/테스터)에 등록된 본인 계정에는 게시할 수 있습니다.
4. 발급 토큰은 **장기 토큰(60일)** → `IG_ACCESS_TOKEN`
5. 계정 ID 확인: 브라우저로
   `https://graph.instagram.com/me?fields=user_id,username&access_token=<토큰>` → `user_id` → `IG_USER_ID`

### ④ Anthropic API 키
https://console.anthropic.com → API Keys → 발급 → `ANTHROPIC_API_KEY`
(키가 없으면 기사 앞부분 문장으로 단순 구성하는 대체 모드로 동작합니다.)

### ⑤ GitHub Secrets 등록
저장소 **Settings → Secrets and variables → Actions → New repository secret**

| 이름 | 값 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | ② 의 봇 토큰 |
| `TELEGRAM_CHAT_ID` | ② 의 채팅 ID |
| `IG_ACCESS_TOKEN` | ③ 의 장기 토큰 |
| `IG_USER_ID` | ③ 의 user_id |
| `ANTHROPIC_API_KEY` | ④ 의 키 |
| `GH_PAT` *(선택)* | 토큰 자동 갱신용. Fine-grained PAT, 이 저장소에 **Secrets: Read and write** 권한 |

### ⑥ 시작
**Actions 탭 → "CBS 크리스천노컷뉴스 → 인스타그램" → Run workflow**.
1~3분 뒤 텔레그램에 최신 기사 초안이 옵니다. 이후 10분마다 자동 실행됩니다.
특정 기사로 시험하려면 Run workflow 의 `article_id` 칸에 기사 번호(예: `6578013`)를 넣으세요.

---

## 3. 디자인·문구 바꾸기

- **색상·브랜드명·핸들**: `config.json` 의 `brand`
- **로고**: `assets/logo.png` (투명 배경 PNG, 가로형) 를 넣으면 텍스트 대신 로고가 표시됩니다.
- **폰트**: 기본은 Noto Sans KR. `assets/fonts/Pretendard-Bold.otf` 등(Regular/Medium/Bold/Black)을 넣으면 자동 사용.
- **릴스 배경음악**: `assets/bgm.mp3` 를 넣으면 사용 (저작권 확인된 음원만). 없으면 무음.
- **카드 장수**: `content.body_slides` (본문 카드 수, 표지·마무리 제외)
- **문구 스타일**: `src/summarizer.py` 의 `SYSTEM` 프롬프트
- 로컬에서 디자인만 확인: `pip install -r requirements.txt` 후 `python -m tests.sample_render` → `media/sample/`

## 3-1. 직접 만든 카드 게시하기 (manual/)

자동 생성 카드 대신, 따로 디자인한 카드를 같은 승인 절차로 올릴 때 씁니다.

1. 저장소의 `manual/` 아래에 새 폴더를 만듭니다 (예: `manual/2026-12-07_glion/`).
2. 그 폴더에 넣을 것
   - 카드 이미지 2~10장 (png/jpg). **파일 이름 순서대로** 게시됩니다 → `card_01`, `card_02` … 처럼 번호를 붙이세요.
   - `caption.txt` : 캡션과 해시태그 전체. 내용 그대로 게시됩니다 (자동 문구·출처 추가 없음).
   - `title.txt` *(선택)* : 텔레그램 미리보기에 표시할 제목 한 줄.
3. GitHub 웹에서 **Add file → Upload files** 로 끌어다 놓고 Commit 하면 바로 실행되어 텔레그램으로 미리보기가 옵니다.
4. **[카드뉴스 게시]** 를 누르면 다음 실행 때 캐러셀로 게시됩니다. 캡션은 기존과 같이 '답장'으로 고칠 수 있습니다.

- 이미지는 자동으로 JPEG 로 변환됩니다 (Instagram API 는 JPEG 만 지원).
- 한 번 처리한 폴더는 다시 처리하지 않습니다. 같은 카드를 다시 올리려면 폴더 이름을 바꾸세요.
- 문제가 있으면(장수 부족, caption.txt 없음 등) 텔레그램으로 실패 사유가 옵니다.

## 3-2. 페이스북 페이지 동시 게시 (선택)

Secrets 에 `FB_PAGE_TOKEN`(페이지 액세스 토큰, 권한 `pages_manage_posts`·`pages_read_engagement`)을 넣으면
텔레그램 **[카드뉴스 게시]** 한 번으로 인스타 캐러셀과 페이스북 페이지 다장 사진 게시물이 함께 올라갑니다.
- 게시 대상별로 완료 여부를 기록하므로, 한 곳만 실패하면 실패한 곳만 다시 시도합니다 (중복 게시 없음).
- 페이지 ID 는 토큰에서 자동 확인합니다. 필요하면 저장소 Variables 에 `FB_PAGE_ID` 지정.

## 4. 운영 메모

- **인스타 게시 한도**: API 게시는 24시간 50건(캐러셀 1건 = 1건). 실행당 새 기사 최대 3건(`max_new_per_run`).
- **지연**: GitHub 예약 실행은 혼잡 시 수 분 늦어질 수 있습니다. 승인 → 게시까지 보통 10~15분.
  바로 올리고 싶으면 승인 후 Actions 에서 Run workflow 를 눌러주세요.
- **토큰 만료(60일)**: `GH_PAT` 를 등록하면 30일마다 자동 연장됩니다. 없으면 50일째 텔레그램으로 알림 → ③ 다시 진행.
- **미디어 보관**: 생성 파일은 14일 후 자동 삭제 (`media.keep_days`).
- **사이트 구조가 바뀌면**: 목록에서 기사를 못 찾으면 Actions 로그에 경고가 남습니다. `src/scraper.py` 의 선택자를 조정하세요.
- **AI 생성 표시**: 카드 문구는 AI 가 기사를 요약한 것이므로, 게시 전 반드시 사람이 사실관계를 확인하는 현재 승인 구조를 유지하길 권장합니다.

## 5. 파일 구조

```
main.py                     실행 진입점 (run / article <id> / local <id> / manual)
manual/<폴더>/               직접 만든 카드 묶음 (이미지 + caption.txt)
config.json                 소스·브랜드·콘텐츠 설정
src/scraper.py              새 기사 감지·본문 파싱
src/summarizer.py           Claude 로 카드 문구·캡션 생성
src/render_cards.py         카드 이미지 렌더링 (Pillow)
src/render_reels.py         릴스 영상 렌더링 (ffmpeg)
src/telegram_bot.py         미리보기·승인 버튼
src/instagram.py            Instagram Graph API 게시
src/facebook.py             Facebook 페이지 게시
src/media_host.py           공개 URL (GitHub Pages)
.github/workflows/news2insta.yml   10분 주기 실행
state/state.json            (자동 생성) 처리 이력
media/<기사ID>/              (자동 생성) 카드·릴스 파일
tests/                      오프라인 테스트
```
