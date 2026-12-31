"""Small helpers for the Instagram (Unified Login) and Threads APIs. Standard library only."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

FB_GRAPH = "https://graph.facebook.com/v25.0"
THREADS_GRAPH = "https://graph.threads.net/v1.0"


class ApiError(RuntimeError):
    pass


def _request(method, url, params):
    data = None
    if method == "GET":
        url = url + "?" + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            err = json.loads(body).get("error", body)
        except ValueError:
            err = body
        raise ApiError(f"{method} {url.split('?')[0]} -> HTTP {e.code}: {err}") from None


def get(url, **params):
    return _request("GET", url, params)


def post(url, **params):
    return _request("POST", url, params)


def env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"설정 값 {name} 이(가) 비어 있어요. GitHub 저장소 Secrets에 넣어 주세요.")
    return value


# ---------- Instagram (graph.facebook.com, Business Integration System User token) ----------

def ig_wait_ready(container_id, token, tries=30, delay=5):
    for _ in range(tries):
        status = get(f"{FB_GRAPH}/{container_id}", fields="status_code", access_token=token).get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise ApiError(f"Instagram 컨테이너 {container_id} 상태: {status}")
        time.sleep(delay)
    raise ApiError(f"Instagram 컨테이너 {container_id} 가 제시간에 준비되지 않았어요")


def ig_find(ig_user_id, token, caption):
    """최근 게시물 가운데 글이 똑같은 것의 id. 없으면 None."""
    same = lambda s: " ".join((s or "").split())
    rows = get(f"{FB_GRAPH}/{ig_user_id}/media", fields="id,caption", limit="12", access_token=token).get("data", [])
    return next((r["id"] for r in rows if same(r.get("caption")) == same(caption)), None)


def ig_media_publish(ig_user_id, token, container_id, caption):
    """게시한다. 인스타그램은 막혔다고(403) 답하고도 실제로는 올려 두는 일이 있어서(2026-12-29에 확인), 실패하면 목록을 보고 정한다."""
    try:
        return post(f"{FB_GRAPH}/{ig_user_id}/media_publish", creation_id=container_id, access_token=token)["id"]
    except ApiError as e:
        for wait in (20, 60):
            time.sleep(wait)
            found = ig_find(ig_user_id, token, caption)
            if found:
                print(f"인스타그램이 오류로 답했지만 실제로는 올라가 있음: {found} / {e}")
                return found
        raise


def ig_publish_carousel(ig_user_id, token, image_urls, caption):
    found = ig_find(ig_user_id, token, caption)
    if found:  # 같은 글을 두 번 올리지 않는다
        print(f"인스타그램에 이미 올라가 있어서 다시 올리지 않음: {found}")
        return found
    children = []
    for url in image_urls:
        res = post(f"{FB_GRAPH}/{ig_user_id}/media", image_url=url, is_carousel_item="true", access_token=token)
        children.append(res["id"])
    for cid in children:
        ig_wait_ready(cid, token)
    carousel = post(
        f"{FB_GRAPH}/{ig_user_id}/media",
        media_type="CAROUSEL",
        children=",".join(children),
        caption=caption,
        access_token=token,
    )["id"]
    ig_wait_ready(carousel, token)
    return ig_media_publish(ig_user_id, token, carousel, caption)


def ig_publish_image(ig_user_id, token, image_url, caption):
    """사진 한 장짜리 글. (인사 글처럼 넘겨 볼 것이 없을 때)"""
    found = ig_find(ig_user_id, token, caption)
    if found:  # 같은 글을 두 번 올리지 않는다
        print(f"인스타그램에 이미 올라가 있어서 다시 올리지 않음: {found}")
        return found
    box = post(f"{FB_GRAPH}/{ig_user_id}/media", image_url=image_url, caption=caption, access_token=token)["id"]
    ig_wait_ready(box, token)
    return ig_media_publish(ig_user_id, token, box, caption)


# ---------- Threads (graph.threads.net) ----------

def threads_me(token):
    return get(f"{THREADS_GRAPH}/me", fields="id,username", access_token=token)


def threads_wait_ready(container_id, token, tries=36, delay=5):
    """스레드 컨테이너가 처리 완료(FINISHED)될 때까지 기다린다."""
    for _ in range(tries):
        res = get(f"{THREADS_GRAPH}/{container_id}", fields="status,error_message", access_token=token)
        status = res.get("status")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise ApiError(f"스레드 컨테이너 {container_id} 상태: {status} {res.get('error_message', '')}")
        time.sleep(delay)
    raise ApiError(f"스레드 컨테이너 {container_id} 가 {tries * delay}초 안에 준비되지 않았어요")


def threads_publish_carousel(token, image_urls, text):
    user_id = threads_me(token)["id"]
    children = []
    for url in image_urls:
        res = post(
            f"{THREADS_GRAPH}/{user_id}/threads",
            media_type="IMAGE",
            image_url=url,
            is_carousel_item="true",
            access_token=token,
        )
        children.append(res["id"])
    for cid in children:  # 사진이 다 처리된 뒤에 묶어야 한다
        threads_wait_ready(cid, token)
    carousel = post(
        f"{THREADS_GRAPH}/{user_id}/threads",
        media_type="CAROUSEL",
        children=",".join(children),
        text=text,
        access_token=token,
    )["id"]
    time.sleep(10)
    threads_wait_ready(carousel, token)
    published = post(f"{THREADS_GRAPH}/{user_id}/threads_publish", creation_id=carousel, access_token=token)
    return published["id"]


def threads_publish_image(token, image_url, text):
    """사진 한 장짜리 글."""
    user_id = threads_me(token)["id"]
    box = post(f"{THREADS_GRAPH}/{user_id}/threads", media_type="IMAGE", image_url=image_url, text=text, access_token=token)["id"]
    threads_wait_ready(box, token)
    return post(f"{THREADS_GRAPH}/{user_id}/threads_publish", creation_id=box, access_token=token)["id"]
