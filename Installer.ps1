$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$catalog = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'installer-languages.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$culture = (Get-UICulture).Name
$code = $culture.Split('-')[0]
if ($culture -match '^zh') { if ($culture -match 'TW|HK|MO|Hant') {$code='zh-TW'} else {$code='zh-CN'} }
elseif ($culture -eq 'pt-BR') {$code='pt-BR'}
elseif ($code -in @('no','nn')) {$code='nb'}
elseif ($code -eq 'es' -and $culture -ne 'es-ES') {$code='es-419'}
if (-not $catalog.PSObject.Properties[$code]) {$code='en'}
$m = $catalog.PSObject.Properties[$code].Value
$host.UI.RawUI.WindowTitle = 'Darkenstein 3D - Multilingual Patch v1.0.0'
function Test-Game([string]$folder) {
    if ([string]::IsNullOrWhiteSpace($folder)) {return $false}
    foreach ($rel in @('GameAssembly.dll','Darkenstein3D_Data\resources.assets','Darkenstein3D_Data\globalgamemanagers','Darkenstein3D_Data\il2cpp_data\Metadata\global-metadata.dat','Darkenstein3D_Data\level1')) {
        if (-not (Test-Path -LiteralPath (Join-Path $folder $rel) -PathType Leaf)) {return $false}
    }
    return $true
}
function Find-Game {
    $direct = @($PSScriptRoot, (Split-Path -Parent $PSScriptRoot), (Get-Location).Path)
    foreach ($d in $direct) {if (Test-Game $d) {return (Resolve-Path -LiteralPath $d).Path}}
    $roots = @()
    foreach ($r in @('HKCU:\Software\Valve\Steam','HKLM:\SOFTWARE\WOW6432Node\Valve\Steam','HKLM:\SOFTWARE\Valve\Steam')) {
        $v = Get-ItemProperty -LiteralPath $r -ErrorAction SilentlyContinue
        if ($v) { $roots += @($v.SteamPath,$v.InstallPath) }
    }
    if (${env:ProgramFiles(x86)}) {$roots += (Join-Path ${env:ProgramFiles(x86)} 'Steam')}
    if ($env:ProgramFiles) {$roots += (Join-Path $env:ProgramFiles 'Steam')}
    $roots = @($roots | Where-Object {$_ -and (Test-Path -LiteralPath $_ -PathType Container)} | Select-Object -Unique)
    $libraries = @($roots)
    foreach ($root in $roots) {
        $vdf = Join-Path $root 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdf -PathType Leaf) {
            $raw = Get-Content -LiteralPath $vdf -Raw -Encoding UTF8
            foreach ($match in [regex]::Matches($raw,'(?im)^\s*"(?:path|\d+)"\s*"((?:\\.|[^"\\])*)"')) {
                $path = $match.Groups[1].Value.Replace('\\','\')
                if (Test-Path -LiteralPath $path -PathType Container) {$libraries += $path}
            }
        }
    }
    foreach ($lib in ($libraries | Select-Object -Unique)) {
        $apps = Join-Path $lib 'steamapps'
        $common = Join-Path $apps 'common'
        $candidate = Join-Path $common 'Darkenstein 3D'
        if (Test-Game $candidate) {return (Resolve-Path -LiteralPath $candidate).Path}
        if (-not (Test-Path -LiteralPath $apps -PathType Container)) {continue}
        foreach ($manifest in (Get-ChildItem -LiteralPath $apps -Filter 'appmanifest_*.acf' -File -ErrorAction SilentlyContinue)) {
            $raw = Get-Content -LiteralPath $manifest.FullName -Raw -Encoding UTF8
            if ($raw -notmatch '(?im)^\s*"name"\s*"Darkenstein\s*3D"') {continue}
            $match = [regex]::Match($raw,'(?im)^\s*"installdir"\s*"([^"]+)"')
            if ($match.Success) {
                $candidate = Join-Path $common $match.Groups[1].Value
                if (Test-Game $candidate) {return (Resolve-Path -LiteralPath $candidate).Path}
            }
        }
    }
    return $null
}
function Browse-Game([string]$initial) {
    Add-Type -AssemblyName System.Windows.Forms
    $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description = $m.browse
    $dialog.ShowNewFolderButton = $false
    if ($initial -and (Test-Path -LiteralPath $initial)) {$dialog.SelectedPath=$initial}
    try {
        if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {return $dialog.SelectedPath}
    } finally {$dialog.Dispose()}
    return $null
}
function Select-Game {
    $folder = Find-Game
    while ($true) {
        if (Test-Game $folder) {
            Write-Host "`n$($m.found): $folder"
            Write-Host "1 - $($m.ready)`n2 - $($m.change)`n0 - $($m.quit)"
            $c=Read-Host $m.choice
            if ($c -eq '1') {return $folder}
            if ($c -eq '0') {return $null}
            if ($c -ne '2') {Write-Host $m.invalid;continue}
        } else {Write-Host $m.missing}
        $selected = Browse-Game $folder
        if (-not $selected) {return $null}
        $folder = $selected
    }
}
function Probe-Python([string]$exe,[string[]]$prefix) {
    try {
        & $exe @prefix -c 'import sys,json,xml.etree.ElementTree; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {return $false}
}
function Get-Python {
    $portable = Join-Path $PSScriptRoot '.darkenstein-python-3.12.10\python.exe'
    if ((Test-Path -LiteralPath $portable -PathType Leaf) -and (Probe-Python $portable @())) {return @{exe=$portable;prefix=@()}}
    foreach ($name in @('py.exe','python.exe','python3.exe')) {
        foreach ($cmd in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            if ($cmd.Source -match '\\WindowsApps\\') {continue}
            $prefix=@();if ($name -eq 'py.exe') {$prefix=@('-3')}
            if (Probe-Python $cmd.Source $prefix) {return @{exe=$cmd.Source;prefix=$prefix}}
        }
    }
    Write-Host $m.download
    & "$PSHOME\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'Bootstrap-Python.ps1') | Out-Host
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $portable -PathType Leaf)) {throw 'Python bootstrap failed.'}
    if (-not (Probe-Python $portable @())) {throw 'Python runtime validation failed.'}
    return @{exe=$portable;prefix=@()}
}
$rc=0
try {
    Write-Host "Darkenstein 3D - Multilingual Patch v1.0.0`n"
    Write-Host $m.warning
    do {
        Write-Host "`n1 - $($m.install)`n2 - $($m.restore)`n3 - $($m.install) + $($m.skipintro)`n0 - $($m.quit)"
        $choice=Read-Host $m.choice
        if ($choice -notin @('0','1','2','3')) {Write-Host $m.invalid}
    } until ($choice -in @('0','1','2','3'))
    if ($choice -ne '0') {
        $game=Select-Game
        if ($game) {
            $python=Get-Python
            $exe=$python.exe; $prefix=@($python.prefix)
            $argsList=@('-X','utf8',(Join-Path $PSScriptRoot 'Darkenstein.py'),'--game',$game,'--quiet','--progress','--ui-lang',$code)
            if ($choice -eq '2') {$argsList += '--restore'}
            if ($choice -eq '3') {$argsList += '--skip-intro'}
            & $exe @prefix @argsList
            if ($LASTEXITCODE -ne 0) {throw "Exit code: $LASTEXITCODE"}
            if ($choice -eq '2') {Write-Host "`n$($m.restored)"} else {Write-Host "`n$($m.done)"}
        }
    }
} catch {
    Write-Host "$($m.error): $($_.Exception.Message)" -ForegroundColor Red
    $rc=1
} finally {
    Write-Host ''
    [void](Read-Host $m.pause)
}
exit $rc
