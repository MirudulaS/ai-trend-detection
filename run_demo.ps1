Write-Output "1) generate dummy articles"
python .\tools\dummy_fetch.py --out .\data\raw\demo.ndjson

Write-Output "2) analyze (dummy analyzer)"
python .\tools\dummy_analyze.py .\data\raw\demo.ndjson --out .\outputs\emerging_terms.json

Write-Output "3) clean"
python .\tools\clean_terms.py .\outputs\emerging_terms.json --min-doc-freq 1

Write-Output "4) copy cleaned output to final_trends.json"
Copy-Item .\outputs\inspections\clean_top_terms.json .\outputs\final_trends.json -Force

Write-Output "Demo finished. Outputs:"
Get-ChildItem .\outputs\inspections\clean_top_terms.json, .\outputs\final_trends.json
Write-Output "Open outputs\inspections\clean_top_terms.json to review."