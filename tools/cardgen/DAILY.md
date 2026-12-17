# 매일 카드뉴스 제작 절차 (Claude 예약 작업용)

오전 7시(KST) GitHub Actions `digest` 가 최신 기사 2~3건을 `inbox/<기사ID>/` 에 모아 둔다
(article.json, photo.jpg, photo1~4.jpg = 본문 사진). 이 문서는 그 다음 단계다.

1. `git pull` 후 `inbox/*/article.json` 확인. 비어 있으면
   `gh api -X POST repos/crosscbs-lang/CROSS/actions/workflows/news2insta.yml/dispatches -f ref=main -f 'inputs[article_id]=digest'`
   로 수집을 돌리고 약 3분 뒤 다시 pull. 그래도 없으면 텔레그램 알림은 봇이 이미 보냈으므로 종료.
2. 기사마다 article.json 의 **본문 사실만** 사용해 spec.json 작성 (render.py 상단 설명 참고):
   - [새로 나온 책] 등은 표지 kicker·sub 에 '기독교 신간', '크리스천' 처럼 대상이 드러나게.
   - cover(kicker·제목 2~3줄·sub, 사람이 나온 현장 사진이 있으면 photo) → text 2~4장(숫자는 stats) →
     인용이 있으면 quote 1~2장(이름·직함은 기사 표기 그대로, "소속 + 이름 + 직함" 한 줄만, role(이름 밑 작은 글씨)은 넣지 않음; 행사 참석자 같은 일반 사진은 표지·끝 페이지에 쓰지 않음) → end(사진).
   - 본문 사진이 없거나 부족하면(예: [새로 나온 책]) 내장 브라우저로 youtube.com/watch?v=<extra.youtube[0]> 를 열어
     광고가 끝난 뒤 video 를 canvas 에 그려 스크린샷으로 장면을 캡처한다(CBS NEWS 로고·자막 영역은 잘라낸다). text 슬라이드에 photo 사용 가능.
   - 사진은 반드시 눈으로 확인: 로고·그래픽뿐이면 cover 는 사진 없이, 그래픽은 end 썸네일로만.
   - 표지는 영상 캡처 사진을 꽉 차게(cover 에 "clear": true, 푸른 필터 없음). 행사 참석자 사진 대신 건물·풍경·주인공 얼굴 장면.
   - spec 최상위에 "tone_from": "<표지 사진>" 을 넣어 남색 페이지(발언·끝)를 표지 사진에서 뽑은 색으로.
   - text 슬라이드 사진은 크게(photo_h 480 안팎, 화면 절반 느낌). 대신 본문은 짧게 2문장.
   - 발언(quote) 앞 text 장 마지막 문장은 발언자를 소개하며 이어 준다: "~를 이어오고 있는 [소속] [이름] [직함]은 ~라고 말했습니다."
   - 소속은 줄이지 않는다(기장 → 한국기독교장로회). 장로교 교단은 '대한예수교장로회 통합총회'처럼 교단명까지 쓴다.
   - "무엇을 위해", "왜 바뀌었나"가 문장 안에서 드러나게 쓴다(맥락 없는 '변화가 나타났다' 금지).
   - 기사에 없는 내용·과장 금지, 오탈자는 바로잡되 의미는 그대로.
3. `python tools/cardgen/render.py spec.json out/` 로 렌더 → 결과 그리드를 직접 보고 넘침·잘림 확인.
4. `manual/<YYYY-MM-DD>_<기사ID>/` 에 card_*.png, caption.txt, title.txt(기사 제목)만 넣는다.
   캡션(인스타에는 주소 줄이 자동으로 빠지고, 페이스북에는 그대로 올라감): 도입 한 줄(이모지 1개) / 요약 2문단 / "👉 자세한 기사는 프로필 링크에서" / "▶ 풀영상은 유튜브 'CBS크리스천노컷뉴스' 채널에서 확인할 수 있어요"(인스타는 캡션 링크가 안 눌리므로) /
   "🎬 영상: https://youtu.be/<extra.youtube[0]>"(있을 때) / "🔗 기사 원문: <url>" / 해시태그 8~10개(#CBS #크리스천노컷뉴스 포함).
5. `git rm -r inbox/<기사ID>` 후 커밋·푸시 → push 트리거로 봇이 텔레그램 승인 요청을 보낸다.
   **게시는 반드시 사람이 텔레그램에서 승인.** Claude 는 게시 버튼을 대신 누르지 않는다.
