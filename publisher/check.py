"""Check that both tokens work, without posting anything. Prints account names only, never tokens."""
import sys

import meta_api as api

ok = True

try:
    me = api.threads_me(api.env("THREADS_TOKEN"))
    print(f"스레드 연결 OK: @{me.get('username')} (id {me.get('id')})")
except (api.ApiError, SystemExit) as e:
    ok = False
    print(f"::error::스레드 연결 실패: {e}")

try:
    ig = api.get(f"{api.FB_GRAPH}/{api.env('IG_USER_ID')}", fields="username", access_token=api.env("IG_TOKEN"))
    print(f"인스타그램 연결 OK: @{ig.get('username')}")
except (api.ApiError, SystemExit) as e:
    ok = False
    print(f"::error::인스타그램 연결 실패: {e}")

# 릴스에 붙일 수 있는 음악을 찾아지는지 본다 (읽기만. 안 돼도 실패로 치지 않는다)
for kind, word in (("music", ""), ("music", "lofi"), ("music", "pokemon"), ("original_sound", "")):
    try:
        q = {"search_query": word} if word else {}
        r = api.get(f"{api.FB_GRAPH}/ig_audio", audio_type=kind, user_id=api.env("IG_USER_ID"), access_token=api.env("IG_TOKEN"), **q)
        items = r.get("data") or r.get("audio") or next((v for v in r.values() if isinstance(v, list)), [])
        print("답 모양:", {k: type(v).__name__ for k, v in r.items()}, str(items[:1] or r)[:500])
        print(f"음악 찾기 OK ({kind} {word or '유행'}): {len(items)}개", [(a.get("display_artist"), a.get("title"), a.get("duration_in_ms")) for a in items[:5]])
    except (api.ApiError, SystemExit) as e:
        print(f"음악 찾기 안 됨 ({kind} {word or '유행'}): {e}")

sys.exit(0 if ok else 1)
