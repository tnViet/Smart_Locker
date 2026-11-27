@echo off
setlocal
cd /d "%~dp0"

echo ==================================================================
echo   KHOI DONG HE THONG SMART LOCKER (DOCKER BACKEND + SEED DATA)
echo ==================================================================

docker info >nul 2>&1
if errorlevel 1 (
    echo [1/3] Dang bat Docker Desktop, vui long cho 15-20 giay...
    start "" "C:\Users\ADMIN\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe"
)

:wait_docker
docker info >nul 2>&1
if errorlevel 1 (
    timeout /t 2 /nobreak >nul
    goto wait_docker
)

echo [2/3] Docker Engine da san sang! Dang bat container db va backend (cong 9000)...
docker-compose up -d

echo [3/3] Dang khoi tao tai khoan admin/123 va du lieu mau...
timeout /t 3 /nobreak >nul
docker-compose exec backend python seed_demo.py

echo.
echo ==================================================================
echo   HOAN TAT! Backend dang chay tai http://localhost:9000/api/v1
echo   Mo trinh duyet tai: http://localhost:5173/login (admin / 123)
echo ==================================================================
pause
