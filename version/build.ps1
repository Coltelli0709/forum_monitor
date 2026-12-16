param(
    [string]$ElectronModules,
    [string]$OutputDirectory = $PSScriptRoot,
    [ValidateSet('All', 'Backend', 'Package')]
    [string]$Stage = 'All'
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$project = Split-Path $PSScriptRoot
$frontend = Join-Path $project 'frontend'
$build = Join-Path $PSScriptRoot '.build'
$installed = Join-Path $build 'python-packages'
$previousPythonPath = $env:PYTHONPATH
$previousBuilderCache = $env:ELECTRON_BUILDER_CACHE
$previousPath = $env:PATH
$savedCache = @{}
foreach ($key in "TEMP", "TMP", "PIP_CACHE_DIR", "PYINSTALLER_CONFIG_DIR", "ELECTRON_CACHE", "npm_config_cache") {
    $savedCache[$key] = [Environment]::GetEnvironmentVariable($key)
    $cache = Join-Path $build "cache/$key"
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    [Environment]::SetEnvironmentVariable($key, $cache)
}

try {
    if ($Stage -ne 'Package') {
        $venvPath = Join-Path $build 'venv'
        $python = Join-Path $venvPath 'Scripts/python.exe'
        if (-not (Test-Path $python)) {
            python -m venv --without-pip $venvPath
        }
        if (-not (Test-Path (Join-Path $installed 'PyInstaller'))) {
            python -m pip install --target $installed -r (Join-Path $project 'requirements.txt') 'pyinstaller==6.22.3'
        }
        if (-not (Test-Path (Join-Path $installed 'pymupdf'))) {
            python -m pip install --target $installed 'PyMuPDF>=1.24,<2'
        }
        $env:PYTHONPATH = $installed
        $pythonHome = & $python -c 'import sys; print(sys.base_prefix)'
        $condaDlls = Join-Path $pythonHome 'Library/bin'
        $sslBinaries = @()
        if (Test-Path (Join-Path $condaDlls 'libssl-3-x64.dll')) {
            $env:PATH = "$condaDlls;$previousPath"
            foreach ($name in 'libssl-3-x64.dll', 'libcrypto-3-x64.dll') {
                $sslBinaries += '--add-binary', "$(Join-Path $condaDlls $name):."
            }
        }
        & $python -m PyInstaller --noconfirm --log-level WARN --onedir --name monitor-backend `
            --distpath (Join-Path $build 'backend') --workpath (Join-Path $build 'pyinstaller') `
            --specpath $build --paths $project --paths $installed `
            --collect-submodules uvicorn --collect-data playwright --collect-binaries onnxruntime `
            --collect-data rapidocr --collect-submodules rapidocr.inference_engine.onnxruntime --collect-all pymupdf `
            @sslBinaries (Join-Path $project 'backend/api/server.py')
    }

    if ($Stage -ne 'Backend') {
        $env:ELECTRON_BUILDER_CACHE = Join-Path $build 'electron-builder-cache'
        if (-not $ElectronModules) {
            $ElectronModules = Join-Path $frontend 'node_modules'
        }
        $modules = (Resolve-Path -LiteralPath $ElectronModules).Path
        $electron = Join-Path $modules 'electron/dist'
        $builder = Join-Path $modules 'electron-builder/out/cli/cli.js'
        $electronVersion = (Get-Content -Raw (Join-Path $electron 'version')).Trim()
        $output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
        Push-Location $frontend
        try {
            node $builder --win dir --x64 "--config.electronDist=$electron" `
                "--config.electronVersion=$electronVersion" "--config.directories.output=$output" `
                '--config.npmRebuild=false'
        } finally {
            Pop-Location
        }
        $release = Join-Path $output 'forum-monitor-v2.2'
        if (Test-Path -LiteralPath $release) { throw "请指定新的输出目录，避免覆盖已有程序和数据：$release" }
        Rename-Item -LiteralPath (Join-Path $output 'win-unpacked') -NewName 'forum-monitor-v2.2'
        Get-Item -LiteralPath (Join-Path $release 'Monitor.exe')
    }
} finally {
    foreach ($key in $savedCache.Keys) { [Environment]::SetEnvironmentVariable($key, $savedCache[$key]) }
    $env:PYTHONPATH = $previousPythonPath
    $env:ELECTRON_BUILDER_CACHE = $previousBuilderCache
    $env:PATH = $previousPath
}
