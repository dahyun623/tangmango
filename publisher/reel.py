"""탕망고 쇼츠를 인스타그램 릴스로 올린다. 같은 번호는 두 번 올리지 않는다.

PC가 'reels' 릴리스에 <번호>.mp4 와 <번호>.json({"caption", "ai", "after"})을 넣어 둔다. after는 유튜브에 공개되는 시각(UTC)이다.
PC가 넣자마자 이 작업을 부르면, 그 시각까지 기다렸다가 먼저 공개된 것부터 올리고 다 올리면 끝난다. 유튜브와 거의 같이 올라간다(2026-12-29에 다현이 정함).
깃허브의 예약 실행(schedule)은 이 저장소에서 거의 돌지 않아서 쓰지 않는다. 한 번에 5시간쯤 기다리고, 더 남았으면 자기를 다시 부른다.
짧은 시간에 여러 개를 올리면 인스타그램이 스팸으로 볼 수 있어서(2026-12-29에 겪음):
  - 마지막 게시물에서 1시간이 지날 때까지 기다린다.
  - 카드뉴스가 올라가는 오후 6시 바로 앞뒤(17:15~18:10)에는 쉰다.
  - 막히면 12시간, 다른 오류면 2시간 쉬었다가 다시 한다. 한 영상에 세 번까지.
번호(NO)와 NOW=true 를 주고 부르면 그 영상을 바로 올린다. 손으로 할 때만 쓴다.
끝나면 <번호>.done.json({"id", "url"})을 남기고 영상은 지운다. <번호>.box.json 은 이미 올라갔는지 확인하는 데 쓴다.
먼데이 앱이 읽는 결과는 릴리스 설명에 JSON으로 적는다: {"done": {번호: 주소}, "fail": {번호: 이유}, "tries": {번호: 횟수}, "hold": 쉬는 시각}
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
GAP = dt.timedelta(minutes=60)
KST = dt.timezone(dt.timedelta(hours=9))
QUIET = ((17, 15), (18, 10))  # 카드뉴스 자리
BLOCK = "2207051"  # 인스타그램이 스팸으로 보고 게시를 막았을 때의 번호
STAY = dt.timedelta(hours=5, minutes=10)  # 깃허브 작업은 6시간이면 끊긴다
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
    d = {**{k: d.get(k, {}) for k in ("done", "fail", "tries")}, "hold": d.get("hold", "")}
    if change:
        change(d)
        gh("edit", TAG, "--notes", json.dumps(d, ensure_ascii=False))
    return d


def now():
    return dt.datetime.now(dt.timezone.utc)


def when(t):
    return dt.datetime.fromisoformat(t.replace("Z", "+00:00"))


def next_up():
    """차례에서 유튜브에 가장 먼저 공개되는 (시각, 번호). 아직 공개 전인 것도 준다. 세 번 실패한 것은 건너뛴다."""
    assets = json.loads(gh("view", TAG, "--json", "assets").stdout)["assets"]
    have, tries, line = {a["name"] for a in assets}, note()["tries"], []
    for a in assets:
        m = re.fullmatch(r"(\d{2,3})\.mp4", a["name"])
        if m and f"{m[1]}.json" in have and f"{m[1]}.done.json" not in have and tries.get(m[1], 0) < 3:
            t = json.loads(pull(f"{m[1]}.json").read_text(encoding="utf-8")).get("after") or a["createdAt"]
            line.append((when(t), m[1]))
    return min(line, default=None)


def rest(user, token):
    """언제까지 쉬어야 하나. (시각, 이유). 올려도 되면 None."""
    hold = note()["hold"]
    if hold and when(hold) > now():
        return when(hold), "지난번에 못 올려서 쉬는 중"
    k = now().astimezone(KST)
    if QUIET[0] <= (k.hour, k.minute) < QUIET[1]:
        return k.replace(hour=QUIET[1][0], minute=QUIET[1][1], second=0), "카드뉴스가 올라가는 시간"
    last = api.get(f"{api.FB_GRAPH}/{user}/media", fields="timestamp", limit="1", access_token=token).get("data", [])
    if last:
        t = dt.datetime.strptime(last[0]["timestamp"], "%Y-%m-%dT%H:%M:%S%z") + GAP
        if t > now():
            return t, "앞 게시물과 1시간 띄우기"
    return None


def again():
    """기다릴 시간이 더 남았으면 같은 작업을 새로 부른다."""
    r = subprocess.run(["gh", "api", "-X", "POST", f"repos/{os.environ['REPO']}/actions/workflows/reels.yml/dispatches", "-f", "ref=main"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("::error::다음 차례를 부르지 못함: " + r.stderr.strip()[:200])


def queue(user, token):
    """차례가 빌 때까지 기다리며 하나씩 올린다."""
    end, said, bad = now() + STAY, "", 0
    while now() < end:
        try:
            nxt = next_up()
            if not nxt:
                return print("기다리는 릴스 없음")
            until, no = nxt
            why = "유튜브 공개를 기다림"
            if until <= now():
                until, why = rest(user, token) or (None, "")
            if not until:
                send(no, user, token)
                bad = 0
                continue
            line = f"{no}번: {until.astimezone(KST):%m-%d %H:%M}까지 {why}"
            if line != said:
                print(line, flush=True)
                said = line
            time.sleep(min(max((until - now()).total_seconds(), 0) + 5, 600))  # 그사이 새로 들어온 것도 10분마다 본다
            bad = 0
        except (api.ApiError, OSError, KeyError, ValueError) as e:
            bad += 1
            print(f"확인이 끊김({bad}번째): {e}", flush=True)
            if bad >= 10:
                break
            time.sleep(120)
    again()
    print("더 기다려야 해서 다음 작업에 넘김")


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


def send(no, user, token, dry=False):
    """한 개를 올린다. 못 올리면 이유와 쉬는 시각을 적고 False."""
    have = names()
    if f"{no}.done.json" in have:
        print("이미 올린 릴스예요")
        return True
    try:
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
        if media and dry:
            print(f"인스타그램에 이미 올라가 있는 릴스예요: {media}")
            return True
        if not media:
            params = {"media_type": "REELS", "video_url": address(f"{no}.mp4"), "share_to_feed": "true",
                      "caption": meta["caption"], "access_token": token}
            if meta.get("ai"):
                params["is_ai_generated"] = "true"
            box = api.post(f"{api.FB_GRAPH}/{user}/media", **params)["id"]
            api.ig_wait_ready(box, token, tries=60, delay=10)
            if dry:
                print("시험 통과: 인스타그램이 영상을 받았어요. 게시는 하지 않았어요")
                return True
            push(f"{no}.box.json", {"id": box})
            media = api.ig_media_publish(user, token, box, meta["caption"])
    except (api.ApiError, OSError, KeyError, ValueError) as e:
        print(f"::error::릴스 게시 실패: {e}", flush=True)
        if dry:
            return False
        blocked = BLOCK in str(e)
        why = "인스타그램이 잠깐 게시를 막았어요" if blocked else "인스타그램에 올리지 못했어요"

        def fail(d):
            d["tries"][no] = n = d["tries"].get(no, 0) + 1
            d["hold"] = (now() + dt.timedelta(hours=12 if blocked else 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
            d["fail"][no] = why + (f" · {12 if blocked else 2}시간 뒤에 다시 올려요" if n < 3 else " · 세 번 해 봤는데 안 돼서 멈췄어요")
        note(fail)
        return False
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
        d["done"][no] = url or "https://www.instagram.com/tangmango_card/"
        d["fail"].pop(no, None)
        d["tries"].pop(no, None)
    note(done)
    for name in (f"{no}.mp4", f"{no}.json", f"{no}.box.json"):
        gh("delete-asset", TAG, name, "-y", ok=True)
    print(f"릴스 게시 완료: {url or media}", flush=True)
    return True


def main():
    no, dry = os.environ.get("NO", ""), os.environ.get("DRY") == "true"
    user, token = api.env("IG_USER_ID"), api.env("IG_TOKEN")
    if not (no and (dry or os.environ.get("NOW") == "true")):  # 번호만 주면 차례대로
        return queue(user, token)
    if not re.fullmatch(r"\d{2,3}", no):
        sys.exit("번호가 이상해요")
    if not send(no, user, token, dry):
        sys.exit(1)


if __name__ == "__main__":
    main()
