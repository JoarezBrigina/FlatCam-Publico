@echo off
setlocal
pushd "%~dp0"
if not exist ".venv-flatcam\Scripts\python.exe" (
    echo O ambiente Python desta copia do FlatCAM ainda nao foi instalado.
    pause
    popd
    exit /b 1
)

".venv-flatcam\Scripts\python.exe" "FlatCAM.py" %*
set "FLATCAM_EXIT=%ERRORLEVEL%"
if not "%FLATCAM_EXIT%"=="0" pause
popd
exit /b %FLATCAM_EXIT%
