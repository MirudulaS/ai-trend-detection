# run_daily.ps1 - put in project root
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$PROJECT = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $PROJECT

# Activate venv (adjust path if different)
$venvActivate = Join-Path $PROJECT "venv\Scripts\Activate.ps1"
if (-Not (Test-Path $venvActivate)) {
    Write-Error "Virtualenv activate script not found at $venvActivate. Activate venv manually."
    exit 1
}
& $venvActivate

$today = Get-Date -Format yyyyMMdd
Write-Host "Fetching articles..."
python src\fetch_articles.py --output data\raw_articles_$today.json

Write-Host "Running KeyBERT analyze..."
python src\analyze.py --input data\raw_articles_$today.json --output outputs\emerging_terms_$today.json --min-docs 1 --top-k 200

Write-Host "Running final postprocessor..."
# copy latest emerging_terms as inputs/emerging_terms.json so postprocessor uses single path
Copy-Item -Path outputs\emerging_terms_$today.json -Destination outputs\emerging_terms.json -Force
python postprocess_final.py | Tee-Object -FilePath outputs\cleaned_trends_$today.txt

Write-Host "Done. Outputs:"
Write-Host "  outputs\emerging_terms_$today.json"
Write-Host "  outputs\cleaned_trends_$today.txt"
Pop-Location