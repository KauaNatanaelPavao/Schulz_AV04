@echo off
echo ============================================================
echo   BUILD DO EXECUTAVEL - SCHULZ S.A. (MVP METROLOGIA AV 04)
echo ============================================================

pip install --upgrade pyinstaller openpyxl

pyinstaller --noconfirm --onefile --windowed ^
    --name "Schulz_Calibracao" ^
    07_gerador_certificado.py

echo.
echo [OK] Executavel gerado em: dist\Schulz_Calibracao.exe
pause