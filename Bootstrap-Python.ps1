$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$version = '3.12.10'
$target = Join-Path $PSScriptRoot '.darkenstein-python-3.12.10'
$staging = Join-Path $PSScriptRoot ('.python-download-' + [Guid]::NewGuid().ToString('N'))
try {
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw '64-bit Windows is required.'
    }
    New-Item -ItemType Directory -Path $staging | Out-Null
    $archive = Join-Path $staging 'python.zip'
    $unpacked = Join-Path $staging 'runtime'
    $url = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $url -OutFile $archive -UseBasicParsing -TimeoutSec 180
    $hash = (Get-FileHash -LiteralPath $archive -Algorithm MD5).Hash
    if ($hash -ne 'FE8EF205F2E9C3BA44D0CF9954E1ABD3') {
        throw 'Python archive checksum mismatch.'
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $unpacked
    # The isolated distribution needs the patch directory for assets.py/native.py.
    $pth = Join-Path $unpacked 'python312._pth'
    if (-not (Test-Path -LiteralPath $pth -PathType Leaf)) { throw 'Python configuration not found.' }
    Add-Content -LiteralPath $pth -Value "`r`n.." -Encoding ASCII
    $exe = Join-Path $unpacked 'python.exe'
    & $exe -c 'import sys, json, xml.etree.ElementTree; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)'
    if ($LASTEXITCODE -ne 0) { throw 'Python runtime validation failed.' }
    if (Test-Path -LiteralPath $target) {
        $previous = $target + '.old-' + [Guid]::NewGuid().ToString('N')
        Move-Item -LiteralPath $target -Destination $previous
        Write-Host "Previous runtime retained: $previous"
    }
    Move-Item -LiteralPath $unpacked -Destination $target
    exit 0
} catch {
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue }
}
