@echo off
rem Сборка «обычного» варианта: установщик Inno Setup (dist\VectorBusinessCards-1.2-setup.exe).
rem Предусловие: onedir-сборка dist\VectorBusinessCards\  (build_exe.bat)
rem и Inno Setup 7 (https://jrsoftware.org/isdl.php).
"C:\Program Files (x86)\Inno Setup 7\ISCC.exe" installer.iss
if errorlevel 1 (
  echo СБОРКА УСТАНОВЩИКА С ОШИБКОЙ
  exit /b 1
)
echo Готово: dist\VectorBusinessCards-1.2-setup.exe
