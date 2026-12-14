r"""사용 설명서 '화면 구성' 장표용 캡처 만들기(2026-12-14).

실행 중인 앱(기본 http://localhost:8501)을 화면마다 전체 높이로 캡처하고, ui/guide_regions.py의 영역마다
주황 테두리와 번호 원(①, ②, …)을 그려 ui/guide_img/anno_<이름>.png로 저장한다. 번호 = REGIONS 목록 순서.
필요: playwright(+ Edge), Pillow. 화면 구성이 바뀌면 다시 돌린다.

    <playwright가 있는 python> tools/make_guide_shots.py [앱 주소]
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ui.guide_regions import REGIONS, SHOT, selector  # noqa: E402

OUT = ROOT / "ui" / "guide_img"
W = 1600
ORANGE = (234, 88, 12)
FONT = "C:/Windows/Fonts/malgunbd.ttf"


def wait_ready(pg) -> None:
    for _ in range(90):
        pg.wait_for_timeout(1000)
        if (pg.locator('[data-testid="stMain"] [data-testid="stMarkdownContainer"]').count() > 3
                and not pg.get_by_role("button", name="Stop").count()):
            return


def boxes(pg, keys: list[str]) -> list:
    return [pg.evaluate("s => { const e = document.querySelector(s); if (!e) return null;"
                        " const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }", selector(k))
            for k in keys]


def annotate(png: Path, rects: list, out: Path) -> None:
    im = Image.open(png).convert("RGB")
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(FONT, 26)
    for i, r in enumerate(rects, 1):
        if r is None:
            continue
        x, y, w, h = r
        d.rounded_rectangle([x - 3, y - 3, x + w + 3, y + h + 3], radius=12, outline=ORANGE, width=4)
        cx, cy, rad = x + 6, y + 6, 22
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=ORANGE, outline=(255, 255, 255), width=3)
        d.text((cx, cy), str(i), font=font, fill="white", anchor="mm")
    im.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(out, optimize=True)


def main(base: str) -> None:
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        pg = b.new_page(viewport={"width": W, "height": 1000})
        for path, regs in REGIONS.items():
            pg.set_viewport_size({"width": W, "height": 1000})
            pg.goto(f"{base}/{path}", wait_until="domcontentloaded")
            wait_ready(pg)
            h = 0
            for _ in range(4):        # 본문이 안쪽에서 스크롤되므로 창을 본문 높이로 늘려 한 장에 담는다(늘린 뒤 다시 재서 같아질 때까지)
                nh = pg.evaluate("() => Math.max(...['stMain', 'stAppViewContainer', 'stMainBlockContainer'].map("
                                 "t => { const e = document.querySelector(`[data-testid=\"${t}\"]`); return e ? e.scrollHeight : 0; }))")
                if nh <= h:
                    break
                h = nh
                pg.set_viewport_size({"width": W, "height": h + 40})
                pg.wait_for_timeout(3500)
            pg.mouse.move(2, 2)
            rects = boxes(pg, [k for k, _, _ in regs])
            raw = OUT / f"_raw_{SHOT[path]}.png"
            pg.screenshot(path=str(raw))
            annotate(raw, rects, OUT / f"anno_{SHOT[path]}.png")
            raw.unlink()
            missing = [k for (k, _, _), r in zip(regs, rects) if r is None]
            print(f"{SHOT[path]:10s} {h}px 영역 {len(regs)}개" + (f" (못 찾음: {missing})" if missing else ""), flush=True)
        b.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8501")
