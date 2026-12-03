#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tối ưu ảnh cho web — CHẠY SAU KHI CÓ NGƯỜI UP ẢNH QUA PAGES CMS.

Với mỗi ảnh .jpg/.jpeg trong media/images/ (trừ file .thumb), script sẽ:
  1. Chuyển màu sang sRGB CÓ QUẢN LÝ MÀU (ảnh gốc thường ở Adobe RGB -> nếu
     chỉ xoá profile sẽ bị LỆCH MÀU trên web). Đây là bước bắt buộc.
  2. Xoay đúng theo EXIF rồi bỏ EXIF.
  3. Tạo bản ZOOM: ghi đè chính file, cạnh dài tối đa 3200px, chất lượng 90
     (dùng khi bấm xem to / zoom; ~0,5 MB thay vì ảnh gốc 6-8 MB).
  4. CHỈ với ảnh nằm trong "photos" của content/site.json (album): tạo thêm bản
     THUMBNAIL "<tên>.thumb.jpg" cạnh dài 900px, chất lượng 80 (~40 KB; engine
     dùng cho ô nhỏ ở lưới album, tải nhanh). Ảnh ngoài album (bìa, chuyện tình...)
     chỉ được sửa màu/thu nhỏ, KHÔNG tạo thumbnail (engine không dùng).

An toàn chạy lại nhiều lần: ảnh đã tối ưu (<=3200px, đã sRGB, và nếu là ảnh
album thì đã có thumb) sẽ được BỎ QUA, không nén lại (tránh giảm chất lượng).

Cách dùng:
    python3 toi-uu-anh.py
Sau đó:
    git add media/images && git commit -m "Tối ưu ảnh album" && git pull --rebase && git push

Cần: pip install pillow
"""
import glob
import io
import json
import os
import re
import sys

try:
    from PIL import Image, ImageOps, ImageCms
except ImportError:
    sys.exit("Thiếu thư viện Pillow. Cài bằng: pip install pillow")

ROOT = os.path.dirname(os.path.abspath(__file__))
IMG_DIR = os.path.join(ROOT, "media", "images")
SITE_JSON = os.path.join(ROOT, "content", "site.json")
MAX_FULL = 3200   # cạnh dài bản zoom
Q_FULL = 90
MAX_THUMB = 900   # cạnh dài bản thumbnail
Q_THUMB = 80
SRGB = ImageCms.createProfile("sRGB")


def is_thumb(name):
    return ".thumb." in name.lower()


def thumb_name(name):
    # x.jpg -> x.thumb.jpg ; x.jpeg -> x.thumb.jpeg (khớp quy ước của engine)
    return re.sub(r"\.(jpe?g)$", r".thumb.\1", name, flags=re.I)


def to_srgb(im):
    """Trả (ảnh ở sRGB, có-dùng-ICC-hay-không)."""
    icc = im.info.get("icc_profile")
    if icc:
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            return ImageCms.profileToProfile(im, src, SRGB, outputMode="RGB"), True
        except Exception:
            pass
    return im.convert("RGB"), False


def resize_save(im, path, maxedge, q):
    w, h = im.size
    s = min(1, maxedge / max(w, h))
    out = im.resize((round(w * s), round(h * s)), Image.LANCZOS) if s < 1 else im
    # Lưu KHÔNG kèm ICC: ảnh không-thẻ được mọi trình duyệt coi là sRGB (đúng).
    out.save(path, "JPEG", quality=q, optimize=True, progressive=True)
    return out.size, os.path.getsize(path)


def album_basenames():
    """Tên file các ảnh trong album (mảng 'photos' của site.json)."""
    try:
        with open(SITE_JSON, encoding="utf-8") as f:
            data = json.load(f)
        return {os.path.basename(p) for p in data.get("photos", []) if p}
    except Exception as e:
        print("Cảnh báo: không đọc được", SITE_JSON, "-", e)
        return set()


def needs_work(src, is_album):
    """Cần xử lý khi: còn quá to, còn ICC (chưa sRGB), hoặc (ảnh album mà) thiếu thumbnail."""
    if is_album:
        tpath = os.path.join(IMG_DIR, thumb_name(os.path.basename(src)))
        if not os.path.exists(tpath):
            return True
    try:
        im = Image.open(src)
        if max(im.size) > MAX_FULL + 64:
            return True
        if im.info.get("icc_profile"):
            return True
    except Exception:
        return True
    return False


def main():
    if not os.path.isdir(IMG_DIR):
        sys.exit("Không thấy thư mục " + IMG_DIR)
    srcs = sorted(
        p for p in glob.glob(os.path.join(IMG_DIR, "*.jpg")) + glob.glob(os.path.join(IMG_DIR, "*.jpeg"))
        if not is_thumb(os.path.basename(p))
    )
    if not srcs:
        print("Không có ảnh .jpg/.jpeg trong", IMG_DIR)
        return

    album = album_basenames()
    done = 0
    for src in srcs:
        name = os.path.basename(src)
        is_album = name in album
        if not needs_work(src, is_album):
            print("  bỏ qua (đã tối ưu)  " + name)
            continue
        im = ImageOps.exif_transpose(Image.open(src))
        im, had_icc = to_srgb(im)
        (fw, fh), fs = resize_save(im, src, MAX_FULL, Q_FULL)
        tag = "Adobe/ICC->sRGB" if had_icc else "sRGB"
        if is_album:
            tname = thumb_name(name)
            (_, _), ts = resize_save(im, os.path.join(IMG_DIR, tname), MAX_THUMB, Q_THUMB)
            print("  [OK] %-20s %-15s zoom %dx%d %dKB | thumb %dKB"
                  % (name, tag, fw, fh, fs // 1024, ts // 1024))
        else:
            print("  [OK] %-20s %-15s zoom %dx%d %dKB | (ngoài album, không tạo thumb)"
                  % (name, tag, fw, fh, fs // 1024))
        done += 1

    print("\nXong: xử lý %d / %d ảnh." % (done, len(srcs)))
    if done:
        print("Tiếp theo (từ thư mục repo):")
        print('  git add media/images && git commit -m "Toi uu anh album" && git pull --rebase && git push')
    else:
        print("Tất cả ảnh đã tối ưu, không cần làm gì.")


if __name__ == "__main__":
    main()
