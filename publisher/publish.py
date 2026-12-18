"""Publish one post folder (posts/<name>) to Instagram and Threads as a carousel.

A post folder holds:
  01.jpg, 02.jpg, ...   slides in order (JPEG, 1080x1350)
  caption.txt           Instagram caption
  threads.txt           Threads text (500 characters max); falls back to caption.txt
"""
import os
import pathlib
import sys

import meta_api as api

THREADS_MAX = 500


def raw_url(repo, sha, path):
    return f"https://raw.githubusercontent.com/{repo}/{sha}/{path.as_posix()}"


def load_post(post_dir):
    post_dir = pathlib.Path(post_dir)
    images = sorted(post_dir.glob("*.jpg"))
    if not 2 <= len(images) <= 10:
        raise SystemExit(f"{post_dir}: 이미지는 2~10장이어야 해요 (지금 {len(images)}장)")
    caption = (post_dir / "caption.txt").read_text(encoding="utf-8").strip()
    threads_file = post_dir / "threads.txt"
    threads_text = threads_file.read_text(encoding="utf-8").strip() if threads_file.exists() else caption
    if len(threads_text) > THREADS_MAX:
        threads_text = threads_text[: THREADS_MAX - 1] + "…"
    return images, caption, threads_text


def main():
    post_dir = sys.argv[1]
    only = sys.argv[2] if len(sys.argv) > 2 else "all"
    images, caption, threads_text = load_post(post_dir)
    repo, sha = api.env("REPO"), api.env("SHA")
    urls = [raw_url(repo, sha, p) for p in images]
    print(f"게시할 글: {post_dir} ({len(urls)}장)")

    failed = False
    if only in ("all", "instagram"):
        try:
            media_id = api.ig_publish_carousel(api.env("IG_USER_ID"), api.env("IG_TOKEN"), urls, caption)
            print(f"인스타그램 게시 완료: {media_id}")
        except api.ApiError as e:
            failed = True
            print(f"::error::인스타그램 게시 실패: {e}")
    if only in ("all", "threads"):
        try:
            thread_id = api.threads_publish_carousel(api.env("THREADS_TOKEN"), urls, threads_text)
            print(f"스레드 게시 완료: {thread_id}")
        except api.ApiError as e:
            failed = True
            print(f"::error::스레드 게시 실패: {e}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
