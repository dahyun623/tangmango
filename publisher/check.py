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

sys.exit(0 if ok else 1)
