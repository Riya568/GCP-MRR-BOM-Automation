# Download latest Cyclenerd pricing.yml (weekly GCP rate refresh).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$data = Join-Path $root "data"
New-Item -ItemType Directory -Force -Path $data | Out-Null
$url = "https://github.com/Cyclenerd/google-cloud-pricing-cost-calculator/raw/master/pricing.yml"
$out = Join-Path $data "pricing.yml"
Write-Host "Downloading $url ..."
Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
$info = Get-Item $out
Write-Host "Saved $($info.Length) bytes to $out"
