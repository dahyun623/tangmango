"""글마다 조회수와 반응을 읽어서 보여 준다. 아무것도 올리거나 바꾸지 않는다. 토큰은 출력하지 않는다."""
import meta_api as api


def views(url, token, metric):
    try:
        got = api.get(url + "/insights", metric=metric, access_token=token)
        return {d["name"]: (d.get("values") or [{}])[0].get("value", (d.get("total_value") or {}).get("value")) for d in got.get("data", [])}
    except api.ApiError as e:
        return {"못 읽음": str(e)[:160]}


def show(name, rows, base, token, metric, text):
    print(f"\n[{name}] {len(rows)}개")
    for r in rows:
        v = views(f"{base}/{r['id']}", token, metric)
        line = (r.get(text) or "").split("\n")[0][:32]
        print(f"{r.get('timestamp', '')[:16]} | {r.get('media_product_type') or r.get('media_type')} | {line} | {v}")
        if "못 읽음" in v:
            print("권한이 없어 여기서 멈춤")
            break


try:
    t = api.env("THREADS_TOKEN")
    rows = api.get(f"{api.THREADS_GRAPH}/me/threads", fields="id,text,timestamp,media_type", limit="50", access_token=t)["data"]
    show("스레드", rows, api.THREADS_GRAPH, t, "views,likes,replies,reposts,quotes", "text")
except (api.ApiError, KeyError) as e:
    print("스레드 목록을 읽지 못함:", e)

try:
    t, u = api.env("IG_TOKEN"), api.env("IG_USER_ID")
    me = api.get(f"{api.FB_GRAPH}/{u}", fields="followers_count,media_count", access_token=t)
    print("\n인스타 팔로워", me.get("followers_count"), "게시물", me.get("media_count"))
    rows = api.get(f"{api.FB_GRAPH}/{u}/media", fields="id,caption,timestamp,media_product_type,like_count,comments_count,permalink", limit="50", access_token=t)["data"]
    print(f"[인스타] {len(rows)}개 (조회수는 권한이 없어 못 읽음)")
    for r in rows:
        print(r["timestamp"][:16], r.get("media_product_type"), (r.get("caption") or "").split("\n")[0][:32], "좋아요", r.get("like_count"), "댓글", r.get("comments_count"), r.get("permalink"), sep=" | ")
except (api.ApiError, KeyError) as e:
    print("인스타 목록을 읽지 못함:", e)
