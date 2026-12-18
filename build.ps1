# Builds dist\SilverPalace\SilverPalace.exe (one folder; zip it for a release).
# Needs: pip install pyinstaller onnxocr-ppocrv6==0.0.1 onnxruntime opencv-python numpy pillow mss
param([switch]$Public)
$ErrorActionPreference = 'Stop'
$d = $PSScriptRoot
$models = python -c "import onnxocr,pathlib; print(pathlib.Path(onnxocr.__file__).parent/'models'/'ppocrv6'/'small')"
if (-not (Test-Path -LiteralPath "$models/rec/rec.onnx")) { throw "Missing PP-OCRv6 small" }
# -Public: use the original icon_public.ico (for releases). Otherwise a local icon.ico wins if you made one.
$ico = if (-not $Public -and (Test-Path "$d\icon.ico")) { "$d\icon.ico" } else { "$d\icon_public.ico" }
$icon = '--icon', $ico, '--add-data', "$ico;."
$dist = if ($Public) { "$d\dist_public" } else { "$d\dist" }
$hidden = 'coffee','campaign','clicker','pilot','auto','market','strategy','advise','game','look','capture','recog','act','score' | % { '--hidden-import'; $_ }
$ex = 'torch','torchvision','torchaudio','tensorflow','tensorboard','matplotlib','pandas','scipy','IPython','jupyter','notebook',
      'simulate','evaluate_scenarios','evaluate_ocr','audit_hands','sympy','sklearn','transformers','paddle','numba','llvmlite','pyarrow','PyQt5','PyQt6','PySide6','pytest','setuptools' | % { '--exclude-module'; $_ }
python -m PyInstaller --noconfirm --windowed --name SilverPalace --distpath $dist --workpath "$d\build" --specpath "$d\build" `
  --paths $d --paths "$d\coffee" @hidden @ex --exclude-module rapidocr_onnxruntime --add-data "$models;onnxocr/models/ppocrv6/small" `
  --add-data "$d\templates;templates" --add-data "$d\cards.json;." --add-data "$d\ref_desc.json;." --add-data "$d\ocr.ps1;." --add-data "$d\ocr_server.ps1;." `
  --add-data "$d\coffee\ui.npz;." @icon "$d\app.pyw"

if ($LASTEXITCODE) { throw "PyInstaller failed" }
# Image capture never uses the optional FFmpeg video backend.
$bundle = Join-Path $dist 'SilverPalace/_internal'
Get-ChildItem -LiteralPath $bundle -Filter 'opencv_videoio_ffmpeg*.dll' -File -Recurse | ForEach-Object {
    Remove-Item -LiteralPath $_.FullName
}

# Some wheels embed the runtime in the Python extension. Keep the separate
# native API DLL whenever the packed application actually needs it.
$native = Join-Path $bundle 'onnxruntime/capi/onnxruntime.dll'
$parked = Join-Path $d 'build/standalone-ort.dll'
$program = Join-Path $dist 'SilverPalace/SilverPalace.exe'
function Test-PackagedOcr {
    $report = Join-Path $d 'build/sp_selftest.txt'
    if (Test-Path -LiteralPath $report) { Remove-Item -LiteralPath $report }
    $previousTemp = $env:TEMP
    try {
        $env:TEMP = Join-Path $d 'build'
        $proc = Start-Process -FilePath $program -ArgumentList 'selftest' -PassThru -WindowStyle Hidden
    } finally { $env:TEMP = $previousTemp }
    if (-not $proc.WaitForExit(60000)) { throw 'OCR selftest timed out' }
    return ((Test-Path -LiteralPath $report) -and ((Get-Content -LiteralPath $report -Encoding UTF8) -contains 'ok'))
}
$passed = $false
if (Test-Path -LiteralPath $native) {
    Move-Item -LiteralPath $native -Destination $parked -Force
    try { $passed = Test-PackagedOcr }
    finally { if (-not $passed) { Move-Item -LiteralPath $parked -Destination $native } }
}
if (-not $passed -and -not (Test-PackagedOcr)) { throw 'Packaged OCR selftest failed' }

# -Public also makes one shareable file: dist_public\SilverPalace-v<ver>.exe = launcher.py (onefile) + the program zip appended.
# First run unpacks to %LOCALAPPDATA%\SilverPalace\<ver>, later runs start at once. Bump VER in launcher.py per release.
if ($Public) {
  $ver = python -c "import re,sys; print(re.search(r'VER = .([0-9.]+)', open(sys.argv[1], encoding='utf-8').read())[1])" "$d\launcher.py"
  python -m PyInstaller --noconfirm --onefile --windowed --name SilverPalace --icon "$d\icon_public.ico" `
    --distpath "$d\build\launch" --workpath "$d\build\lwork" --specpath "$d\build" "$d\launcher.py"
  if ($LASTEXITCODE) { throw "Launcher build failed" }
  python "$d\package_release.py" $ver
  if ($LASTEXITCODE) { throw "Release packaging failed" }
}
