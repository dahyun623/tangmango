"""Write a Markdown preview of a post folder (shown on the workflow run page before approval)."""
import os
import pathlib
import sys

post_dir = pathlib.Path(sys.argv[1])
repo, sha = os.environ["REPO"], os.environ["SHA"]
images = sorted(post_dir.glob("*.jpg"))
caption = (post_dir / "caption.txt").read_text(encoding="utf-8").strip()

print(f"## 오늘의 카드뉴스: {post_dir.name}\n")
print("아래 내용을 보고, 이 화면 위쪽의 **Review deployments** 에서 승인(Approve and deploy) 또는 거절(Reject)을 누르세요.\n")
print(" ".join(
    f'<img src="https://raw.githubusercontent.com/{repo}/{sha}/{p.as_posix()}" width="200">' for p in images
))
print("\n### 캡션\n")
print("```\n" + caption + "\n```")
