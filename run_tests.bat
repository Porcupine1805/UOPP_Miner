@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
call "%~dp0build.bat"
if errorlevel 1 exit /b 1
java -ea -cp build\classes org.uopp.test.SelfTest
if errorlevel 1 exit /b 1
java -ea -cp build\classes org.uopp.test.RegressionTest
if errorlevel 1 exit /b 1
java -ea -cp build\classes org.uopp.test.WindowBaselineTest
if errorlevel 1 exit /b 1
java -ea -cp build\classes org.uopp.test.BoundaryTest
if errorlevel 1 exit /b 1
java -ea -cp build\classes org.uopp.test.ExactArithmeticTest
if errorlevel 1 exit /b 1
echo ALL WINDOWS TESTS PASSED
exit /b 0
