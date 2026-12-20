#!/usr/bin/env python3
"""Dò trang hãng xe và trang bảng giá: chỉ ĐỌC và ghi lại cấu trúc, KHÔNG sửa dữ liệu xe.
Kết quả: data/debug_xe.json (tình trạng tải trang, link, ảnh lớn, bảng giá...) để Claude viết bộ đọc đúng."""
import json, re, sys
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

URLS = [
    # Toyota: trang giá chính thức + danh sách xe + 2 trang dòng xe
    "https://www.toyota.com.vn/tin-tuc/thong-tin-bo-tro/gia-toyota-45580",
    "https://www.toyota.com.vn/danh-sach-xe",
    "https://www.toyota.com.vn/vios",
    "https://www.toyota.com.vn/fortuner",
    # Các hãng đang lỗi (không tìm thấy trang xe)
    "https://hyundai.com/vn/vi/oto",
    "https://www.kia.com/vn/vehicles.html",
    "https://www.suzuki.com.vn/o-to",
    "https://vinfastauto.com/vn_vi/oto",
    "https://www.honda.com.vn/o-to",
    "https://www.mitsubishi-motors.com.vn/",
    # Nguồn đối chiếu giá (bảng giá xe mới theo dòng xe)
    "https://bonbanh.com/gia-xe-oto-toyota-vios",
]
CHAN = re.compile(r"access denied|just a moment|captcha|cloudflare|are you a human|403 forbidden|request blocked|attention required", re.I)
JS_IMG = """els => els.map(e => ({src: e.currentSrc || e.src, alt: (e.alt||'').slice(0,80), w: e.naturalWidth, h: e.naturalHeight}))
  .filter(i => i.src && i.w >= 400).slice(0, 60)"""
JS_LINK = "els => els.map(e => [(e.innerText||'').trim().slice(0,60), e.href])"

def do(page, url):
    r = {"url": url}
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        r["http"] = resp.status if resp else None
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            r["ghi_chu_mang"] = "networkidle quá 12 giây (vẫn đọc tiếp)"
        for _ in range(6):                      # cuộn để ảnh lười tải hiện ra
            page.mouse.wheel(0, 1800); page.wait_for_timeout(500)
        r["final_url"] = page.url
        r["title"] = page.title()
        txt = page.inner_text("body")
        r["text_len"] = len(txt)
        r["text_dau"] = txt[:1500]
        r["bi_chan"] = bool(CHAN.search(txt[:3000] + " " + r["title"]))
        host = urlparse(page.url).netloc.replace("www.", "")
        seen, links = set(), []
        for t, h in page.eval_on_selector_all("a[href]", JS_LINK):
            if h in seen or host not in h:
                continue
            seen.add(h); links.append([t, h])
        r["so_link"] = len(links); r["links"] = links[:150]
        r["anh_lon"] = page.eval_on_selector_all("img", JS_IMG)
        try:
            r["og_image"] = page.eval_on_selector('meta[property="og:image"]', "e => e.content")
        except Exception:
            r["og_image"] = None
        r["so_bang"] = page.eval_on_selector_all("table", "els => els.length")
        r["bang_dau"] = page.eval_on_selector_all("table", "els => els.slice(0,2).map(e => e.innerText.slice(0,1800))")
        r["json_ld"] = page.eval_on_selector_all('script[type="application/ld+json"]', "els => els.slice(0,3).map(e => e.textContent.slice(0,1200))")
    except Exception as e:
        r["loi"] = f"{type(e).__name__}: {str(e)[:300]}"
    return r

MAU = {"Toyota": ["Vios", "Fortuner", "Corolla Cross"], "Honda": ["City", "CR-V", "Accord"], "Hyundai": ["Santa Fe", "Accent", "Creta"],
       "Kia": ["Seltos", "Carnival", "Morning"], "Suzuki": ["Fronx", "Swift", "XL7 Hybrid"], "Mitsubishi": ["Xpander", "Attrage", "Triton"],
       "VinFast": ["VF 5", "VF 7", "VF 3"]}

def chuan(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())

def tu_dong(page, kq):
    """Từ link thu được ở các trang danh sách, vào vài dòng xe mẫu của từng hãng (nếu tìm thấy link khớp tên)."""
    da = {r["url"] for r in kq}
    for r in list(kq):
        for ten in [t for hs in MAU.values() for t in hs]:
            for t, h in r.get("links", []):
                if chuan(ten) in chuan(h + t) and h not in da and len(da) < 70:
                    print("Do (tự tìm):", h, flush=True)
                    da.add(h); kq.append(do(page, h)); kq[-1]["tim_tu"] = r["url"]; kq[-1]["dong_mau"] = ten
                    break
    # trang bảng giá mẫu trên bonbanh cho từng dòng mẫu (đối chiếu giá)
    for hang, ds in MAU.items():
        for d in ds[:1]:
            u = "https://bonbanh.com/gia-xe-oto-%s-%s" % (hang.lower(), re.sub(r"[^a-z0-9]+", "-", d.lower()).strip("-"))
            if u not in da:
                print("Do (bảng giá):", u, flush=True); da.add(u); kq.append(do(page, u))

def main():
    urls = sys.argv[1:] or URLS
    kq = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(locale="vi-VN", viewport={"width": 1366, "height": 900},
                            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")
        page = ctx.new_page()
        for u in urls:
            print("Do:", u, flush=True)
            kq.append(do(page, u))
            print("  ->", kq[-1].get("http"), kq[-1].get("title"), "| chặn:", kq[-1].get("bi_chan"), "| lỗi:", kq[-1].get("loi"), flush=True)
        if not sys.argv[1:]:
            tu_dong(page, kq)
        b.close()
    Path("data").mkdir(exist_ok=True)
    Path("data/debug_xe.json").write_text(json.dumps(kq, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Đã ghi data/debug_xe.json")

if __name__ == "__main__":
    main()
