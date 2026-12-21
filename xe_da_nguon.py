#!/usr/bin/env python3
"""Bổ sung giá niêm yết và ảnh cho dòng xe còn thiếu từ NHIỀU trang báo/xe (đa nguồn).
Chạy SAU fetch_xe.py. Chỉ lấp chỗ trống: dòng xe chưa có phiên bản/giá, hoặc chưa có ảnh hợp lệ.
Không ghi đè dữ liệu lấy từ trang hãng. Giá lăn bánh tính bằng cùng công thức của fetch_xe.py.
Kết quả: cập nhật data/xe_chi_tiet.json và ghi data/xe_da_nguon_bao_cao.json."""
import json, re, sys, time
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from bs4 import BeautifulSoup
import fetch_news as fn
import fetch_xe as fx

DATA = Path("data/xe_chi_tiet.json")
BAO_CAO = Path("data/xe_da_nguon_bao_cao.json")
CFG = json.loads(Path("xe_cau_hinh.json").read_text(encoding="utf-8"))
TIN_CAY = ("vtcnews.vn", "baomoi.com", "vnexpress.net", "baoquocte.vn", "baolamdong.vn", "24h.com.vn", "dantri.com.vn", "thanhnien.vn",
           "tuoitre.vn", "znews.vn", "zingnews.vn", "autopro.com.vn", "oto.com.vn", "bonbanh.com", "danhgiaxe.com", "vietnamnet.vn",
           "laodong.vn", "nld.com.vn", "tienphong.vn", "vietbao.vn", "baotintuc.vn", "soha.vn", "kenh14.vn", "vietgiaitri.com",
           "giaoducthoidai.vn", "baophapluat.vn", "baodautu.vn", "congluan.vn")
GIA = re.compile(r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(triệu|tỷ|tỉ)", re.I)
GIA_DAY_DU = re.compile(r"(?<!\d)(\d{3})\.(\d{3})\.(\d{3})(?!\d)")
DONG_TEN = re.compile(r"^(.{3,70}?)\s*[:–-]\s*(?:giá\s*)?(?:niêm yết\s*)?(\d[\d.,]*\s*(?:triệu|tỷ|tỉ)\b)", re.I)
TIEU_DE_COT = re.compile(r"phiên bản|giá|động cơ|hộp số|thông số|stt|khu vực|tỉnh|hà nội|tp\.?\s*hcm|lệ phí|thuế|bảo hiểm|chi phí|trước bạ|đăng kiểm", re.I)
CHUNG_CHUNG = re.compile(r"fb-thumb|logo|banner|placeholder|favicon|default|share-|noimage|avatar", re.I)
HOM_NAY = date.today().isoformat()


def vnd(s):
    """'458 triệu' | '1,055 tỷ' | '458.000.000' -> số đồng (làm tròn nghìn); ngoài 150 triệu..12 tỷ thì bỏ."""
    s = (s or "").strip()
    m = GIA.search(s)
    if m:
        num, don = m.group(1), m.group(2).lower()
        if don == "triệu":
            v = float(re.sub(r"[.,]", "", num)) if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", num) else float(num.replace(",", "."))
            v *= 1e6
        else:
            v = float(num.replace(",", ".")) * 1e9
    else:
        m = GIA_DAY_DU.search(s)
        if not m:
            return None
        v = float(m.group(1) + m.group(2) + m.group(3))
    v = int(round(v / 1000.0)) * 1000
    return v if 150e6 <= v <= 12e9 else None


def ten_hop_le(t):
    return 3 <= len(t) <= 70 and not TIEU_DE_COT.search(t) and re.search(r"[A-Za-zÀ-ỹ]", t) and not vnd(t)


def doc_gia_trang(soup):
    """Đọc cặp (tên phiên bản -> giá niêm yết) từ bảng, nếu không có thì từ dòng dạng 'Tên: 458 triệu'."""
    kq = {}
    for tr in soup.find_all("tr"):
        o = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(o) >= 2 and ten_hop_le(o[0]):
            g = next((vnd(c) for c in o[1:] if vnd(c)), None)
            if g:
                kq.setdefault(o[0], g)
    if not kq:
        for e in soup.find_all(["li", "p"]):
            m = DONG_TEN.match(e.get_text(" ", strip=True))
            if m and ten_hop_le(m.group(1)) and vnd(m.group(2)):
                kq.setdefault(m.group(1), vnd(m.group(2)))
    return kq


def tim_trang(hang, dong, tu_khoa):
    d = date.today()
    q = f"giá xe {hang} {dong} niêm yết lăn bánh tháng {d.month}/{d.year}"
    ds = []
    for ham in (lambda: fn.tim_bing(q), lambda: fn.tim_google(q, 60)):
        try:
            ds += ham()
        except Exception as e:
            print("   tìm lỗi:", type(e).__name__, str(e)[:80])
    tk = [fn.bo_dau(t).lower() for t in tu_khoa]
    kq, seen = [], set()
    for t in ds:
        u = t.get("url") or ""
        mien = urlparse(u).netloc.replace("www.", "")
        if not u or u in seen or not any(mien == x or mien.endswith("." + x) for x in TIN_CAY):
            continue
        tit = fn.bo_dau(t.get("title", "")).lower()
        if not any(k in tit for k in tk):
            continue
        seen.add(u)
        kq.append((mien, u, t.get("title", "")))
    return kq[:6]


def doc_trang(u):
    try:
        raw = fn.tai(u, timeout=20).decode("utf-8", "ignore")
    except Exception as e:
        print("   không tải được", u[:70], type(e).__name__)
        return None
    soup = BeautifulSoup(raw, "lxml")
    og = soup.find("meta", attrs={"property": "og:image"})
    gia = doc_gia_trang(soup)
    if len(gia) > 14:      # bảng gom nhiều dòng xe: không gán được cho một dòng
        gia = {}
    return {"gia": gia, "anh": (og.get("content") if og else None)}


def gop_phien_ban(trang, hang, dong):
    """Gộp tên phiên bản giữa các trang; chọn giá nhiều trang (khác trang) đồng thuận nhất."""
    bo = set(re.findall(r"[a-z0-9.]+", fx.kd(hang + " " + dong))) | {"toyota", "honda", "hyundai", "kia", "suzuki", "vinfast", "mitsubishi"}
    nhom = []
    for mien, u, g in trang:
        for ten, p in g.items():
            for n in nhom:
                if fx.ghep_ten(ten, n["ten"], bo) >= 0.6:
                    n["v"].append((mien, p, u)); break
            else:
                nhom.append({"ten": ten, "v": [(mien, p, u)]})
    kq = []
    for n in nhom:
        theo_gia = {}
        for mien, p, u in n["v"]:
            theo_gia.setdefault(p, {})[mien] = u
        gia = sorted(theo_gia, key=lambda p: (-len(theo_gia[p]), p))[0]     # nhiều trang đồng thuận nhất, hòa thì lấy giá thấp
        so_trang = len(theo_gia[gia])
        ten = re.sub(rf"^{re.escape(hang)}\s+{re.escape(dong)}\s*", "", n["ten"], flags=re.I).strip(" -–:") or n["ten"]
        kq.append({"ten": ten, "gia": gia, "so_trang": so_trang, "url": next(iter(theo_gia[gia].values()))})
    if len(kq) > 12:
        kq = [k for k in kq if k["so_trang"] >= 2]
    return sorted(kq, key=lambda k: k["gia"])


def anh_hop_le(url, da_dung):
    """Ảnh đại diện hợp lệ: không chung chung, rộng >= 700px, tỉ lệ ngang, chưa dùng cho xe khác."""
    if not url or CHUNG_CHUNG.search(url) or url in da_dung:
        return False
    try:
        from PIL import Image
        im = Image.open(BytesIO(fn.tai(url, timeout=25)))
        w, h = im.size
        return w >= 700 and h >= 350 and 1.2 <= w / h <= 2.3
    except Exception:
        return False


def anh_da_co(m):
    return [a for a in m.get("hinh_anh", []) if a and (a.get("file") or a.get("anh_url")) and not CHUNG_CHUNG.search(a.get("nguon") or a.get("anh_url") or "")]


def main():
    du_lieu = json.loads(DATA.read_text(encoding="utf-8"))
    fn.HAN_CHOT = time.time() + 35 * 60
    cfg_dong = {(h["hang"], d["dong"]): d for h in CFG["hang"] for d in h["dong"]}
    da_dung = {a.get("anh_url") or a.get("nguon") for m in du_lieu["xe"] for a in m.get("hinh_anh", [])}
    bao_cao = []
    for m in du_lieu["xe"]:
        thieu_gia = not any(p.get("gia_niem_yet") for p in m.get("phien_ban", []))
        thieu_anh = not anh_da_co(m)
        if not (thieu_gia or thieu_anh):
            continue
        if time.time() > fn.HAN_CHOT:
            bao_cao.append({"xe": f"{m['hang']} {m['dong']}", "ket_qua": "bỏ qua (hết thời gian)"}); continue
        cf = cfg_dong.get((m["hang"], m["dong"]), {})
        print("Bổ sung:", m["hang"], m["dong"], "| thiếu:", "giá " if thieu_gia else "", "ảnh" if thieu_anh else "", flush=True)
        ds = tim_trang(m["hang"], m["dong"], cf.get("tu_khoa") or [m["dong"]])
        trang = []
        for mien, u, tit in ds:
            r = doc_trang(u)
            if r:
                trang.append((mien, u, r))
        r_bc = {"xe": f"{m['hang']} {m['dong']}", "trang_tim_thay": [u for _, u, _ in trang]}
        if thieu_gia:
            pb = gop_phien_ban([(a, b, c["gia"]) for a, b, c in trang if c["gia"]], m["hang"], m["dong"])
            if pb:
                m["phien_ban"] = [{
                    "ten": k["ten"], "gia_niem_yet": k["gia"], "cho_ngoi": cf.get("cho_ngoi"),
                    "lan_banh": fx.lan_banh(k["gia"], cf.get("cho_ngoi"), m.get("loai", "xe_con"), cf.get("dien", False), CFG["lephi"]),
                    "nguon_gia": {"url": k["url"], "ngay": HOM_NAY, "loai": "bao_chi_da_nguon" if k["so_trang"] >= 2 else "bao_chi_1_nguon"},
                    "muc_tin_cay": "da_nguon" if k["so_trang"] >= 2 else "mot_nguon", "thong_so": {"chuan": {}, "tho": []}} for k in pb]
                m["gia_tu"] = pb[0]["gia"]
                m["trang_thai"] = "gia_bao_chi"
                r_bc["gia"] = [(k["ten"], k["gia"], k["so_trang"]) for k in pb]
            else:
                r_bc["gia"] = "không đọc được bảng giá từ các trang tìm thấy"
        if thieu_anh:
            for mien, u, c in sorted(trang, key=lambda t: TIN_CAY.index(t[0]) if t[0] in TIN_CAY else 99):
                if anh_hop_le(c["anh"], da_dung):
                    m.setdefault("hinh_anh", []).append({"anh_url": c["anh"], "nguon": "bài báo " + mien, "trang": u, "loai": "bai_bao"})
                    da_dung.add(c["anh"]); r_bc["anh"] = c["anh"]; break
            else:
                r_bc["anh"] = "chưa tìm được ảnh hợp lệ"
        bao_cao.append(r_bc)
    DATA.write_text(json.dumps(du_lieu, ensure_ascii=False, indent=1), encoding="utf-8")
    BAO_CAO.write_text(json.dumps({"ngay": HOM_NAY, "ket_qua": bao_cao}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Xong. Đã xử lý", len(bao_cao), "dòng xe. Báo cáo:", BAO_CAO)


if __name__ == "__main__":
    main()
