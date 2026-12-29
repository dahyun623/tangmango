"""카드뉴스 사진 가져오기: 원고에 적힌 페이지마다 대표 사진 한 장을 찾아 studio/photos/ 에 저장한다.

Usage:  python3 studio/fetch_photo.py studio/drafts/<slug>.json

규칙은 studio/PHOTO_HOOK.md 를 따른다.
- 표지: links 를 앞에서부터 (첫 번째가 가장 중요한 원문) 차례로 열어 → <slug>.jpg
- 장마다: slides[i].photo_page → <slug>-<NN>.jpg (NN 은 표지를 01로 센 장 번호)
- list 장의 줄마다: slides[i].rows[r].photo_page → <slug>-<NN>-<r>.jpg (r 은 1부터)
  한 목록에서 여러 줄이 같은 페이지를 가리키면 그 줄들은 건너뛴다 (아이콘으로 그려진다)
- 같은 이름의 사진(jpg|jpeg|png|webp)이 이미 있으면 (직접 넣은 사진) 그 자리는 건드리지 않는다.
- 페이지마다
  og:image → twitter:image → JSON-LD image → <link rel="image_src"> → 본문 <img> 순서로 후보를 모은다.
- 신문사·언론사 기사 페이지의 사진은 쓰지 않는다 (다현 결정, 2026-12-29). 페이지가 스스로
  뉴스 기사라고 밝힌 표시로 알아본다. 표지는 다음 links 로 넘어간다.
- 너무 작거나, 너무 길쭉하거나, 로고·아이콘처럼 보이거나, 한 가지 색뿐인 그림은 건너뛴다.
- 처음 나온 쓸 만한 사진을 JPEG 로 저장하고, 그 사진을 가져온 사이트 이름으로
  같은 이름의 .txt (예: "사진: 인벤글로벌") 를 쓴다. 원고에 photo_credit 이 있으면
  표지와, 표지 원문과 같은 사이트의 사진에는 .txt 를 쓰지 않는다 (photo_credit 이 들어간다).
- 일반 요청으로 못 구하면 (403, 자바스크립트로 그리는 페이지) Playwright(크롬)로 한 번 더 열어 본다.
- 못 구한 자리는 저장하지 않고 넘어간다. 그 자리는 아이콘으로 그려진다.
- 토큰·비밀값은 쓰지 않는다. 파이썬 기본 라이브러리 + pillow (+ 있으면 playwright) 만 쓴다.
"""
import html
import io
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parent
PHOTOS = ROOT / "photos"
EXTS = ("jpg", "jpeg", "png", "webp")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 15            # 요청 하나당 초
BUDGET = 240            # 전체 시간 한도 (초)
MAX_HTML = 4_000_000    # 페이지는 앞부분 4MB 만 읽는다
MAX_IMAGE = 20_000_000  # 사진 하나 최대 20MB
MAX_IMGS_PER_PAGE = 12  # 본문 <img> 는 앞에서 12개까지만 본다

MIN_SHORT, MIN_LONG = 300, 500   # 짧은 변 300px, 긴 변 500px 이상
MIN_RATIO, MAX_RATIO = 0.5, 2.6  # 가로/세로 비율
# 파일 이름(경로 마지막 부분)에 이런 말이 들어 있으면 사진이 아니라 사이트 장식으로 본다
SKIP_WORDS = re.compile(r"logo|favicon|icon|sprite|avatar|placeholder|blank|noimage|no_image|no-image|"
                        r"spacer|pixel|tracking|badge|emoji|btn_|button|og_default|og-default|default_og|"
                        r"default-og|share_default|thumb_default", re.I)
SKIP_EXTS = (".svg", ".gif", ".ico", ".bmp")

START = time.monotonic()


def time_left():
    return BUDGET - (time.monotonic() - START)


# ---------------------------------------------------------------- page parsing

class PageParser(HTMLParser):
    """<meta>, <link rel=image_src>, JSON-LD, <img>, <base> 만 모은다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.image_src = []
        self.ld_json = []
        self.imgs = []
        self.base = None
        self._in_ld = False
        self._ld_buf = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").strip().lower()
            if key and a.get("content") and key not in self.meta:
                self.meta[key] = a["content"].strip()
        elif tag == "link" and "image_src" in a.get("rel", "").lower() and a.get("href"):
            self.image_src.append(a["href"].strip())
        elif tag == "base" and a.get("href") and not self.base:
            self.base = a["href"].strip()
        elif tag == "script" and "ld+json" in a.get("type", "").lower():
            self._in_ld, self._ld_buf = True, []
        elif tag == "img" and len(self.imgs) < MAX_IMGS_PER_PAGE * 3:
            src = a.get("data-src") or a.get("data-original") or a.get("data-lazy-src") or a.get("src") or ""
            srcset = a.get("data-srcset") or a.get("srcset") or ""
            if srcset:  # srcset 에서 가장 큰 것
                best = max((p.strip().split() for p in srcset.split(",") if p.strip()),
                           key=lambda p: _srcset_size(p[1] if len(p) > 1 else ""), default=None)
                if best:
                    src = best[0]
            if src and not src.startswith("data:"):
                self.imgs.append((src.strip(), _int(a.get("width")), _int(a.get("height"))))

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld_json.append("".join(self._ld_buf))

    def handle_data(self, data):
        if self._in_ld:
            self._ld_buf.append(data)


def _int(s):
    m = re.match(r"\s*(\d+)", s or "")
    return int(m.group(1)) if m else None


def _srcset_size(desc):
    m = re.match(r"(\d+(?:\.\d+)?)[wx]", desc or "")
    return float(m.group(1)) if m else 0.0


def ld_images(raw):
    """JSON-LD 안의 image / thumbnailUrl 주소를 모두 꺼낸다."""
    try:
        data = json.loads(raw.strip())
    except Exception:
        return []
    out = []

    def pick(v):
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            pick(v.get("url") or v.get("contentUrl") or v.get("@id"))
        elif isinstance(v, list):
            for x in v:
                pick(x)

    def walk(node, depth=0):
        if depth > 6:
            return
        if isinstance(node, dict):
            for key in ("image", "thumbnailUrl", "primaryImageOfPage"):
                if key in node:
                    pick(node[key])
            for k, v in node.items():
                if k not in ("image", "thumbnailUrl", "primaryImageOfPage", "logo", "author", "publisher"):
                    walk(v, depth + 1)
        elif isinstance(node, list):
            for x in node:
                walk(x, depth + 1)

    walk(data)
    return out


def candidates(page_url, html_text, rendered=()):
    """페이지에서 사진 후보 주소를 좋은 순서대로 (중복 없이) 돌려준다. 사이트 이름도 같이."""
    p = PageParser()
    try:
        p.feed(html_text)
        p.close()
    except Exception:
        pass
    base = urllib.parse.urljoin(page_url, p.base) if p.base else page_url
    m = p.meta

    found = []
    for key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src", "image"):
        if m.get(key):
            found.append(m[key])
    for raw in p.ld_json:
        found += ld_images(raw)
    found += p.image_src
    # 브라우저로 연 경우: 화면에 실제로 그려진 큰 그림 (큰 것부터)
    found += [src for src, _, _ in rendered]
    # 본문 <img>: 크기를 적어 둔 것 중 작은 건 미리 뺀다
    n = 0
    for src, w, h in p.imgs:
        if (w and w < MIN_SHORT) or (h and h < MIN_SHORT * 0.6):
            continue
        found.append(src)
        n += 1
        if n >= MAX_IMGS_PER_PAGE:
            break

    seen, out = set(), []
    for u in found:
        u = html.unescape(u or "").strip()
        if not u or u.startswith("data:"):
            continue
        u = urllib.parse.urljoin(base, u)
        if not u.startswith(("http://", "https://")) or u in seen:
            continue
        seen.add(u)
        path = urllib.parse.urlparse(u).path.lower()
        if path.endswith(SKIP_EXTS) or SKIP_WORDS.search(path.rsplit("/", 1)[-1]):
            continue
        out.append(u)

    site = (m.get("og:site_name") or m.get("application-name") or m.get("twitter:site") or "").strip()
    return out, site


def is_news(html_text):
    """신문사·언론사 기사 페이지인가: JSON-LD 의 NewsArticle 표시, 없으면 기사 형식 + "무단 전재" 문구."""
    p = PageParser()
    try:
        p.feed(html_text)
        p.close()
    except Exception:
        pass
    types = re.findall(r'"@type"\s*:\s*(\[[^\]]*\]|"[^"]*")', " ".join(p.ld_json))
    if any("NewsArticle" in t or "NewsMediaOrganization" in t for t in types):
        return True
    return p.meta.get("og:type", "").lower() == "article" and bool(re.search(r"무단\s*전재", html_text))


# ---------------------------------------------------------------- fetching

class Plain:
    """파이썬 기본 urllib 로 연다."""
    name = "일반 요청"

    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())

    def _get(self, url, headers, limit):
        req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
        with self.opener.open(req, timeout=min(TIMEOUT, max(3, time_left()))) as r:
            return r.geturl(), r.headers, r.read(limit + 1)

    def page(self, url):
        final, headers, body = self._get(url, {
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8,ja;q=0.7",
        }, MAX_HTML)
        ctype = headers.get("Content-Type", "")
        if ctype and "html" not in ctype and "xml" not in ctype:
            raise ValueError(f"페이지가 아니에요 ({ctype or '형식 모름'})")
        return final, decode_html(body[:MAX_HTML], ctype), ()

    def image(self, url, referer):
        _, _, body = self._get(url, {"Accept": "image/avif,image/webp,image/*,*/*;q=0.8", "Referer": referer},
                               MAX_IMAGE)
        if len(body) > MAX_IMAGE:
            raise ValueError("사진이 너무 커요")
        return body


def decode_html(body, ctype):
    m = re.search(r"charset=([\w-]+)", ctype, re.I) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)
    enc = m.group(1) if m else "utf-8"
    enc = enc.decode() if isinstance(enc, bytes) else enc
    try:
        return body.decode(enc, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


class Browser:
    """Playwright 크롬으로 연다 (일반 요청이 막히거나 자바스크립트로 그리는 페이지용)."""
    name = "브라우저"

    def __init__(self, pw):
        exe = pathlib.Path("/usr/bin/google-chrome")
        tries = [dict(executable_path=str(exe))] if exe.exists() else []
        tries += [dict(channel="chrome"), dict()]
        err = None
        for opts in tries:
            try:
                self.browser = pw.chromium.launch(args=["--no-sandbox"], **opts)
                break
            except Exception as e:
                err = e
        else:
            raise RuntimeError(f"브라우저를 못 띄웠어요: {err}")
        self.ctx = self.browser.new_context(user_agent=UA, locale="ko-KR", viewport={"width": 1280, "height": 1600})

    def page(self, url):
        pg = self.ctx.new_page()
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=int(min(25, max(5, time_left())) * 1000))
            try:
                pg.wait_for_load_state("load", timeout=8000)
            except Exception:
                pass
            pg.wait_for_timeout(1500)
            rendered = pg.evaluate("""() => Array.from(document.images)
                .map(i => [i.currentSrc || i.src, i.naturalWidth, i.naturalHeight])
                .filter(([s, w, h]) => s && !s.startsWith('data:') && w >= 300 && h >= 180)
                .sort((a, b) => b[1] * b[2] - a[1] * a[2])
                .slice(0, 8)""")
            return pg.url, pg.content(), [tuple(x) for x in rendered]
        finally:
            pg.close()

    def image(self, url, referer):
        r = self.ctx.request.get(url, headers={"Referer": referer}, timeout=TIMEOUT * 1000)
        if not r.ok:
            raise ValueError(f"HTTP {r.status}")
        body = r.body()
        if len(body) > MAX_IMAGE:
            raise ValueError("사진이 너무 커요")
        return body

    def close(self):
        try:
            self.browser.close()
        except Exception:
            pass


# ---------------------------------------------------------------- image checks

def usable(data):
    """쓸 만한 사진이면 (RGB 이미지, None), 아니면 (None, 이유)."""
    from PIL import Image, ImageOps, ImageStat
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        im = ImageOps.exif_transpose(im)
    except Exception as e:
        return None, f"열 수 없는 파일 ({e.__class__.__name__})"
    w, h = im.size
    if min(w, h) < MIN_SHORT or max(w, h) < MIN_LONG:
        return None, f"너무 작아요 ({w}x{h})"
    if not MIN_RATIO <= w / h <= MAX_RATIO:
        return None, f"너무 길쭉해요 ({w}x{h})"
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    else:
        im = im.convert("RGB")
    small = im.copy()
    small.thumbnail((200, 200))
    if max(ImageStat.Stat(small).stddev) < 10:
        return None, "거의 한 가지 색이에요"
    return im, None


def save(im, stem):
    PHOTOS.mkdir(parents=True, exist_ok=True)
    im.thumbnail((2000, 2000))
    out = PHOTOS / f"{stem}.jpg"
    tmp = out.with_suffix(".jpg.part")
    im.save(tmp, "JPEG", quality=90, optimize=True)
    tmp.replace(out)
    return out


def credit_name(site, page_url):
    site = re.split(r"\s+[|·–—-]\s+", html.unescape(site or "").strip())[0].strip().lstrip("@")
    if not site:
        site = urllib.parse.urlparse(page_url).hostname or ""
        site = re.sub(r"^(www|m|mobile|news)\.", "", site)
    return site[:40]


# ---------------------------------------------------------------- main

def web_links(urls):
    return [u.strip() for u in urls or [] if isinstance(u, str) and u.strip().startswith(("http://", "https://"))]


def places(spec):
    """사진이 들어갈 자리: [(파일 이름, 열어 볼 주소들)]. 장 번호는 render.py 와 똑같이 센다."""
    slug = spec["slug"]
    out = [(slug, web_links(spec.get("links")))]
    slides = [s for s in spec.get("slides") or [] if s.get("type") != "closing"]
    for n, slide in enumerate(slides, 1):
        out.append((f"{slug}-{n:02d}", web_links([slide.get("photo_page")])))
        rows = [web_links([row.get("photo_page")]) for row in slide.get("rows") or []]
        for r, links in enumerate(rows, 1):
            if rows.count(links) == 1:  # 줄마다 똑같은 사진이 반복되느니 아이콘이 낫다
                out.append((f"{slug}-{n:02d}-{r}", links))
    return [(stem, links) for stem, links in out if links]


def already_there(stem):
    return any((PHOTOS / f"{stem}.{e}").exists() for e in EXTS)


def photo_from(fetcher, link, news):
    """페이지 하나에서 쓸 만한 사진 하나: (이미지, 사진 주소, 페이지 주소, 사이트 이름) 또는 None.
    기사 페이지면 news 에 주소를 적어 두고 None."""
    try:
        page_url, text, rendered = fetcher.page(link)
    except Exception as e:
        print(f"  [{fetcher.name}] 못 열었어요: {link} ({e})")
        return None
    if is_news(text):
        print(f"  [{fetcher.name}] 신문사 기사라서 사진을 안 써요: {link}")
        news.add(link)
        return None
    cands, site = candidates(page_url, text, rendered)
    print(f"  [{fetcher.name}] {link} → 후보 {len(cands)}개")
    for url in cands:
        if time_left() <= 3:
            return None
        try:
            data = fetcher.image(url, page_url)
        except Exception as e:
            print(f"    건너뜀: {url} (받기 실패: {e})")
            continue
        im, why = usable(data)
        if im is None:
            print(f"    건너뜀: {url} ({why})")
            continue
        return im, url, page_url, site
    return None


def fill(fetcher, todo, spec, news):
    """자리마다 사진을 찾아 저장하고, 못 채운 자리를 돌려준다. 같은 페이지는 한 번만 연다."""
    opened, missing = {}, []
    for stem, links in todo:
        found = None
        for link in links:
            if link in news:
                continue
            if link not in opened:
                if time_left() <= 5:
                    break
                opened[link] = photo_from(fetcher, link, news)
            found = opened[link]
            if found:
                break
        if found:
            keep(stem, found, spec)
        else:
            missing.append((stem, links))
    return missing


def keep(stem, found, spec):
    im, img_url, page_url, site = found
    out = save(im, stem)
    print(f"사진 저장: {out.relative_to(ROOT.parent)} ({im.size[0]}x{im.size[1]}) ← {img_url}")
    if (PHOTOS / f"{stem}.txt").exists():  # 직접 적어 둔 출처 문구
        return
    if spec.get("photo_credit"):
        cover_hosts = {host(u) for u in web_links(spec.get("links"))[:1]}
        if stem == spec["slug"] or host(page_url) in cover_hosts:
            return
    name = credit_name(site, page_url)
    if name:
        (PHOTOS / f"{stem}.txt").write_text(f"사진: {name}\n", encoding="utf-8")
        print(f"출처 문구: 사진: {name}")


def host(url):
    return re.sub(r"^www\.", "", (urllib.parse.urlparse(url).hostname or "").lower())


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python3 studio/fetch_photo.py studio/drafts/<slug>.json")
    spec = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))

    todo = []
    for stem, links in places(spec):
        if already_there(stem):
            print(f"이미 사진이 있어요: {stem} (그대로 써요)")
        else:
            todo.append((stem, links))
    if not todo:
        print("새로 가져올 사진이 없어요")
        return

    total, news = len(todo), set()
    todo = fill(Plain(), todo, spec, news)
    if any(link not in news for _, links in todo for link in links) and time_left() > 20:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            sync_playwright = None
            print("playwright 가 없어서 브라우저로는 못 찾아봐요")
        if sync_playwright:
            with sync_playwright() as pw:
                browser = None
                try:
                    browser = Browser(pw)
                    todo = fill(browser, todo, spec, news)
                except Exception as e:
                    print(f"브라우저로 찾다가 멈췄어요: {e}")
                finally:
                    if browser:
                        browser.close()

    print(f"사진 {total - len(todo)}/{total}자리를 채웠어요")
    if todo:
        print("아이콘으로 그릴 자리: " + ", ".join(stem for stem, _ in todo))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # 사진은 없어도 된다: 어떤 오류든 카드뉴스 만들기를 막지 않는다
        print(f"사진을 가져오다 오류가 났어요 (사진 없이 만들어요): {e.__class__.__name__}: {e}")
