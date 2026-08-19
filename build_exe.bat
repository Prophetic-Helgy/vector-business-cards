@echo off
rem Сборка Vector Business Cards: два варианта .exe + портативный ZIP.
rem   onedir  -  dist\VectorBusinessCards\                 (портативный, рекомендуемый)
rem   onefile -  dist\VectorBusinessCards.exe              (единый файл)
rem   zip     -  dist\VectorBusinessCards-1.2-portable.zip (содержимое папки onedir)
rem PyInstaller ставится один раз:  pip install pyinstaller
if exist tesseract\tesseract.exe goto :tess_ok
echo Tesseract не найден: tesseract\tesseract.exe
echo Установите:  winget install UB-Mannheim.TesseractOCR
echo и скопируйте tesseract.exe + tessdata (eng, rus) в tesseract\ в корне репо.
exit /b 1
:tess_ok
python -m PyInstaller --noconfirm --clean vizitka.spec
if errorlevel 1 (
  echo СБОРКА ODEDIR С ОШИБКОЙ
  exit /b 1
)
python -m PyInstaller --noconfirm --clean vizitka_onefile.spec
if errorlevel 1 (
  echo СБОРКА ONEFILE С ОШИБКОЙ
  exit /b 1
)
python -c "import shutil; shutil.make_archive(r'dist\VectorBusinessCards-1.2-portable', 'zip', 'dist', 'VectorBusinessCards')"
if errorlevel 1 (
  echo АРХИВАЦИЯ ZIP С ОШИБКОЙ
  exit /b 1
)
echo Готово:
echo   dist\VectorBusinessCards.exe                   - единый exe (onefile)
echo   dist\VectorBusinessCards\                      - портативная папка (onedir)
echo   dist\VectorBusinessCards-1.2-portable.zip      - портативный ZIP
