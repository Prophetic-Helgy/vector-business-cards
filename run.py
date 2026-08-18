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
    win.close()
    print("== smoke: PASS (MainApp построен, sample собран, SVG валиден) ==")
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
