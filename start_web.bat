@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  金融投研智能体 · Web 前端
echo ============================================
echo.
echo  正在启动，稍等几秒...
echo  启动后会自动打开浏览器；如果没自动开，
echo  本机访问： http://localhost:8506
echo  校园网访问： http://10.70.141.63:8506
echo  如果组员无法访问，请先以管理员身份运行：
echo  powershell -ExecutionPolicy Bypass -File scripts\enable_lan_access.ps1
echo  仅把校园网地址发给可信组员，不要暴露到公网。
echo.
echo  关闭窗口 = 停止服务
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0dev.ps1" web
if errorlevel 1 echo [错误] 启动失败。请按上方提示修复后重试。
pause
