# Installs the `coldcase` command on Windows. Run it again to update.
#
#   COLDCASE_BIN  folder to install into (default %LOCALAPPDATA%\Programs\coldcase)
#   COLDCASE_URL  where to download from (for testing)
#
# Uses throw, never exit: under `irm | iex`, exit would close the user's window.

function Install-Coldcase {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $url = $env:COLDCASE_URL
    if (-not $url) { $url = 'https://github.com/BeatsByTrobi/coldcase/releases/latest/download' }
    $bin = $env:COLDCASE_BIN
    if (-not $bin) { $bin = Join-Path $env:LOCALAPPDATA 'Programs\coldcase' }

    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'coldcase: git is required. Run "winget install Git.Git", open a new window, then try again.'
    }

    # The Microsoft Store puts a fake python.exe on PATH, so run it to be sure.
    $python = $null
    foreach ($try in 'py -3', 'python') {
        $exe, $rest = $try -split ' '
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $ok = & $exe @rest -c 'import sys; print(sys.version_info >= (3, 9))' 2>$null
            if ("$ok".Trim() -eq 'True') { $python = $try; break }
        } catch { }
    }
    if (-not $python) {
        throw 'coldcase: Python 3.9 or newer is required. Run "winget install Python.Python.3.13", open a new window, then try again.'
    }

    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    $new = Join-Path $bin 'coldcase.new.pyz'
    try {
        Invoke-WebRequest -UseBasicParsing "$url/coldcase.pyz" -OutFile $new
        $exe, $rest = $python -split ' '
        $version = & $exe @rest $new --version
        if ($LASTEXITCODE -ne 0) { throw 'coldcase: the download is damaged; nothing was installed.' }
        Move-Item -Force $new (Join-Path $bin 'coldcase.pyz')
    } finally {
        Remove-Item -Force -ErrorAction SilentlyContinue $new
    }
    Set-Content -Encoding ascii -Path (Join-Path $bin 'coldcase.cmd') -Value "@$python `"%~dp0coldcase.pyz`" %*"
    Write-Host "Installed $version to $bin"

    # Edit the registry directly: the simple API would expand %VARS% in PATH.
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    try {
        $path = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
        if (($path -split ';') -notcontains $bin) {
            $joined = (@($path.TrimEnd(';'), $bin) | Where-Object { $_ }) -join ';'
            $key.SetValue('Path', $joined, 'ExpandString')
            # Setting any variable tells running programs that PATH changed.
            [Environment]::SetEnvironmentVariable('COLDCASE_REFRESH', '1', 'User')
            [Environment]::SetEnvironmentVariable('COLDCASE_REFRESH', $null, 'User')
            Write-Host 'Added it to your PATH.'
        }
    } finally {
        $key.Close()
    }
    if (($env:Path -split ';') -notcontains $bin) { $env:Path = "$env:Path;$bin" }
    Write-Host 'Try it inside a Python project: coldcase scan'
}

Install-Coldcase
