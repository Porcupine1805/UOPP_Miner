@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
where javac >nul 2>nul
if errorlevel 1 (
    echo ERROR: javac not found. Install JDK 21 or newer and check PATH.
    exit /b 1
)
where jar >nul 2>nul
if errorlevel 1 (
    echo ERROR: jar not found. Use a full JDK, not only a JRE.
    exit /b 1
)
if not exist build\classes mkdir build\classes
if exist build\sources.txt del build\sources.txt
for /R src %%F in (*.java) do call :source "%%F"
javac --release 21 -encoding UTF-8 -d build\classes @build\sources.txt
if errorlevel 1 exit /b 1
jar --create --file build\uopp.jar -C build\classes .
if errorlevel 1 exit /b 1
echo BUILD OK
exit /b 0
:source
set "uopp_source=%~1"
set "uopp_source=%uopp_source:\=/%"
>>build\sources.txt echo "%uopp_source%"
exit /b 0
