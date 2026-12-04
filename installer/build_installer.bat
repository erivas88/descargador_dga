@echo off
REM Genera el instalador:  installer\Output\Instalador_Descargador_SNIA_<version>.exe
REM Requisitos (solo en el PC donde se construye): Python 3.10+ e Inno Setup 6.
REM
REM FIRMA DE CODIGO (opcional): si defines la variable SIGN_THUMBPRINT con la huella (SHA-1) del certificado
REM instalado en Windows (o en el token USB), se firman el .exe y el instalador con signtool (Windows SDK).
REM   set SIGN_THUMBPRINT=0123456789ABCDEF0123456789ABCDEF01234567
REM   set SIGN_TIMESTAMP=http://timestamp.digicert.com      (opcional; por defecto ese)
REM Sin la variable, el instalador se genera igual, sin firmar.
setlocal
cd /d "%~dp0.."

set "PF86=%ProgramFiles(x86)%"
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%PF86%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" goto :sin_inno

if not defined SIGN_TIMESTAMP set "SIGN_TIMESTAMP=http://timestamp.digicert.com"
set "SIGNTOOL="
if not defined SIGN_THUMBPRINT goto :sin_signtool
for /f "delims=" %%S in ('dir /b /s "%PF86%\Windows Kits\10\bin\signtool.exe" 2^>nul ^| findstr /i "\\x64\\"') do set "SIGNTOOL=%%S"
if not defined SIGNTOOL goto :falta_signtool
echo Firma de codigo ACTIVADA con el certificado %SIGN_THUMBPRINT%
:sin_signtool

echo [1/5] Instalando dependencias de construccion...
python -m pip install -q -r requirements.txt pyinstaller || exit /b 1

echo [2/5] Generando datos de version del .exe...
python installer\make_version_info.py || exit /b 1

echo [3/5] Empaquetando la aplicacion (PyInstaller)...
python -m PyInstaller --noconfirm --clean --noupx --windowed --name Descargador-SNIA ^
  --icon "%CD%\assets\marca_gp.ico" ^
  --version-file "%CD%\build\version_info.txt" ^
  --add-data "%CD%\assets;assets" ^
  --collect-data babel --collect-all tkcalendar ^
  --collect-all curl_cffi ^
  --hidden-import lxml._elementpath --hidden-import babel.numbers ^
  --exclude-module matplotlib --exclude-module scipy --exclude-module pyarrow ^
  --exclude-module IPython --exclude-module pytest --exclude-module numba ^
  --distpath dist --workpath build --specpath build ^
  descargador.py || exit /b 1

call :firmar "dist\Descargador-SNIA\Descargador-SNIA.exe" || exit /b 1

echo [4/5] Creando instalador (Inno Setup)...
"%ISCC%" installer\Descargador_SNIA.iss || exit /b 1
for /f "delims=" %%F in ('dir /b /o-d installer\Output\Instalador_Descargador_SNIA_*.exe') do (
  set "INSTALADOR=installer\Output\%%F"
  goto :hay_instalador
)
echo No se encontro el instalador generado.
exit /b 1
:hay_instalador
call :firmar "%INSTALADOR%" || exit /b 1

echo [5/5] Calculando la huella SHA-256 (para que TI permita el archivo en el antivirus)...
powershell -NoProfile -Command "$f = Get-Item '%INSTALADOR%'; ((Get-FileHash $f -Algorithm SHA256).Hash + ' *' + $f.Name) | Set-Content -Encoding ascii ($f.FullName + '.sha256.txt'); Get-Content ($f.FullName + '.sha256.txt')"

echo.
echo Listo: installer\Output\
dir /b installer\Output
if not defined SIGN_THUMBPRINT echo (Sin firma de codigo: defina SIGN_THUMBPRINT para firmar.)
goto :fin

:firmar
if not defined SIGN_THUMBPRINT exit /b 0
"%SIGNTOOL%" sign /sha1 %SIGN_THUMBPRINT% /fd SHA256 /tr %SIGN_TIMESTAMP% /td SHA256 /d "Descargador SNIA - GP Consultores" %1
exit /b %errorlevel%

:sin_inno
echo No se encontro Inno Setup 6. Instalelo desde https://jrsoftware.org/isdl.php
exit /b 1

:falta_signtool
echo SIGN_THUMBPRINT esta definido pero no se encontro signtool.exe. Instale el "Windows SDK" (componente Signing Tools).
exit /b 1

:fin
endlocal
