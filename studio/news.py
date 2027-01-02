"""진짜 뉴스 모양(1:1). render.py 가 첫 장이 "news" 인 원고를 여기로 보낸다. (다현이 2027-01-02에 고른 모양)

장 종류
  {"type": "news",  "tag": "속보", "title": "PSA 벌크 감정\\n[[무제한]]", "note": "1월\\n한 달만"}
      첫 장. 사진이 꽉 차고, 첫 줄은 흰색, [[둘째 줄]]은 아주 크게. note 는 둘째 줄 오른쪽 작은 말(선택).
  {"type": "photo", "title": "크리스마스\\n이브 경매", "facts": [{"label": "낙찰가", "value": "486만\\n달러"}], "note": "결제는 아직 확인 전"}
      사진 옆(가로 사진이면 아래)에 사실 1~3개.
  {"type": "big",   "title": "PSA 10은", "big": "25장뿐", "strike": "50장", "lines": ["...", "..."]}
      가장 센 말 하나. 사진이 있으면 어둡게 깔고, 없으면 빨간 바탕. strike 는 줄 그어 지우는 옛 숫자(선택).
  {"type": "rows",  "title": "보내려면", "rows": [{"label": "1장에", "value": "4만 2천 원"}], "note": "..."}
      표처럼 2~4줄. 첫 줄 값만 빨갛게.
"""
import html
import pathlib
import subprocess

GOLD = "linear-gradient(180deg,#fff27a 8%,#ffe02e 45%,#ffb300 92%)"  # 위는 노랑, 아래로 갈수록 살짝 주황
RED = "#e5141d"

CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:1080px;height:1080px;overflow:hidden;position:relative;font-family:P,sans-serif;font-weight:700;word-break:keep-all;background:#000;color:#fff}}
body.light{{background:#f3f4f6;color:#111}}
body.red{{background:{RED}}}
.a{{position:absolute}}
.k{{font-weight:900;letter-spacing:-.055em;line-height:1.02;white-space:nowrap}}
.gold{{background:{GOLD};-webkit-background-clip:text;background-clip:text;color:transparent;padding:0 .08em .04em 0;letter-spacing:-.07em}}
.tag{{left:52px;top:52px;font-weight:900;font-size:50px;letter-spacing:-.03em;padding:12px 26px 14px;background:{RED};color:#fff}}
.cr{{position:absolute;right:40px;bottom:30px;font-size:24px;opacity:.6}}
.ph{{position:absolute;object-fit:cover}}
.r{{position:absolute;left:56px;right:56px;display:flex;justify-content:space-between;align-items:baseline;gap:30px;border-top:4px solid #111;padding-top:26px}}
.r span{{font-size:54px;letter-spacing:-.03em;white-space:nowrap}}
.r b{{font-size:112px;font-weight:900;letter-spacing:-.05em;line-height:1;white-space:nowrap}}
.lab{{font-size:38px;color:#666}}
"""

# data-w(최대 너비)를 넘으면 글자를 줄인다
FIT = """<script>
Promise.all(['900 50px P','700 50px P'].map(function(f){return document.fonts.load(f,'가')})).then(function(){
document.querySelectorAll('[data-w]').forEach(function(e){
  var s=parseFloat(getComputedStyle(e).fontSize),w=+e.dataset.w;
  while(e.getBoundingClientRect().width>w&&s>28){s-=2;e.style.fontSize=s+'px'}
});
document.querySelectorAll('.stack').forEach(function(b){
  var y=+b.dataset.bottom;[].slice.call(b.children).reverse().forEach(function(e){
    e.style.top=(y-e.offsetHeight)+'px';y-=e.offsetHeight+(+e.dataset.gap||0)});
});
});
</script>"""


def t(s):
    return html.escape((s or "").strip()).replace("\n", "<br>")


def credit(photo, style=""):
    return f'<div class="cr" style="{style}">{html.escape(photo[1])}</div>' if photo else ""


def split_title(title):
    """'첫 줄\\n[[센 말]]' → ('첫 줄', '센 말')"""
    import re
    m = re.search(r"\[\[(.+?)\]\]", title)
    if not m:
        raise SystemExit("첫 장 제목에는 [[가장 센 말]]이 하나 있어야 해요")
    top = (title[:m.start()] + title[m.end():]).strip()
    return top, m[1]


def news(sl, photo, ratio):
    top, big = split_title(sl["title"])
    for name, s, n in (("첫 줄", top, 14), ("[[센 말]]", big, 7)):
        if len(s.replace("\n", "")) > n:
            raise SystemExit(f"첫 장 {name}이 너무 길어요: '{s}' ({len(s)}자, {n}자까지)")
    if photo:
        back = (f'<img class="ph" src="{photo[0]}" style="left:0;top:0;width:1080px;height:800px;object-position:{sl.get("photo_pos", "50% 30%")}">'
                '<div class="a" style="inset:0;background:linear-gradient(180deg,rgba(0,0,0,.28) 0,rgba(0,0,0,0) 17%,rgba(0,0,0,0) 42%,rgba(0,0,0,.85) 60%,#000 69%)"></div>')
        tag_style = ""
    else:  # 사진이 없으면 빨간 바탕에 글자만
        back = f'<div class="a" style="inset:0;background:linear-gradient(160deg,{RED},#7d070d 70%,#2a0204)"></div>'
        tag_style = "background:#fff;color:" + RED
    note = sl.get("note")
    side = f'<div class="a k" style="right:52px;bottom:96px;font-size:64px;line-height:1.1;text-align:right">{t(note)}</div>' if note else ""
    return "", f"""{back}
<div class="a tag" style="{tag_style}">{t(sl.get("tag"))}</div>
<div class="stack" data-bottom="1046">
  <div class="a k" data-w="980" style="left:50px;font-size:128px">{t(top)}</div>
  <div class="a k gold" data-w="{760 if note else 1000}" data-gap="4" style="left:42px;font-size:300px">{t(big)}</div>
</div>{side}{credit(photo)}"""


def photo_slide(sl, photo, ratio):
    facts = sl.get("facts", [])[:3]
    if not photo:  # 사진이 없으면 표로
        return rows({"title": sl["title"].replace("\n", " "), "rows": facts, "note": sl.get("note")}, None, None)
    if ratio > 1.05:  # 가로 사진: 위에 사진, 아래에 사실
        w = (1080 - 112) // max(1, len(facts))
        cells = "".join(f'<div class="a" style="left:{56 + i * w}px;top:776px"><div class="lab">{t(f["label"])}</div>'
                        f'<div class="k" data-w="{w - 24}" style="display:inline-block;font-size:86px;margin-top:8px;color:{RED if i == 0 else "#111"}">{t(f["value"])}</div></div>'
                        for i, f in enumerate(facts))
        return "light", f"""<img class="ph" src="{photo[0]}" style="left:0;top:0;width:1080px;height:600px">
<div class="a k" data-w="968" style="left:56px;top:642px;font-size:84px">{t(sl["title"].replace(chr(10), " "))}</div>{cells}
<div class="a lab" style="left:58px;bottom:34px;font-size:32px">{t(sl.get("note"))}</div>{credit(photo, "color:#333")}"""
    blocks = "".join(f'<div style="margin-top:44px"><div class="lab">{t(f["label"])}</div>'
                     f'<div class="k" data-w="370" style="display:inline-block;font-size:92px;margin-top:8px;color:{RED if i == 0 else "#111"}">{t(f["value"])}</div></div>'
                     for i, f in enumerate(facts))
    note = f'<div class="lab" style="margin-top:44px;font-size:34px">{t(sl.get("note"))}</div>' if sl.get("note") else ""
    return "light", f"""<img class="a" src="{photo[0]}" style="left:36px;top:46px;width:588px;height:988px;object-fit:contain;mix-blend-mode:multiply">
<div class="a" style="left:664px;top:0;width:380px;height:1000px;display:flex;flex-direction:column;justify-content:center">
  <div><div class="k" data-w="370" style="display:inline-block;font-size:84px;line-height:1.12">{t(sl["title"])}</div></div>{blocks}{note}</div>{credit(photo, "color:#333")}"""


def big(sl, photo, ratio):
    lines = "<br>".join(t(x) for x in sl.get("lines", [])[:3])
    dark = ""
    if photo:
        dark = (f'<img class="ph" src="{photo[0]}" style="inset:0;width:1080px;height:1080px;opacity:.42">'
                '<div class="a" style="inset:0;background:linear-gradient(180deg,rgba(0,0,0,.2),rgba(0,0,0,.75))"></div>')
    strike = ""
    if sl.get("strike"):
        strike = (f'<div class="a k" style="left:56px;top:250px;font-size:250px;opacity:.5">{t(sl["strike"])}</div>'
                  '<div class="a" style="left:46px;top:362px;width:470px;height:26px;background:#fff;transform:rotate(-7deg)"></div>')
    top, ltop = (600, 950) if strike else (200, 650)
    return ("" if photo else "red"), f"""{dark}
<div class="a k" data-w="968" style="left:56px;top:80px;font-size:94px">{t(sl["title"])}</div>{strike}
<div class="a k gold" data-w="1000" style="left:44px;top:{top}px;font-size:300px">{t(sl["big"])}</div>
<div class="a" style="left:60px;top:{ltop}px;font-size:{52 if strike else 58}px;line-height:1.5;letter-spacing:-.035em">{lines}</div>{credit(photo)}"""


def rows(sl, photo, ratio):
    items = sl["rows"][:4]
    step = 198 if len(items) > 3 else 250
    out = "".join(f'<div class="r" style="top:{214 + i * step}px"><span>{t(r["label"])}</span><b data-w="700"{f" style=color:{RED}" if i == 0 else ""}>{t(r["value"])}</b></div>'
                  for i, r in enumerate(items))
    return "light", f"""<div class="a k" data-w="968" style="left:56px;top:64px;font-size:92px">{t(sl["title"])}</div>{out}
<div class="cr" style="color:#333;left:58px;right:auto">{t(sl.get("note"))}</div>"""


KINDS = {"news": news, "photo": photo_slide, "big": big, "rows": rows}


def fonts(root):
    """프리텐다드 (없으면 내려받는다)"""
    d = pathlib.Path(root) / "node_modules" / "pretendard" / "dist" / "public" / "static"
    if not d.exists():
        subprocess.run(["npm", "install", "--silent", "--prefix", str(root), "pretendard@1.3.9"], check=True)
    return "".join(f"@font-face{{font-family:P;font-weight:{w};src:url({(d / f).as_uri()})}}"
                   for w, f in ((900, "Pretendard-Black.otf"), (700, "Pretendard-Bold.otf")))


def page(sl, photo, root):
    if sl["type"] not in KINDS:
        raise SystemExit(f"뉴스 모양에서 쓸 수 있는 장: {', '.join(KINDS)} (지금: {sl['type']})")
    cls, body = KINDS[sl["type"]](sl, photo, photo[2] if photo else None)
    return f'<!doctype html><html><head><meta charset="utf-8"><style>{fonts(root)}{CSS}</style></head><body class="{cls}">{body}{FIT}</body></html>'
