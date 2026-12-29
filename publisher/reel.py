"""탕망고 쇼츠를 인스타그램 릴스로 올린다. 같은 번호는 두 번 올리지 않는다.

PC가 'reels' 릴리스에 <번호>.mp4 와 <번호>.json({"caption", "ai"})을 넣어 두면, 매일 밤 9시쯤 먼저 넣은 것부터 하나만 올린다.
짧은 시간에 여러 개를 올리면 인스타그램이 스팸으로 보고 게시를 막는다(2026-12-29에 겪음). 그래서 하루 하나이고,
마지막 게시물에서 3시간이 안 지났으면 기다렸다가 올린다. 막히면 바로 다시 하지 않고 다음 날 한 번 더 한다.
번호(NO)와 NOW=true 를 주고 부르면 그 영상을 바로 올린다. 손으로 할 때만 쓴다.
끝나면 <번호>.done.json({"id", "url"})을 남기고 영상은 지운다. <번호>.box.json 은 이미 올라갔는지 확인하는 데 쓴다.
먼데이 앱이 읽는 결과는 릴리스 설명에 JSON으로 적는다: {"done": {번호: 주소}, "fail": {번호: 이유}, "tries": {번호: 횟수}}
"""
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import meta_api as api

TAG = "reels"
GAP = dt.timedelta(hours=3)
BLOCK = "2207051"  # 인스타그램이 스팸으로 보고 게시를 막았을 때의 번호
TMP = pathlib.Path(tempfile.mkdtemp())


def gh(*args, ok=False):
    r = subprocess.run(["gh", "release", *args, "-R", os.environ["REPO"]], capture_output=True, text=True)
    if r.returncode and not ok:
        raise api.ApiError("깃허브 파일 처리 실패: " + r.stderr.strip()[:200])
    return r


def names():
    return {a["name"] for a in json.loads(gh("view", TAG, "--json", "assets").stdout)["assets"]}


def note(change=None):
    """앱이 읽는 결과를 읽거나 고친다."""
    body = json.loads(gh("view", TAG, "--json", "body").stdout)["body"]
    try:
        d = json.loads(body)
    except ValueError:
        d = {}
    d = {k: d.get(k, {}) for k in ("done", "fail", "tries")}
    if change:
        change(d)
        gh("edit", TAG, "--notes", json.dumps(d, ensure_ascii=False))
    return d


def next_up():
    """차례가 된 번호. 세 번 실패한 것은 건너뛴다."""
    assets = json.loads(gh("view", TAG, "--json", "assets").stdout)["assets"]
    have, tries = {a["name"] for a in assets}, note()["tries"]
    for a in sorted(assets, key=lambda a: a["createdAt"]):
        m = re.fullmatch(r"(\d{2,3})\.mp4", a["name"])
        if m and f"{m[1]}.json" in have and f"{m[1]}.done.json" not in have and tries.get(m[1], 0) < 3:
            return m[1]


def breathe(user, token):
    """마지막 게시물에서 GAP이 지날 때까지 기다린다."""
    last = api.get(f"{api.FB_GRAPH}/{user}/media", fields="timestamp", limit="1", access_token=token).get("data", [])
    if last:
        ago = dt.datetime.now(dt.timezone.utc) - dt.datetime.strptime(last[0]["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if ago < GAP:
            print(f"마지막 게시물에서 {ago.seconds // 60}분 지남. 3시간이 될 때까지 기다림", flush=True)
            time.sleep((GAP - ago).total_seconds())


def pull(name):
    gh("download", TAG, "-p", name, "-D", str(TMP), "--clobber")
    return TMP / name


def push(name, data):
    (TMP / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    gh("upload", TAG, str(TMP / name), "--clobber")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def address(name):
    """인스타그램이 영상을 가져갈 공개 주소. 깃허브 주소는 한 번 옮겨 가므로, 옮겨 간 곳을 바로 알려 준다.
    파일을 직접 보내는 방법(rupload)은 30초 남짓에 끊겨서 쓰지 않는다(2026-12-28에 확인)."""
    url = f"https://github.com/{os.environ['REPO']}/releases/download/{TAG}/{name}"
    try:
        urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, method="HEAD"), timeout=60)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location", "").startswith("https://"):
            return e.headers["Location"]
        raise api.ApiError(f"영상 주소를 열 수 없음 HTTP {e.code}") from None
    return url


def main():
    no = os.environ.get("NO", "")
    queued = not no
    if no and os.environ.get("NOW") != "true" and os.environ.get("DRY") != "true":
        return print(f"{no}번은 밤 9시쯤 차례대로 올라가요")
    if queued:
        no = next_up()
        if not no:
            return print("기다리는 릴스 없음")
    if not re.fullmatch(r"\d{2,3}", no):
        sys.exit("번호가 이상해요")
    user, token = api.env("IG_USER_ID"), api.env("IG_TOKEN")
    have = names()
    if f"{no}.done.json" in have:
        return print("이미 올린 릴스예요")
    try:
        if queued:
            breathe(user, token)
        box = json.loads(pull(f"{no}.box.json").read_text())["id"] if f"{no}.box.json" in have else None
        if box:
            state = api.get(f"{api.FB_GRAPH}/{box}", fields="status_code", access_token=token).get("status_code")
            box = state == "PUBLISHED"
        if not {f"{no}.mp4", f"{no}.json"} <= have:
            raise api.ApiError("영상이나 글이 없어요")
        meta = json.loads(pull(f"{no}.json").read_text(encoding="utf-8"))
        media = api.ig_find(user, token, meta["caption"])  # 지난번에 오류가 났어도 올라가 있을 수 있다
        if box and not media:
            raise api.ApiError("지난번에 이미 올라간 것 같아요. 인스타그램에서 확인해 주세요")
        if media and os.environ.get("DRY") == "true":
            return print(f"인스타그램에 이미 올라가 있는 릴스예요: {media}")
        if not media:
            params = {"media_type": "REELS", "video_url": address(f"{no}.mp4"), "share_to_feed": "true",
                      "caption": meta["caption"], "access_token": token}
            if meta.get("ai"):
                params["is_ai_generated"] = "true"
            box = api.post(f"{api.FB_GRAPH}/{user}/media", **params)["id"]
            api.ig_wait_ready(box, token, tries=60, delay=10)
            if os.environ.get("DRY") == "true":
                return print("시험 통과: 인스타그램이 영상을 받았어요. 게시는 하지 않았어요")
            push(f"{no}.box.json", {"id": box})
            media = api.ig_media_publish(user, token, box, meta["caption"])
    except (api.ApiError, OSError, KeyError, ValueError) as e:
        print(f"::error::릴스 게시 실패: {e}")
        if os.environ.get("DRY") == "true":
            sys.exit(1)
        why = "인스타그램이 잠깐 게시를 막았어요" if BLOCK in str(e) else "인스타그램에 올리지 못했어요"

        def fail(d):
            d["tries"][no] = n = d["tries"].get(no, 0) + 1
            d["fail"][no] = why + (" · 내일 밤에 다시 올려요" if n < 3 else " · 세 번 해 봤는데 안 돼서 멈췄어요")
        note(fail)
        sys.exit(1)
    url = ""
    for _ in range(5):  # 주소를 못 받아도 게시는 된 것이다
        try:
            url = api.get(f"{api.FB_GRAPH}/{media}", fields="permalink", access_token=token).get("permalink", "")
        except api.ApiError:
            pass
        if url:
            break
        time.sleep(5)
    push(f"{no}.done.json", {"id": media, "url": url, "ai": bool(meta.get("ai"))})

    def done(d):
        d["done"][no] = url or "https://www.instagram.com/tangmango/"
        d["fail"].pop(no, None)
        d["tries"].pop(no, None)
    note(done)
    for name in (f"{no}.mp4", f"{no}.json", f"{no}.box.json"):
        gh("delete-asset", TAG, name, "-y", ok=True)
    print(f"릴스 게시 완료: {url or media}")


if __name__ == "__main__":
    main()
