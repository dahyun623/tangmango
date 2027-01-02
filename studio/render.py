"""Render a card-news post from a JSON spec into posts/<slug>/ (01.jpg ..., caption.txt, threads.txt).

Usage:  python3 studio/render.py studio/drafts/<slug>.json [--sheet /tmp/sheet.png] [--out /tmp/check]
        (--out: 확인용으로 posts/ 대신 다른 폴더에 그림)

Photo: studio/photos/<slug>.jpg|jpeg|png|webp 가 있으면 표지에 크게 들어간다.
       사진 아래 출처 문구는 studio/photos/<slug>.txt 첫 줄 → 원고 "photo_credit" → "사진: <sources>" 순서로 정한다.

새 모양(1:1, 첫 장이 "news")의 장 종류는 studio/news.py 맨 위에 있다. 아래는 예전 모양(4:5, 첫 장이 "cover")이다.

Spec (see studio/HOW_TO_POST.md for the full guide):
{
  "slug": "2026-12-20-short-english-words",
  "rank": 1,
  "sources": "출처: 포켓몬코리아, ○○뉴스 (12월 19일)",
  "caption": "인스타 캡션 ...",
  "threads": "스레드 글 (500자 이내) ...",
  "links": ["https://원문 기사 주소"],
  "photo_credit": "사진: 포켓몬코리아 (선택)",
  "slides": [
    {"type": "cover",   "tag": "12월 20일 발매", "title": "첫 줄\\n둘째 줄\\n셋째 줄", "art": {"main": "phone", "side": "slab", "accent": "sparkles"}},
    {"type": "hero",    "title": "팩을 열면\\n[[진짜 카드]]가 나와요", "art": {"main": "package", "side": "slab", "accent": "sparkles"}, "caption": "한두 줄 설명"},
    {"type": "list",    "title": "...", "rows": [{"icon": "locked", "title": "...", "desc": "..."}]},
    {"type": "number",  "title": "...", "label": "보통 추정 시세의", "number": "94%", "icon": "money_wings", "warning": "주의 문구(선택)"},
    {"type": "bullets", "title": "...", "art": {"main": "globe", "badge": "prohibited"}, "bullets": ["...", "..."]}
  ]
}
A closing slide (logo, follow, sources) is added automatically at the end.
"""
import base64
import html
import io
import json
import pathlib
import re
import subprocess
import sys

import news

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parent
ICONS = ROOT / "icons"
PHOTOS = ROOT / "photos"
PHOTO = None  # (data uri, credit) for the cover, set in main()
SPEC = {}     # the draft being drawn, set in main()

MANGO = "#FFB300"
SOFT = "#FFE6A6"
INK = "#17171C"
SUB = "#4A4A55"


# ---------------------------------------------------------------- helpers

def data_uri(path):
    mime = {".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower(), "image/png")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def icon(name):
    path = ICONS / f"{name}.svg"
    if not path.exists():
        names = ", ".join(sorted(p.stem for p in ICONS.glob("*.svg")))
        raise SystemExit(f"아이콘 '{name}' 이 없어요. 쓸 수 있는 아이콘: {names}")
    return data_uri(path)


AVATAR = data_uri(ROOT / "brand" / "avatar.png")


def load_photo(stem, spec):
    """studio/photos/<stem>.jpg|jpeg|png|webp → (data uri, credit), or None."""
    path = next((PHOTOS / f"{stem}.{ext}" for ext in ("jpg", "jpeg", "png", "webp") if (PHOTOS / f"{stem}.{ext}").exists()), None)
    if not path:
        return None
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    except Exception as e:  # 못 여는 파일이면 사진 없이 만든다
        print(f"사진을 열 수 없어서 빼고 그려요: {path.name} ({e})")
        return None
    ratio = im.width / im.height
    im.thumbnail((1600, 1600))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    credit = ""
    txt = PHOTOS / f"{stem}.txt"
    if txt.exists():
        credit = (txt.read_text(encoding="utf-8").strip().splitlines() or [""])[0].strip()
    credit = credit or spec.get("photo_credit") or "사진: " + re.sub(r"^출처\s*:\s*", "", spec["sources"])
    return uri, credit, ratio


def find_photo(spec):
    """Cover photo: <slug>-01 (첫 장의 photo_page) 가 있으면 그것, 없으면 <slug> (links[0])."""
    return load_photo(f"{spec['slug']}-01", spec) or load_photo(spec["slug"], spec)


def slide_photo(page, row=None):
    stem = f"{SPEC['slug']}-{page:02d}" + (f"-{row}" if row else "")
    return load_photo(stem, SPEC)


def photo_box(photo, cls="bphoto"):
    uri, credit = photo[:2]
    return f"""<div class="{cls}">
    <img class="pfg" src="{uri}">
    <div class="credit">{html.escape(credit)}</div>
  </div>"""


def text(s):
    """Escape, then turn [[...]] into highlight spans and \\n into line breaks."""
    s = html.escape(s.strip())
    s = re.sub(r"\[\[(.+?)\]\]", r'<span class="hl">\1</span>', s)
    return s.replace("\n", "<br>")


def longest_line(s):
    return max(len(re.sub(r"\[\[|\]\]", "", line)) for line in s.strip().split("\n"))


def title_size(s, sizes):
    n = longest_line(s)
    for limit, size in sizes:
        if n <= limit:
            return size
    return sizes[-1][1]


def header(page, total, on_mango=False, tag=None):
    pill_bg = "#FFFFFF" if on_mango else MANGO
    mid = f'<div class="htagw"><div class="htag">{text(tag)}</div></div>' if tag else ""
    return f"""
  <div class="head">
    <div class="brand"><img src="{AVATAR}" alt="탕망고 로고"><span>탕망고</span></div>
    {mid}
    <div class="pill" style="background:{pill_bg}">{page} / {total}</div>
  </div>"""


def art_block(art, layout, circle=None):
    """Illustration: a soft circle, a main icon, an optional side item, accent and badge."""
    main, side = art.get("main"), art.get("side")
    accent, badge = art.get("accent"), art.get("badge")
    parts = []
    if layout == "cover":
        parts.append('<div style="position:absolute;left:470px;top:760px;width:560px;height:560px;border-radius:50%;background:rgba(255,255,255,0.45)"></div>')
        if main:
            parts.append(f'<img src="{icon(main)}" style="position:absolute;left:470px;top:820px;width:500px;height:500px;transform:rotate(-10deg)">')
        if side:
            w, h = (230, 345) if side == "slab" else (280, 280)
            parts.append(f'<img src="{icon(side)}" style="position:absolute;left:720px;top:790px;width:{w}px;height:{h}px;transform:rotate(12deg);filter:drop-shadow(0 18px 24px rgba(23,23,28,0.3))">')
        if accent:
            parts.append(f'<img src="{icon(accent)}" style="position:absolute;left:910px;top:730px;width:130px;height:130px">')
        return "\n  ".join(parts)

    # hero / bullets: drawn inside a flex:1 box
    parts.append('<div style="flex:1;position:relative">')
    parts.append(f'<div style="position:absolute;left:170px;top:40px;width:580px;height:580px;border-radius:50%;background:{circle or SOFT}"></div>')
    if side:
        if main:
            parts.append(f'<img src="{icon(main)}" style="position:absolute;left:150px;top:230px;width:400px;height:400px">')
        w, h = (280, 420) if side == "slab" else (320, 320)
        parts.append(f'<img src="{icon(side)}" style="position:absolute;left:470px;top:80px;width:{w}px;height:{h}px;transform:rotate(9deg);filter:drop-shadow(0 18px 24px rgba(23,23,28,0.25))">')
    elif main:
        parts.append(f'<img src="{icon(main)}" style="position:absolute;left:220px;top:90px;width:480px;height:480px">')
    if accent:
        parts.append(f'<img src="{icon(accent)}" style="position:absolute;left:380px;top:100px;width:120px;height:120px">')
    if badge:
        parts.append(f'<img src="{icon(badge)}" style="position:absolute;left:560px;top:380px;width:200px;height:200px;filter:drop-shadow(0 10px 14px rgba(23,23,28,0.25))">')
    parts.append("</div>")
    return "\n  ".join(parts)


def frame(bg, inner):
    return f'<div class="slide" style="background:{bg}">{inner}\n</div>'


BODY_SIZES = [(9, 100), (11, 88), (13, 76), (99, 66)]
COVER_SIZES = [(6, 116), (8, 104), (10, 92), (99, 80)]


# ---------------------------------------------------------------- slide types

def s_cover(sl, page, total):
    """사진(또는 아이콘)을 크게 위에, 제목은 아래에. 태그는 머리줄 가운데."""
    size = title_size(sl["title"], COVER_SIZES)
    if PHOTO:
        visual = photo_box(PHOTO, "cphoto")
    else:
        visual = f'<div class="cart">{art_block(sl.get("art", {}), "hero", circle="rgba(255,255,255,0.5)")}</div>'
    return frame(MANGO, header(page, total, on_mango=True, tag=sl.get("tag")) + f"""
  {visual}
  <h1 class="ctitle" style="font-size:{size}px">{text(sl["title"])}</h1>
  <div class="cswipe">넘겨서 보기 <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="{INK}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5l7 7-7 7"/></svg></div>""")


def body_title(sl):
    size = title_size(sl["title"], BODY_SIZES)
    return f'<h1 style="margin:70px 0 0;font-size:{size}px;line-height:1.16">{text(sl["title"])}</h1>'


def s_hero(sl, page, total):
    cap = f'<div class="cap">{text(sl["caption"])}</div>' if sl.get("caption") else ""
    ph = slide_photo(page)
    visual = photo_box(ph) if ph else art_block(sl.get("art", {}), "hero")
    return frame("#FFFFFF", header(page, total) + body_title(sl) + visual + cap)


def s_list(sl, page, total):
    rows, credits = [], []
    for i, r in enumerate(sl["rows"], 1):
        ph = slide_photo(page, i)
        if ph:
            credits.append(ph[1])
            thumb = f'<div class="rthumb"><img src="{ph[0]}"></div>'
        else:
            thumb = f'<div class="ricon"><img src="{icon(r["icon"])}"></div>'
        rows.append(f"""
    <div class="row">
      {thumb}
      <div><div class="rtitle">{text(r['title'])}</div><div class="rdesc">{text(r.get('desc', ''))}</div></div>
    </div>""")
    note = ""
    if credits:
        note = f'<div class="rcredit">{html.escape(" · ".join(dict.fromkeys(credits)))}</div>'
    return frame("#FFFFFF", header(page, total) + body_title(sl) + f'<div class="rows">{"".join(rows)}</div>' + note)


def s_number(sl, page, total):
    num = sl["number"]
    ph = slide_photo(page)
    if ph:  # 사진이 있으면: 제목 → 사진 → 숫자 한 줄
        label = f'<div style="font-size:40px;font-weight:800;color:{SUB}">{text(sl["label"])}</div>' if sl.get("label") else ""
        warn = f"""<div class="warn" style="margin-top:24px"><img src="{icon('warning')}"><div>{text(sl["warning"])}</div></div>""" if sl.get("warning") else ""
        return frame("#FFFFFF", header(page, total) + body_title(sl) + photo_box(ph) + f"""
  <div style="display:flex;align-items:baseline;justify-content:space-between;gap:30px">
    {label}
    <div class="hl" style="font-size:150px;font-weight:900;letter-spacing:-0.05em;line-height:1">{html.escape(num)}</div>
  </div>
  {warn}""")
    nsize = 300 if len(num) <= 4 else (230 if len(num) <= 6 else 170)
    ic = f'<img src="{icon(sl["icon"])}" style="width:300px;height:300px;transform:rotate(-8deg)">' if sl.get("icon") else ""
    label = f'<div style="font-size:44px;font-weight:800;color:{SUB};margin-bottom:30px">{text(sl["label"])}</div>' if sl.get("label") else ""
    warn = ""
    if sl.get("warning"):
        warn = f"""<div class="warn"><img src="{icon('warning')}"><div>{text(sl["warning"])}</div></div>"""
    return frame("#FFFFFF", header(page, total) + body_title(sl) + f"""
  <div style="flex:1;display:flex;flex-direction:column;justify-content:center">
    {label}
    <div style="display:flex;align-items:center;justify-content:space-between">
      <div class="hl" style="font-size:{nsize}px;font-weight:900;letter-spacing:-0.06em;line-height:1">{html.escape(num)}</div>
      {ic}
    </div>
  </div>
  {warn}""")


def s_bullets(sl, page, total):
    items = "".join(f'<div class="bul"><span></span>{text(b)}</div>' for b in sl["bullets"])
    ph = slide_photo(page)
    visual = photo_box(ph) if ph else art_block(sl.get("art", {}), "bullets")
    return frame("#FFFFFF", header(page, total) + body_title(sl) + visual + f'<div class="buls">{items}</div>')


def s_closing(sources):
    return frame(MANGO, f"""
  <div style="flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center">
    <img src="{AVATAR}" alt="탕망고 로고" style="width:300px;height:300px;border-radius:50%;box-shadow:0 16px 30px rgba(23,23,28,0.25)">
    <div style="margin-top:44px;font-size:96px;font-weight:900;letter-spacing:-0.04em">탕망고</div>
    <div style="margin-top:26px;font-size:48px;font-weight:800;line-height:1.4">포켓몬 카드 소식,<br>한눈에 빠르게</div>
    <div class="follow"><img src="{icon('bell')}">팔로우</div>
  </div>
  <div style="text-align:center;font-size:24px;font-weight:700;color:#5A4300">{html.escape(sources)}</div>""")


KINDS = {"cover": s_cover, "hero": s_hero, "list": s_list, "number": s_number, "bullets": s_bullets}

CSS = f"""
body{{margin:0}}
.slide{{width:1080px;height:1350px;box-sizing:border-box;position:relative;overflow:hidden;font-family:'Gothic A1',sans-serif;color:{INK};word-break:keep-all;padding:64px 80px 70px;display:flex;flex-direction:column}}
h1{{font-weight:900;letter-spacing:-0.04em}}
.hl{{background:linear-gradient(transparent 58%, {MANGO} 58%, {MANGO} 92%, transparent 92%)}}
.head{{display:flex;justify-content:space-between;align-items:center}}
.brand{{display:flex;align-items:center;gap:16px;font-size:32px;font-weight:900}}
.brand img{{width:72px;height:72px;border-radius:50%;display:block;box-shadow:0 0 0 2px rgba(23,23,28,0.10)}}
.pill{{font-size:28px;font-weight:800;border-radius:999px;padding:10px 24px}}
.tag{{margin-top:70px;align-self:flex-start;background:{INK};color:#fff;font-size:32px;font-weight:800;border-radius:14px;padding:14px 26px}}
.swipe{{position:absolute;left:80px;bottom:76px;display:flex;align-items:center;gap:12px;font-size:30px;font-weight:800}}
.cap{{font-size:42px;font-weight:700;line-height:1.4;color:{SUB}}}
.rows{{flex:1;display:flex;flex-direction:column;justify-content:center;gap:34px;padding-right:8px}}
.row{{display:flex;align-items:center;gap:36px;background:#fff;border:3px solid {INK};border-radius:32px;padding:30px 36px;box-shadow:8px 8px 0 {INK}}}
.ricon{{width:150px;height:150px;flex:none;border-radius:28px;background:{SOFT};display:flex;align-items:center;justify-content:center}}
.ricon img{{width:110px;height:110px}}
.rtitle{{font-size:52px;font-weight:900;letter-spacing:-0.03em}}
.rdesc{{margin-top:10px;font-size:34px;font-weight:700;color:{SUB}}}
.warn{{display:flex;align-items:center;gap:24px;background:#FFF1EC;border:3px solid #FF5A36;border-radius:28px;padding:30px 34px;font-size:40px;font-weight:800;line-height:1.35;color:#B32B0F}}
.warn img{{width:80px;height:80px;flex:none}}
.buls{{display:flex;flex-direction:column;gap:18px;font-size:42px;font-weight:700;color:{SUB}}}
.bul{{display:flex;gap:18px;align-items:center}}
.bul span{{width:16px;height:16px;border-radius:50%;background:{INK};flex:none}}
.follow{{margin-top:60px;display:flex;align-items:center;gap:18px;background:{INK};color:#fff;border-radius:999px;padding:26px 50px;font-size:40px;font-weight:800}}
.follow img{{width:60px;height:60px}}
.photo{{flex:1;position:relative;margin:44px 0 74px;border:5px solid {INK};border-radius:36px;overflow:hidden;background:#fff;box-shadow:10px 10px 0 {INK}}}
.pfg{{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:contain}}
.htagw{{flex:1;min-width:0;display:flex;justify-content:center;padding:0 22px}}
.htag{{max-width:100%;background:{INK};color:#fff;font-size:28px;font-weight:800;border-radius:12px;padding:10px 20px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.cphoto{{flex:1;position:relative;margin-top:44px;border:5px solid {INK};border-radius:36px;overflow:hidden;background:#fff;box-shadow:10px 10px 0 {INK}}}
.cart{{flex:1;display:flex;flex-direction:column;margin-top:20px}}
.ctitle{{margin:48px 0 0;line-height:1.12}}
.ctitle .hl{{background:linear-gradient(transparent 58%, #FFFFFF 58%, #FFFFFF 92%, transparent 92%)}}
.cswipe{{margin-top:16px;align-self:flex-end;display:flex;align-items:center;gap:8px;font-size:28px;font-weight:800}}
.bphoto{{flex:1;position:relative;margin:40px 0 36px;border:4px solid {INK};border-radius:32px;overflow:hidden;background:#fff;box-shadow:8px 8px 0 {INK}}}
.rthumb{{width:150px;height:150px;flex:none;border-radius:24px;background:#fff;border:3px solid {INK};overflow:hidden}}
.rthumb img{{width:100%;height:100%;object-fit:contain}}
.rcredit{{margin-top:22px;text-align:right;font-size:22px;font-weight:700;color:{SUB}}}
.credit{{position:absolute;right:18px;bottom:16px;max-width:82%;background:rgba(23,23,28,0.75);color:#fff;font-size:22px;font-weight:700;border-radius:999px;padding:8px 18px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
"""


def font_links():
    fs = ROOT / "node_modules" / "@fontsource" / "gothic-a1"
    if not fs.exists():
        subprocess.run(["npm", "install", "--silent", "--prefix", str(ROOT), "@fontsource/gothic-a1"], check=True)
    return "".join(f'<link rel="stylesheet" href="{css.as_uri()}">' for css in sorted(fs.glob("[0-9]*.css")))


def main():
    global PHOTO, SPEC
    spec_path = pathlib.Path(sys.argv[1])
    sheet = sys.argv[sys.argv.index("--sheet") + 1] if "--sheet" in sys.argv else None
    out_arg = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    slides = [s for s in spec["slides"] if s.get("type") != "closing"]
    if not 2 <= len(slides) <= 8:
        raise SystemExit("본문 슬라이드는 2~8장이어야 해요 (마무리 장은 자동으로 붙어요)")
    is_news = slides[0]["type"] == "news"  # 새 모양(1:1). 예전 모양은 첫 장이 cover
    if not is_news and slides[0]["type"] != "cover":
        raise SystemExit("첫 장은 news 여야 해요")
    threads = (spec.get("threads") or spec["caption"]).strip()
    links = [u.strip() for u in spec.get("links", []) if u.strip()]
    if links:  # 스레드는 링크가 눌리니까 원문 링크를 끝에 붙임
        threads += "\n\n원문: " + "\n".join(links)
    if len(threads) > 500:
        raise SystemExit(f"threads 글이 500자를 넘어요 ({len(threads)}자)")

    SPEC = spec
    PHOTO = find_photo(spec)
    total = len(slides) + 1
    height = 1080 if is_news else 1350
    if is_news:  # 마무리 장 없이 원고의 장만
        pages = [news.page(s, PHOTO if i == 0 else slide_photo(i + 1), ROOT) for i, s in enumerate(slides)]
    else:
        pages = [KINDS[s["type"]](s, i + 1, total) for i, s in enumerate(slides)] + [s_closing(spec["sources"])]

    out = pathlib.Path(out_arg) if out_arg else REPO / "posts" / spec["slug"]
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    (out / "caption.txt").write_text(spec["caption"].strip() + "\n", encoding="utf-8")
    (out / "threads.txt").write_text(threads.strip() + "\n", encoding="utf-8")
    (out / "post.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    from playwright.sync_api import sync_playwright
    from PIL import Image

    links = "" if is_news else font_links()
    tmp = pathlib.Path("/tmp/tangmango_render")
    tmp.mkdir(exist_ok=True)
    shots = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1080, "height": height})
        for i, body in enumerate(pages, 1):
            doc = tmp / f"s{i}.html"
            doc.write_text(body if is_news else f'<!doctype html><html><head><meta charset="utf-8">{links}<style>{CSS}</style></head><body>{body}</body></html>', encoding="utf-8")
            page.goto(doc.as_uri())
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(500)
            png = tmp / f"s{i}.png"
            page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": 1080, "height": height})
            Image.open(png).convert("RGB").save(out / f"{i:02d}.jpg", quality=92)
            shots.append(png)
        browser.close()

    if sheet:
        ims = [Image.open(s).resize((360, height // 3)) for s in shots]
        cols = 3
        rows = (len(ims) + cols - 1) // cols
        board = Image.new("RGB", (cols * 370, rows * (height // 3 + 10)), "#888")
        for i, im in enumerate(ims):
            r, c = divmod(i, cols)
            board.paste(im, (c * 370, r * (height // 3 + 10)))
        board.save(sheet)
    print(f"완료: {out} ({len(pages)}장, 표지 사진 {'있음' if PHOTO else '없음'})")


if __name__ == "__main__":
    main()
