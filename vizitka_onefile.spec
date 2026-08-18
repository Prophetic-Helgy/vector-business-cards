# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller, onefile: единый самодостаточный exe («обычный» вариант).
Бренд: Vector Business Cards.
Сборка:  build_exe.bat  (или:  python -m PyInstaller --noconfirm --clean vizitka_onefile.spec)
Результат:  dist/VectorBusinessCards.exe  (один файл).
Особенности: первый запуск медленнее (распаковка во временный каталог),
выше шанс ложных срабатываний антивируса — для «мгновенного» старта
рекомендуется портативный onedir-вариант (vizitka.spec + ZIP).
config.py для onefile: APP_ROOT = каталог exe (out/ рядом), BUNDLE_ROOT = _MEIPASS.
"""
a = Analysis(
    ['run.py'],
    pathex=['.'],
    binaries=[],
    datas=[('samples', 'samples'), ('fonts', 'fonts'), ('лого.jpg', '.')],
    hiddenimports=['pymupdf', 'cv2', 'segno', 'numpy', 'PyQt6.QtSvg'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    exclude_binaries=False,
    name='VectorBusinessCards',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
