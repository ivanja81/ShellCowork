[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed. No release build was attempted.' }
    & python scripts\build_plugin.py
    if ($LASTEXITCODE -ne 0) { throw 'Package build failed.' }
    & python scripts\build_plugin.py --verify
    if ($LASTEXITCODE -ne 0) { throw 'Built-artifact verification failed. Do not distribute.' }
    & python tests\render_examples.py
    if ($LASTEXITCODE -ne 0) { throw 'Synthetic document generation failed.' }
    Write-Host 'Local validation passed. Draft only: publisher/legal approval and tenant import remain blocked.'
}
finally {
    Pop-Location
}
