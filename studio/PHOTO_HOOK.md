# 표지 사진 자리 (`studio/fetch_photo.py`)

GitHub Actions 「카드뉴스 만들기·게시」는 카드뉴스를 그리기 직전에 `studio/fetch_photo.py` 가 **있으면** 실행한다.
이 파일은 다현이 직접(또는 Codex로) 만든다. 없으면 이 단계는 건너뛰고 아이콘 표지로 만든다.

## 규칙
- 실행: `python3 studio/fetch_photo.py studio/drafts/<slug>.json` (Python 3.12, 저장소 맨 위 폴더에서 실행)
- 입력: 원고 JSON. `slug`, `links`(원문 주소 목록, 첫 번째가 가장 중요한 원문), `sources`, `caption` 등이 들어 있다.
- 결과: 사진 한 장을 `studio/photos/<slug>.jpg` 로 저장한다 (`.png`, `.webp` 도 된다). 폴더는 미리 만들어져 있다.
- 사진 출처 문구를 직접 정하고 싶으면 `studio/photos/<slug>.txt` 첫 줄에 적는다 (예: `사진: 포켓몬코리아`). 없으면 원고의 `photo_credit`, 그것도 없으면 `sources` 로 만든다.
- 사진을 못 구하면 아무것도 저장하지 않고 끝내면 된다. 실패해도 카드뉴스는 사진 없이 만들어진다.
- 쓸 수 있는 패키지: 파이썬 기본 라이브러리, `pillow`, `playwright` (필요한 게 더 있으면 파일 안에서 설치).
- 토큰·비밀값은 쓰지 않는다.

## 직접 사진을 넣고 싶을 때
`studio/photos/<slug>.jpg` 를 원고보다 먼저(또는 같은 커밋에) 올려 두면, `fetch_photo.py` 없이도 그 사진이 표지에 들어간다.
