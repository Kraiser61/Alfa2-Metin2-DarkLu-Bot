param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [string]$Notes = "Uygulama iyilestirmeleri ve performans gelistirmeleri yapildi.",
    [switch]$DepsChanged,
    [string]$Repo = "Kraiser61/Alfa2-Metin2-DarkLu-Bot",
    [string]$OutDir = "",
    [switch]$Publish
)

# Builds the update payload (darklu_patch_vX.zip) + version.json and optionally publishes
# it as a GitHub release. DarkLu_Setup.exe always downloads the latest version.json + patch zip,
# so a fresh setup always installs the newest release.

$ErrorActionPreference = "Stop"

function Get-Sha256Hex([string]$FilePath) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($FilePath)
    try {
        $bytes = $sha.ComputeHash($fs)
        return ([System.BitConverter]::ToString($bytes) -replace '-', '').ToUpperInvariant()
    } finally {
        $fs.Dispose()
        $sha.Dispose()
    }
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir   = Split-Path -Parent $ScriptDir
if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path $RootDir "dist\patch"
}

$cleanVer = ($Version -replace '^[vV]', '').Trim()
try { [void][version]$cleanVer } catch { throw "Gecersiz surum numarasi: $Version (ornek: 4.0.7)" }

$stageDir = Join-Path ([System.IO.Path]::GetTempPath()) ("darklu_pack_" + [guid]::NewGuid().ToString("N"))
$zipName  = "darklu_patch_v$cleanVer.zip"
$zipOut   = Join-Path $OutDir $zipName
$verOut   = Join-Path $OutDir "version.json"

$IncludeItems = @(
    "main.py",
    "src",
    "tools",
    "templates",
    "config.json",
    "requirements-cpu.txt",
    "requirements-cuda.txt",
    "BASLAT.bat",
    "DarkLu_Kaldir.exe"
)

try {
    New-Item -ItemType Directory -Path $stageDir -Force | Out-Null
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

    foreach ($item in $IncludeItems) {
        $src = Join-Path $RootDir $item
        if (-not (Test-Path -LiteralPath $src)) { continue }
        $dst = Join-Path $stageDir $item
        if (Test-Path -LiteralPath $src -PathType Container) {
            & robocopy.exe $src $dst /E /XD "__pycache__" "setup_builder" /XF "*.pyc" /NFL /NDL /NJH /NJS /NC /NS | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Kopyalama hatasi: $item" }
        } else {
            Copy-Item -LiteralPath $src -Destination $dst -Force
        }
    }

    # Write manifest inside zip (without self-referential sha256) and update local version.json
    $manifestObj = [ordered]@{
        version      = $cleanVer
        repo         = $Repo
        version_url  = "https://github.com/$Repo/releases/latest/download/version.json"
        zip_url      = "https://github.com/$Repo/releases/download/v$cleanVer/$zipName"
        sha256       = ""
        deps_changed = [bool]$DepsChanged
        notes        = $Notes
    }

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $stageManifestJson = $manifestObj | ConvertTo-Json -Depth 4
    [System.IO.File]::WriteAllText((Join-Path $stageDir "version.json"), $stageManifestJson, $utf8NoBom)

    if (Test-Path -LiteralPath $zipOut) { Remove-Item -LiteralPath $zipOut -Force }
    Compress-Archive -Path (Join-Path $stageDir "*") -DestinationPath $zipOut -Force

    $hash = Get-Sha256Hex $zipOut
    $manifestObj.sha256 = $hash
    $finalManifestJson = $manifestObj | ConvertTo-Json -Depth 4

    [System.IO.File]::WriteAllText($verOut, $finalManifestJson, $utf8NoBom)
    [System.IO.File]::WriteAllText((Join-Path $RootDir "version.json"), $finalManifestJson, $utf8NoBom)

    $kb = [math]::Round((Get-Item -LiteralPath $zipOut).Length / 1KB, 1)
    Write-Host "[TAMAM] Yama hazir: $zipOut ($kb KB)" -ForegroundColor Green
    Write-Host "[TAMAM] Manifest  : $verOut" -ForegroundColor Green
    Write-Host "        SHA-256   : $hash" -ForegroundColor Cyan

    if ($Publish) {
        $tag = "v$cleanVer"
        $relNotes = if ([string]::IsNullOrWhiteSpace($Notes)) { "Uygulama iyilestirmeleri ve performans gelistirmeleri yapildi." } else { $Notes }
        Write-Host "[BILGI] GitHub Release yayinlaniyor: $Repo ($tag)..." -ForegroundColor Cyan
        & gh release create $tag $zipOut $verOut --repo $Repo --title "DarkLu $tag" --notes $relNotes --latest
        if ($LASTEXITCODE -ne 0) { throw "gh release create basarisiz oldu (exit $LASTEXITCODE)" }
        Write-Host "[TAMAM] Yayinlandi: https://github.com/$Repo/releases/tag/$tag" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "Yayinlamak icin:" -ForegroundColor Yellow
        Write-Host "  gh release create v$cleanVer `"$zipOut`" `"$verOut`" --repo $Repo --title `"DarkLu v$cleanVer`" --latest"
    }
} finally {
    if (Test-Path -LiteralPath $stageDir) {
        Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
