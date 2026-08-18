@echo off
rem Сборка VectorBusinessCards.exe (PyInstaller, onedir). Результат: dist\VectorBusinessCards\VectorBusinessCards.exe
python -m PyInstaller --noconfirm --clean vizitka.spec
if errorlevel 1 (
  echo СБОРКА С ОШИБКОЙ
  exit /b 1
)
echo Готово: dist\VectorBusinessCards\VectorBusinessCards.exe
