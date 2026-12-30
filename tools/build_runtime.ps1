param(
    [string]$OutDir = "",
    [string]$Repo = "Kraiser61/Alfa2-Metin2-DarkLu-Bot",
    [switch]$Publish
)

# Builds the one-time runtime archive (portable Python + models + maps + config)
# and uploads it to the GitHub release tag "runtime-v1".
# The installer (DarkLu_Setup.exe) downloads this archive on first install.

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir   = Split-Path -Parent $ScriptDir
if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path $RootDir "dist\runtime"
}

$stageDir = Join-Path ([System.IO.Path]::GetTempPath()) ("darklu_runtime_pack_" + [guid]::NewGuid().ToString("N"))
$zipName  = "darklu_runtime_v1.zip"
$zipOut   = Join-Path $OutDir $zipName

$IncludeItems = @(
    ".python311",
    "models",
    "maps",
    "templates",
    "config.json",
    "BASLAT.bat",
    "DarkLu_Kaldir.exe"
)

try {
    New-Item -ItemType Directory -Path $stageDir -Force | Out-Null
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

    foreach ($item in $IncludeItems) {
        $src = Join-Path $RootDir $item
        if (-not (Test-Path -LiteralPath $src)) {
            Write-Host "[UYARI] Atlandi (yok): $item" -ForegroundColor Yellow
            continue
        }
        $dst = Join-Path $stageDir $item
        if (Test-Path -LiteralPath $src -PathType Container) {
            & robocopy.exe $src $dst /E /XD "__pycache__" /XF "*.pyc" /NFL /NDL /NJH /NJS /NC /NS | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Kopyalama hatasi: $item" }
        } else {
            Copy-Item -LiteralPath $src -Destination $dst -Force
        }
    }

    if (-not (Test-Path -LiteralPath (Join-Path $stageDir ".python311\python.exe"))) {
        throw "Runtime icin .python311 bulunamadi."
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stageDir "models\genel.onnx"))) {
        throw "Runtime icin models\genel.onnx bulunamadi."
    }

    if (Test-Path -LiteralPath $zipOut) { Remove-Item -LiteralPath $zipOut -Force }
    Compress-Archive -Path (Join-Path $stageDir "*") -DestinationPath $zipOut -Force

    $mb = [math]::Round((Get-Item -LiteralPath $zipOut).Length / 1MB, 1)
    Write-Host "[TAMAM] Runtime hazir: $zipOut ($mb MB)" -ForegroundColor Green

    if ($Publish) {
        $setupExe = Join-Path $RootDir "DarkLu_Setup.exe"
        $assets = @($zipOut)
        if (Test-Path -LiteralPath $setupExe) { $assets += $setupExe }
        Write-Host "[BILGI] GitHub Release yayinlaniyor: $Repo (runtime-v1)..." -ForegroundColor Cyan
        & gh release create "runtime-v1" @assets --repo $Repo --title "DarkLu Setup & Runtime v1" --notes "DarkLu kurulum dosyasi ve tek seferlik runtime paketi." --latest=false
        if ($LASTEXITCODE -ne 0) { throw "gh release create basarisiz oldu (exit $LASTEXITCODE)" }
        # Mark as non-latest so /releases/latest still resolves to the newest version release.
        Write-Host "[TAMAM] Yayinlandi: https://github.com/$Repo/releases/tag/runtime-v1" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "Yayinlamak icin:" -ForegroundColor Yellow
        Write-Host "  gh release create runtime-v1 `"$zipOut`" `"$RootDir\DarkLu_Setup.exe`" --repo $Repo --title `"DarkLu Setup & Runtime v1`" --latest=false"
    }
} finally {
    if (Test-Path -LiteralPath $stageDir) {
        Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
