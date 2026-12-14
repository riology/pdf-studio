<#
.SYNOPSIS
  Updates release/manifest.json with the SHA-256 hash and GitHub Release URL for dist\PDFStudio-Setup.exe.
.EXAMPLE
  .\release\make_release.ps1 -Version "2.1.0" -Repo "yourname/pdf-studio" -Highlight "Faster page rendering"
#>
param(
  [Parameter(Mandatory = $true)][string]$Version,
  [Parameter(Mandatory = $true)][string]$Repo,
  [string[]]$Highlight = @("Bug fixes and performance improvements."),
  [string]$SetupPath = "dist\PDFStudio-Setup.exe"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$setup = Join-Path $root $SetupPath
if (-not (Test-Path $setup)) {
  throw "Setup EXE not found at $setup. Build it first."
}

$hash = (Get-FileHash -Path $setup -Algorithm SHA256).Hash.ToLowerInvariant()
$manifestPath = Join-Path $PSScriptRoot "manifest.json"
$manifest = Get-Content -Raw -Path $manifestPath | ConvertFrom-Json

$today = (Get-Date).ToString("yyyy-MM-dd")
$manifest.version = $Version
$manifest.published_at = $today
$manifest.download_url = "https://github.com/$Repo/releases/download/v$Version/PDFStudio-Setup.exe"
$manifest.sha256 = $hash
$manifest.notes_url = "https://github.com/$Repo/releases/tag/v$Version"

$entry = [PSCustomObject]@{
  version    = $Version
  date       = $today
  highlights = @($Highlight)
}
$existing = @($manifest.changelog | Where-Object { $_.version -ne $Version })
$manifest.changelog = @($entry) + $existing

$manifest | ConvertTo-Json -Depth 6 | Set-Content -Path $manifestPath -Encoding UTF8

Write-Host "Updated $manifestPath"
Write-Host "  Version : $Version"
Write-Host "  SHA-256 : $hash"
Write-Host "  URL     : $($manifest.download_url)"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Commit and push release/manifest.json to GitHub."
Write-Host "  2. Create GitHub Release tag v$Version and attach dist\PDFStudio-Setup.exe."
