@echo off
REM ONE-COMMAND FIX SCRIPT (Windows)

echo.
echo 🔧 Enhanced IndicTrans2 - One-Command Fixer
echo ===========================================
echo.

REM Step 1: Backup original
echo 📦 Creating backup...
if exist enhanced_streamlit_app.py (
    copy enhanced_streamlit_app.py enhanced_streamlit_app.py.backup
    echo    ✓ Backup created: enhanced_streamlit_app.py.backup
) else (
    echo    ! Original app.py not found
)

REM Step 2: Apply fixed version
echo.
echo 🔄 Applying fixes...
copy enhanced_streamlit_app_FIXED.py app.py
echo    ✓ Fixed version deployed: app.py

REM Step 3: Check dependencies
echo.
echo 📋 Checking dependencies...
python -c "import streamlit; print('   ✓ Streamlit OK')" 2>nul || echo    ✗ Streamlit not found - run: pip install streamlit

REM Step 4: Ready
echo.
echo ✅ All fixes applied!
echo.
echo 🚀 Ready to run:
echo    streamlit run app.py
echo.
echo 📋 After running, check logs by clicking '📋 Logs' in the app
echo.

pause
