# -*- coding: utf-8 -*-
"""
ocr_to_pdf.py
將 Paddle OCR 的辨識結果（含座標）與影像合成為帶有內嵌文字的 PDF。
範例假設每個 page 的結構與你提供的 JSON-like 結果相同：
- page['input_path'] : 影像路徑
- page['rec_texts']  : 辨識文字 list
- page['rec_polys']  : 每個文字的多邊形座標 list (ndarray 或 list of points)
- page['rec_boxes']  : (可選) bounding boxes
- page['textline_orientation_angles'] : (可選) 每行文字的角度
"""
import os
import numpy as np
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

def register_font_if_needed(font_path, font_name="CustomFont"):
    if font_path and os.path.exists(font_path):
        try:
            pdfmetrics.registerFont(TTFont(font_name, font_path))
            return font_name
        except Exception as e:
            print("註冊字型失敗:", e)
    # fallback
    return "Helvetica"

def bbox_from_poly(poly):
    """
    poly: numpy array shape (n,2) 或 list of [x,y]。
    return minx, miny, maxx, maxy (int)
    """
    arr = np.array(poly, dtype=int)
    minx = int(arr[:,0].min())
    maxx = int(arr[:,0].max())
    miny = int(arr[:,1].min())
    maxy = int(arr[:,1].max())
    return minx, miny, maxx, maxy

def integrate_ocr_results_to_pdf(pages, out_pdf_path, font_path=None, font_name="CustomFont", invisible_text=True):
    """
    pages: list of OCR page dicts (like your pasted structure)
    out_pdf_path: output PDF path
    font_path: optional path to a TTF that supports required glyphs (e.g., NotoSansCJK)
    font_name: name to register font as in PDF
    invisible_text: if True will try to draw text with zero alpha (so only selectable, not visible)
    """
    # register font (for Chinese support provide a real TTF path)
    chosen_font = register_font_if_needed(font_path, font_name)

    c = None
    # We will create PDF pages iteratively
    # ReportLab creates the file when you call save(); we use a single Canvas for all pages.
    first_page = True
    for page_idx, page in enumerate(pages):
        img_path = page.get("input_path")
        if not img_path or not os.path.exists(img_path):
            print(f"第 {page_idx} 頁影像不存在: {img_path}, 跳過")
            continue

        img = Image.open(img_path)
        img_w, img_h = img.size  # pixels

        if first_page:
            c = canvas.Canvas(out_pdf_path, pagesize=(img_w, img_h))
            first_page = False
        else:
            c.setPageSize((img_w, img_h))

        # draw image covering whole page (origin at bottom-left in PDF)
        # ReportLab drawImage expects path or PIL Image; using path for simplicity
        c.drawImage(img_path, 0, 0, width=img_w, height=img_h)

        rec_texts = page.get("rec_texts", [])
        rec_polys = page.get("rec_polys", None)
        rec_boxes = page.get("rec_boxes", None)
        angles = page.get("textline_orientation_angles", None)

        # Try to set fill alpha to 0 for invisible text if requested and supported
        alpha_supported = False
        if invisible_text:
            try:
                # ReportLab >= x supports setFillAlpha
                c.setFillAlpha(0)
                alpha_supported = True
            except Exception:
                alpha_supported = False
                # not fatal; we'll still draw text but it may be visible

        # iterate through recognized strings
        for i, txt in enumerate(rec_texts):
            if rec_polys and i < len(rec_polys):
                poly = rec_polys[i]
                try:
                    minx, miny, maxx, maxy = bbox_from_poly(poly)
                except Exception:
                    # fallback if poly malformed
                    continue
            elif rec_boxes is not None and i < len(rec_boxes):
                box = rec_boxes[i]
                # box assumed [x1, y1, x2, y2] or similar
                try:
                    minx, miny, maxx, maxy = int(box[0]), int(box[1]), int(box[2]), int(box[3])
                except Exception:
                    continue
            else:
                # no geometry for this item
                continue

            box_w = maxx - minx
            box_h = maxy - miny
            if box_h <= 0:
                box_h = 12

            # estimate font size from detected box height
            font_size = max(6, int(box_h * 0.8))

            # compute PDF coordinates: OCR gives y from top, PDF wants from bottom
            # we place baseline at (minx, pdf_y) where pdf_y = img_h - maxy
            pdf_x = minx
            pdf_y = img_h - maxy  # baseline approx

            # set font
            try:
                c.setFont(chosen_font, font_size)
            except Exception:
                # fallback
                c.setFont("Helvetica", font_size)

            # Optionally handle orientation/rotation per-line (angles[i] in degrees)
            rotate_angle = 0
            if angles and i < len(angles):
                rotate_angle = angles[i] or 0

            if rotate_angle:
                # rotate around text box center
                cx = pdf_x + box_w / 2.0
                cy = pdf_y + box_h / 2.0
                c.saveState()
                c.translate(cx, cy)
                c.rotate(-rotate_angle)  # note sign may need adjustment depending on source
                # drawString draws with origin at left baseline; we offset to account for translate
                draw_x = -box_w / 2.0
                draw_y = -font_size / 2.0  # rough vertical adjustment
                c.drawString(draw_x, draw_y, txt)
                c.restoreState()
            else:
                # normal horizontal text
                c.drawString(pdf_x, pdf_y, txt)

        # restore fill alpha if we set it
        if invisible_text and alpha_supported:
            try:
                c.setFillAlpha(1)
            except Exception:
                pass

        c.showPage()

    if c:
        c.save()
        print("輸出 PDF:", out_pdf_path)
    else:
        raise RuntimeError("未產生任何 PDF 頁面 (可能所有影像路徑都不存在)")

if __name__ == "__main__":
    # 範例使用：假設你的 OCR 結果已經是 pages 這個 list（就是你貼的那個大 dict list）
    # 請把 ocr_results.json 換成真實變數或檔案讀取
    import json
    # 以下只是示範：你應該把 pages 換成你從 paddle OCR 得到的那個 list 物件
    # with open("ocr_results.json", "r", encoding="utf-8") as f:
    #     pages = json.load(f)
    pages = []  # <- 請放入你的 OCR 物件 list

    # 若要支援中文，請提供一個中文 TTF 檔案路徑，例如 NotoSansCJK 或系統的 .ttf
    font_path = r"C:\Windows\Fonts\msjh.ttf"  # Windows 常見中文字型範例（改成你的字型）
    integrate_ocr_results_to_pdf(pages, "out_with_textlayer.pdf", font_path=font_path, font_name="MSJH", invisible_text=True)
