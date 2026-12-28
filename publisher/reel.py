"""탕망고 쇼츠를 인스타그램 릴스로 올린다. 같은 번호는 두 번 올리지 않는다.

PC가 'reels' 릴리스에 <번호>.mp4 와 <번호>.json({"caption", "ai"})을 넣고 이 작업을 부른다.
끝나면 <번호>.done.json({"id", "url"})을, 실패하면 <번호>.fail.json({"why"})을 남기고 영상은 지운다.
<번호>.box.json 은 게시 직전에 끊겼을 때 이미 올라갔는지 확인하는 데 쓴다.
"""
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
RUPLOAD = "https://rupload.facebook.com/ig-api-upload/" + api.FB_GRAPH.rsplit("/", 1)[1]
TMP = pathlib.Path(tempfile.mkdtemp())


def gh(*args, ok=False):
    r = subprocess.run(["gh", "release", *args, "-R", os.environ["REPO"]], capture_output=True, text=True)
    if r.returncode and not ok:
        raise api.ApiError("깃허브 파일 처리 실패: " + r.stderr.strip()[:200])
    return r


def names():
    return {a["name"] for a in json.loads(gh("view", TAG, "--json", "assets").stdout)["assets"]}


def pull(name):
    gh("download", TAG, "-p", name, "-D", str(TMP), "--clobber")
    return TMP / name


def push(name, data):
    (TMP / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    gh("upload", TAG, str(TMP / name), "--clobber")


def send(box, token, video):
    """영상 파일을 인스타그램 서버로 보낸다."""
    size = video.stat().st_size
    with open(video, "rb") as f:
        req = urllib.request.Request(f"{RUPLOAD}/{box}", data=f, method="POST", headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
            "Content-Length": str(size), "Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                res = json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raise api.ApiError(f"영상 보내기 실패 HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
    if not res.get("success"):
        raise api.ApiError(f"영상 보내기 실패: {str(res)[:300]}")


def main():
    no = os.environ["NO"]
    if not re.fullmatch(r"\d{2,3}", no):
        sys.exit("번호가 이상해요")
    user, token = api.env("IG_USER_ID"), api.env("IG_TOKEN")
    have = names()
    if f"{no}.done.json" in have:
        return print("이미 올린 릴스예요")
    try:
        box = json.loads(pull(f"{no}.box.json").read_text())["id"] if f"{no}.box.json" in have else None
        if box:
            state = api.get(f"{api.FB_GRAPH}/{box}", fields="status_code", access_token=token).get("status_code")
            if state == "PUBLISHED":
                raise api.ApiError("지난번에 이미 올라간 것 같아요. 인스타그램에서 확인해 주세요")
        if not {f"{no}.mp4", f"{no}.json"} <= have:
            raise api.ApiError("영상이나 글이 없어요")
        meta = json.loads(pull(f"{no}.json").read_text(encoding="utf-8"))
        video = pull(f"{no}.mp4")
        params = {"media_type": "REELS", "upload_type": "resumable", "caption": meta["caption"], "access_token": token}
        if meta.get("ai"):
            params["is_ai_generated"] = "true"
        box = api.post(f"{api.FB_GRAPH}/{user}/media", **params)["id"]
        send(box, token, video)
        api.ig_wait_ready(box, token, tries=60, delay=10)
        if os.environ.get("DRY") == "true":
            return print("시험 통과: 인스타그램이 영상을 받았어요. 게시는 하지 않았어요")
        push(f"{no}.box.json", {"id": box})
        media = api.post(f"{api.FB_GRAPH}/{user}/media_publish", creation_id=box, access_token=token)["id"]
    except (api.ApiError, OSError, KeyError, ValueError) as e:
        print(f"::error::릴스 게시 실패: {e}")
        if os.environ.get("DRY") == "true":
            sys.exit(1)
        push(f"{no}.fail.json", {"why": str(e)[:300]})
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
    for name in (f"{no}.mp4", f"{no}.json", f"{no}.box.json", f"{no}.fail.json"):
        gh("delete-asset", TAG, name, "-y", ok=True)
    print(f"릴스 게시 완료: {url or media}")


if __name__ == "__main__":
    main()
