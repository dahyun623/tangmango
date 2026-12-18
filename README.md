# tangmango

탕망고 포켓몬 카드 소식 카드뉴스를 인스타그램·스레드에 올리는 저장소.

- `posts/<이름>/` 에 슬라이드(`01.jpg`…)와 `caption.txt`, `threads.txt`가 올라오면 **카드뉴스 게시** 워크플로가 실행됨
- 실행 화면에서 미리보기를 보고 **Review deployments → Approve and deploy** 를 누르면 게시, **Reject** 하면 취소
- **연결 확인** 워크플로는 토큰이 살아 있는지만 확인함 (게시 안 함)

필요한 Secrets (Settings → Secrets and variables → Actions):
`IG_TOKEN`, `IG_USER_ID`, `THREADS_TOKEN`
