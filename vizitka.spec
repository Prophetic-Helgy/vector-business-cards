# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller, onedir: быстрый старт для Qt/cv2, меньше false-positive антивирусов.
Бренд: Vector Business Cards.
Сборка:  build_exe.bat  (или:  python -m PyInstaller --noconfirm --clean vizitka.spec)
Результат:  dist/VectorBusinessCards/VectorBusinessCards.exe  (+ каталог dist/VectorBusinessCards/_internal).
"""
a = Analysis(
    ['run.py'],
    pathex=['.'],
    binaries=[],
    datas=[('samples', 'samples'), ('fonts', 'fonts'), ('tesseract', 'tesseract'),
           ('лого.jpg', '.')],
    hiddenimports=['pymupdf', 'cv2', 'segno', 'numpy', 'pytesseract', 'PyQt6.QtSvg'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # easyocr/torch-цепь: pymupdf.table -> pandas/scipy -> torch (322 MB мёртвого
    # груза; runtime-проверено: весь проект импортируется без них). lxml — опция
    # fontTools (fallback: stdlib ElementTree), кривые без него работают.
    excludes=['easyocr', 'torch', 'torchvision', 'functorch', 'onnxruntime',
              'pyglet', 'IPython', 'matplotlib', 'mpl_toolkits', 'scipy',
              'networkx', 'sympy', 'pandas', 'fsspec', 'tqdm', 'lxml'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VectorBusinessCards',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='VectorBusinessCards',
)
