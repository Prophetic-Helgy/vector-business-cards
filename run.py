# -*- coding: utf-8 -*-
"""Точка входа: «Визитка из растра в вектор».

  python run.py            — GUI (PyQt6)
  python run.py --selftest — headless-прогон core: sample -> QR -> SVG -> PDF -> verify (PASS/FAIL)
  python run.py --smoke    — offscreen GUI: конструирование MainApp + сборка sample
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def run_selftest():
    import config
    from core import card_model, pdf_export, verify
    from templates import classic, curves

    ok = True

    def fail(msg):
        nonlocal ok
        ok = False
        print(f"  FAIL: {msg}")

    print("== selftest: sample Card -> QR -> SVG -> PDF -> verify ==")
    try:
        card = card_model.load_sample()
    except Exception as e:
        fail(f"load_sample: {e}")
        print("== RESULT: FAIL ==")
        return 1

    sp = card.spec
    fw, fh = sp.field_w, sp.field_h

    print(f"[1] SVG (поле {fw:g}x{fh:g} мм, trim {sp.trim_w:g}x{sp.trim_h:g}, bleed {sp.bleed:g})")
    front_g = classic.build_front(card, guides=True)
    back_g = classic.build_back(card, guides=True)
    for name, svg in (("front", front_g), ("back", back_g)):
        okxml, err = verify.check_svg_xml(svg)
        if okxml:
            print(f"  {name}.svg XML ok ({len(svg)} байт)")
        else:
            fail(f"{name}.svg XML: {err}")

    # PDF «в кривые»: весь текст -> <path> (fontTools), 0 шрифтов/0 живого текста
    front_p = curves.build_front_curves(card, guides=False)
    back_p = curves.build_back_curves(card, guides=False)
    for name, svg in (("front (кривые)", front_p), ("back (кривые)", back_p)):
        if "<text" in svg:
            fail(f"{name}.svg: остался живой <text>")
        else:
            okxml, err = verify.check_svg_xml(svg)
            if okxml:
                print(f"  {name}.svg XML ok ({len(svg)} байт, без <text>)")
            else:
                fail(f"{name}.svg XML: {err}")

    chrome = config.find_chrome()
    print(f"[2] PDF via Chrome (кривые): {chrome}")
    if not chrome:
        fail("Chrome не найден (поставьте в config.CHROME_CANDIDATES или проверьте путь)")
    else:
        try:
            out = config.ensure_out("selftest")
            fp = os.path.join(out, "front.pdf")
            bp = os.path.join(out, "back.pdf")
            both = os.path.join(out, "both_sides.pdf")
            pdf_export.print_to_pdf(pdf_export.wrap_html(front_p, fw, fh), fp, chrome)
            pdf_export.print_to_pdf(pdf_export.wrap_html(back_p, fw, fh), bp, chrome)
            pdf_export.merge_both(fp, bp, both)
            print(f"  front.pdf, back.pdf, both_sides.pdf -> {out}")

            for name, p in (("front", fp), ("back", bp), ("both", both)):
                a = verify.audit_pdf(p, fw, fh)
                issues = []
                if not a["ok_vector"]:
                    issues.append(f"растр={a['raster']}")
                if not a["ok_curves"]:
                    issues.append(f"не в кривые (шрифты={len(a['fonts'])}, "
                                  f"текст={a['text_chars']}симв)")
                if not a["ok_size"]:
                    issues.append(f"размер {a['page_pt']}")
                if issues:
                    fail(f"{name}.pdf: " + ", ".join(issues))
                else:
                    print(f"  {name}.pdf: стр={a['pages']}, растр=0, шрифты=0, "
                          f"текст=0, размер {a['page_pt'][0]}pt ok (кривые)")

            print("[3] QR-декод из рендера back.pdf (точечный кроп, 600 dpi)")
            regions = [(classic.QR_IG_X, classic.QR_Y, classic.QR_SZ),
                       (classic.QR_TG_X, classic.QR_Y, classic.QR_SZ)]

            # Заглушки обезличенного примера НЕ должны декодироваться
            found = verify.decode_qr_regions(bp, regions, dpi=600)
            print(f"  stub IG -> {found[0]!r}")
            print(f"  stub TG -> {found[1]!r}")
            if found != [None, None]:
                fail("QR-заглушки декодировались: заглушка должна быть нерабочей")
            else:
                print("  заглушки не декодируются ok (нерабочие)")

            # Регрессия: реальные URL по-прежнему печатаются и декодируются
            # (URL подобраны под cv2-детект: матрицы v2/v3 декодируются стабильно)
            import dataclasses
            rc = dataclasses.replace(card, back=dataclasses.replace(
                card.back, qr_ig="https://example.com/vbk-instagram",
                qr_tg="https://example.com/vbk-telegram"))
            rp = os.path.join(out, "back_real.pdf")
            pdf_export.print_to_pdf(
                pdf_export.wrap_html(curves.build_back_curves(rc, guides=False), fw, fh),
                rp, chrome)
            real = verify.decode_qr_regions(rp, regions, dpi=600)
            print(f"  real IG -> {real[0]!r}")
            print(f"  real TG -> {real[1]!r}")
            if real[0] != rc.back.qr_ig or real[1] != rc.back.qr_tg:
                fail("реальные QR не декодированы: ожидается https://example.com/vbk-instagram|telegram")
            else:
                print("  реальные QR декодированы ok (вектор -> печать -> скан)")
        except Exception as e:
            import traceback
            fail(f"PDF/QR: {e}")
            traceback.print_exc()

    # [4] Распознавание (v1.2): headless parse_card на синтетическом back
    tess = config.find_tesseract()
    print(f"[4] Распознавание: parse_card на синтетическом back (tesseract: {tess})")
    if not tess:
        print("  tesseract не установлен — СКИП")
    else:
        try:
            import numpy as np
            from PIL import Image, ImageDraw, ImageFont
            import segno
            from core import card_parse as cp

            # 960x560 = 9:5 -> fallback detect_card_rects «вся картинка»
            pil = Image.new("RGB", (960, 560), (26, 20, 20))  # RGB: тёмный фон
            d = ImageDraw.Draw(pil)
            fnt = lambda px: ImageFont.truetype(
                os.path.join(config.FONTS_DIR, "Montserrat[wght].ttf"), px)
            light = (240, 237, 232)
            d.text((480, 230), "JANE WATTS", font=fnt(45), fill=light, anchor="mm")
            d.text((480, 320), "MANAGER", font=fnt(24), fill=light, anchor="mm")
            d.text((480, 390), "+123 456789", font=fnt(24), fill=light, anchor="mm")
            d.text((480, 450), "youremail@email.com", font=fnt(22),
                   fill=light, anchor="mm")
            # tg QR в правом нижнем углу
            qr = segno.make("https://t.me/selftest")
            n, s = len(qr.matrix), 6
            dark = np.kron(np.array(qr.matrix, dtype=bool),
                           np.ones((s, s), dtype=bool))
            qimg = np.full((dark.shape[0] + 12, dark.shape[0] + 12, 3), 255, np.uint8)
            qimg[6:6 + dark.shape[0], 6:6 + dark.shape[0]][dark] = (20, 20, 20)
            import cv2
            arr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
            y0, x0 = 560 - qimg.shape[0] - 30, 960 - qimg.shape[1] - 30
            arr[y0:y0 + qimg.shape[0], x0:x0 + qimg.shape[1]] = qimg

            try:
                cp.parse_card(arr, tesseract=None)
                fail("TesseractMissing не брошен без tesseract")
            except cp.TesseractMissing:
                print("  TesseractMissing (без tesseract) ok")

            card4, rep4 = cp.parse_card(arr, tesseract=tess, log=lambda m: None)
            ph = "".join(c for c in card4.back.phone if c.isdigit())
            if "123456789" not in ph:
                fail(f"phone: {card4.back.phone!r}")
            else:
                print(f"  phone ok {card4.back.phone!r}")
            if "@" not in card4.back.email or len(card4.back.email) < 10:
                fail(f"email: {card4.back.email!r}")
            else:
                print(f"  email ok {card4.back.email!r}")
            if card4.back.qr_tg != "https://t.me/selftest":
                fail(f"qr_tg: {card4.back.qr_tg!r}")
            else:
                print("  qr_tg декод ok")
            if rep4["sides"] != ["back"]:
                fail(f"sides: {rep4['sides']}")
            else:
                print(f"  sides ok {rep4['sides']}")
            okxml, err = verify.check_svg_xml(classic.build_back(card4))
            if not okxml:
                fail(f"back.svg (после parse): {err}")
            else:
                print("  back.svg (после parse) XML ok")
        except Exception as e:
            import traceback
            fail(f"Распознавание: {e}")
            traceback.print_exc()

    # [5] Флаер: sample -> кривые SVG -> Chrome PDF -> аудит -> QR -> CMYK
    from core import flyer_model, ghostscript
    from templates import flyer as flyer_tpl
    print("[5] Флаер: sample -> SVG (кривые) -> PDF -> verify -> QR")
    try:
        fl = flyer_model.load_sample_flyer()
        ffw, tfh = fl.spec.field_w, fl.spec.field_h
        ffront = flyer_tpl.build_front(fl, guides=False)
        fback, qr_centers = flyer_tpl.build_back(fl, guides=False)
        for name, svg in (("front", ffront), ("back", fback)):
            if "<text" in svg:
                fail(f"флаер {name}.svg: остался живой <text>")
            else:
                okxml, err = verify.check_svg_xml(svg)
                if okxml:
                    print(f"  флаер {name}.svg XML ok ({len(svg)} байт, без <text>)")
                else:
                    fail(f"флаер {name}.svg XML: {err}")

        if not chrome:
            print("  Chrome нет — PDF-шаг флейера пропущен")
        else:
            fout = config.ensure_out("selftest_flyer")
            ffp = os.path.join(fout, "front.pdf")
            fbp = os.path.join(fout, "back.pdf")
            fboth = os.path.join(fout, "both_sides.pdf")
            pdf_export.print_to_pdf(pdf_export.wrap_html(ffront, ffw, tfh), ffp, chrome)
            pdf_export.print_to_pdf(pdf_export.wrap_html(fback, ffw, tfh), fbp, chrome)
            pdf_export.merge_both(ffp, fbp, fboth)
            print(f"  флаер PDF -> {fout} (поле {ffw:g}x{tfh:g} мм)")

            # фон: растр (фото) или 0 (фолбэк-градиент в кривых); Chrome
            # намеренно растровит фото-фон и «стекло» — бюджет 3 на сторону
            def bg_ok(side):
                return bool(getattr(fl, side).photo)
            for name, p, has_bg in (("front", ffp, bg_ok("front")),
                                    ("back", fbp, bg_ok("back")),
                                    ("both", fboth, bg_ok("front") or bg_ok("back"))):
                a = verify.audit_pdf(p, ffw, tfh, bg_raster=has_bg)
                okc = (a["raster"] <= 3 and not a["fonts"] and a["text_chars"] == 0)
                if not (okc and a["ok_size"]):
                    fail(f"флаер {name}.pdf: растр={a['raster']} шрифты={len(a['fonts'])} "
                         f"текст={a['text_chars']}симв размер={a['page_pt']}")
                else:
                    print(f"  флаер {name}.pdf: стр={a['pages']} растр={a['raster']} "
                          f"шрифты=0 текст=0 размер {a['page_pt'][0]}pt ok")
                if name == "both" and a["pages"] != 2:
                    fail(f"флаер both_sides.pdf: стр={a['pages']}, ожидалось 2")

            print("  QR-флаер: заглушки не декодируются, реальные URL декодируются")
            found = verify.decode_qr_regions(fbp, qr_centers, dpi=600)
            if any(f is not None for f in found):
                fail(f"флаер: stub-QR декодировались: {found}")
            else:
                print(f"  stub -> {found} ok (нерабочие)")
            import dataclasses
            rfl = dataclasses.replace(fl, back=dataclasses.replace(
                fl.back, qr_ig="https://example.com/vbk-instagram",
                qr_tg="https://example.com/vbk-telegram"))
            rsvg, rcenters = flyer_tpl.build_back(rfl, guides=False)
            rbp = os.path.join(fout, "back_real.pdf")
            pdf_export.print_to_pdf(pdf_export.wrap_html(rsvg, ffw, tfh), rbp, chrome)
            real = verify.decode_qr_regions(rbp, rcenters, dpi=600)
            if real != [rfl.back.qr_ig, rfl.back.qr_tg]:
                fail(f"флаер: реальные QR не декодированы: {real}")
            else:
                print(f"  real -> {real[0]!r} / {real[1]!r} ok")

            gs = config.find_gs()
            if not gs:
                print("  Ghostscript не найден — CMYK-шаг пропущен "
                      "(winget install ArtifexSoftware.GhostScript)")
            else:
                cmyk = os.path.join(fout, "both_sides_cmyk.pdf")
                if not ghostscript.to_cmyk(fboth, cmyk, gs=gs, log=lambda m: None):
                    fail("флаер: to_cmyk вернул False при найденном Ghostscript")
                else:
                    a = verify.audit_pdf(cmyk, ffw, tfh, bg_raster=True)
                    if a["pages"] != 2 or not a["ok_size"]:
                        fail(f"флаер CMYK: pages={a['pages']} size={a['page_pt']}")
                    else:
                        print(f"  CMYK ok: {os.path.basename(cmyk)}, "
                              f"размер {a['page_pt'][0]}pt")
    except Exception as e:
        import traceback
        fail(f"Флаер: {e}")
        traceback.print_exc()

    print("== RESULT: " + ("PASS" if ok else "FAIL") + " ==")
    return 0 if ok else 1


def run_smoke():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import config
    from PyQt6.QtWidgets import QApplication
    from core import card_model, verify
    from gui.app import MainApp
    from templates import classic

    app = QApplication(sys.argv)
    win = MainApp()
    win.load_card(card_model.load_sample())
    card = win.current_card()
    front = classic.build_front(card)
    back = classic.build_back(card)
    assert "Твоё имя" in front, "front: имя не в SVG"
    assert "Услуга" in back, "back: контент не в SVG"
    okxml, err = verify.check_svg_xml(front)
    assert okxml, f"smoke front SVG XML: {err}"

    # флаер: формат-переключатель + автораскладка + валидные SVG
    from core import flyer_model
    from templates import flyer as flyer_tpl
    win.new_flyer()
    win.load_card(flyer_model.load_sample_flyer())
    assert isinstance(win.current_card(), flyer_model.Flyer), "flyer: тип карточки"
    assert not win._preview._blayout.isVisibleTo(win._preview), \
        "flyer: редактор раскладки должен быть скрыт"
    fsvg = flyer_tpl.build_front(win.current_card())
    bsvg, _ = flyer_tpl.build_back(win.current_card())
    okxml, err = verify.check_svg_xml(fsvg)
    assert okxml, f"smoke flyer front SVG XML: {err}"
    okxml, err = verify.check_svg_xml(bsvg)
    assert okxml, f"smoke flyer back SVG XML: {err}"
    win.new_card()
    assert isinstance(win.current_card(), card_model.Card), "card: возврат к визитке"
    win.close()
    print("== smoke: PASS (MainApp, sample-визитка, sample-флаер, SVG валидны) ==")
    return 0


def main():
    if "--selftest" in sys.argv:
        return run_selftest()
    if "--smoke" in sys.argv:
        return run_smoke()
    from gui.app import main as gui_main
    return gui_main()


if __name__ == "__main__":
    sys.exit(main())
