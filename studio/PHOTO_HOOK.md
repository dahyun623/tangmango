# 표지 사진 자리 (`studio/fetch_photo.py`)

GitHub Actions 「카드뉴스 만들기·게시」는 카드뉴스를 그리기 직전에 `studio/fetch_photo.py` 가 **있으면** 실행한다.
이 파일은 다현이 직접(또는 Codex로) 만든다. 없으면 이 단계는 건너뛰고 아이콘 표지로 만든다.

## 규칙
- 실행: `python3 studio/fetch_photo.py studio/drafts/<slug>.json` (Python 3.12, 저장소 맨 위 폴더에서 실행)
- 입력: 원고 JSON. `slug`, `links`(원문 주소 목록, 첫 번째가 가장 중요한 원문), `sources`, `caption` 등이 들어 있다.
- 결과 (모두 `studio/photos/` 안, `.png`·`.webp` 도 된다. 폴더는 미리 만들어져 있다):
  - 표지: `links` 첫 번째 주소의 사진 → `<slug>.jpg`
  - 장마다: `slides[i]` 에 `photo_page` 가 있으면 그 페이지의 사진 → `<slug>-<NN>.jpg` (NN 은 표지를 01로 센 두 자리 장 번호. 예: 두 번째 장은 `<slug>-02.jpg`)
  - list 장의 줄마다: `slides[i].rows[r]` 에 `photo_page` 가 있으면 → `<slug>-<NN>-<r>.jpg` (r 은 1부터. 예: 두 번째 장의 첫 줄은 `<slug>-02-1.jpg`)
    - 한 목록에서 여러 줄이 같은 `photo_page` 를 가리키면 그 줄들은 사진 대신 아이콘으로 그린다 (같은 사진이 줄마다 반복되지 않게)
  - 그 사진의 출처 문구를 따로 정하려면 같은 이름의 `.txt` 첫 줄에 적는다 (예: `<slug>-02.txt`).
- 사진 출처 문구를 직접 정하고 싶으면 `studio/photos/<slug>.txt` 첫 줄에 적는다 (예: `사진: 포켓몬코리아`). 없으면 원고의 `photo_credit`, 그것도 없으면 `sources` 로 만든다.
- 신문사·언론사 기사 페이지의 사진은 쓰지 않는다 (다현 결정, 2026-12-29). 표지는 다음 `links` 주소에서 찾고, 그래도 없으면 아이콘으로 그린다.
- 사진을 못 구한 자리는 저장하지 않고 넘어가면 된다. 그 자리는 아이콘으로 그려지고, 나머지는 그대로 만들어진다.
- 쓸 수 있는 패키지: 파이썬 기본 라이브러리, `pillow`, `playwright` (필요한 게 더 있으면 파일 안에서 설치).
- 토큰·비밀값은 쓰지 않는다.

## 직접 사진을 넣고 싶을 때
`studio/photos/<slug>.jpg` 를 원고보다 먼저(또는 같은 커밋에) 올려 두면, `fetch_photo.py` 없이도 그 사진이 표지에 들어간다.
