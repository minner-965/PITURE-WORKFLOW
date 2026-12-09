@echo off
setlocal
for %%I in ("%~dp0..\..\WHFactory") do set "WWH_FACTORY=%%~fI"
set "WWH_VOICE=%WWH_FACTORY%\voice-assets"
set "WWH_PY=%WWH_VOICE%\roaming\VoiceStudio\runtime\.python\cpython-3.11.16-windows-x86_64-none\python.exe"
set "WWH_ENTRY=%WWH_FACTORY%\project\work\migration_factory\voice\portable_voice.py"
set "OMNIVOICE_MOSS_TTS_NANO_DIR=%WWH_VOICE%\legacy-runtime\MOSS-TTS-Nano"
set "OMNIVOICE_MOSS_TTS_MODEL=%WWH_VOICE%\optional-moss\tts"
set "OMNIVOICE_MOSS_TTS_TOKENIZER=%WWH_VOICE%\optional-moss\codec"
if "%~1"=="" (
    "%WWH_PY%" -I -B -X utf8 "%WWH_ENTRY%" desktop --root "%WWH_FACTORY%"
) else (
    "%WWH_PY%" -I -B -X utf8 "%WWH_ENTRY%" %* --root "%WWH_FACTORY%"
)
exit /b %errorlevel%
