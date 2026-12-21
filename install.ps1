# Installs the `coldcase` command on Windows, plus git and Python if they are
# missing. Run it again to update.
#
#   COLDCASE_BIN  folder to install into (default %LOCALAPPDATA%\Programs\coldcase)
#   COLDCASE_URL  where to download from (for testing)
#
# Never uses exit: under `irm | iex`, that would close the user's window.

function Write-Step($text) { Write-Host '> ' -ForegroundColor Cyan -NoNewline; Write-Host $text }
function Write-Done($text) { Write-Host '+ ' -ForegroundColor Green -NoNewline; Write-Host $text }

function Find-Python {
    # The Microsoft Store puts a fake python.exe on PATH, so run it to be sure.
    foreach ($try in 'py -3', 'python') {
        $exe, $rest = $try -split ' '
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $ok = & $exe @rest -c 'import sys; print(sys.version_info >= (3, 9))' 2>$null
            if ("$ok".Trim() -eq 'True') { return $try }
        } catch { }
    }
}

function Install-Missing($name, $id, $page) {
    # Where winget lives; some PCs don't have this folder on PATH.
    $env:Path = "$env:Path;$env:LOCALAPPDATA\Microsoft\WindowsApps"
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "$name is required. Install it from $page, open a new window, then try again."
    }
    Write-Step "$name is missing. Installing it with winget (Windows may ask for permission)..."
    winget install --exact --id $id --source winget --silent --accept-package-agreements --accept-source-agreements | Out-Host
    # This window still has the old PATH, so add what the install put there. It
    # goes first, or Windows' fake python.exe would hide the new one.
    $saved = foreach ($scope in 'Machine', 'User') { [Environment]::GetEnvironmentVariable('Path', $scope) }
    $env:Path = (@($saved) + $env:Path | Where-Object { $_ }) -join ';'
}

function Install-Coldcase {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $url = $env:COLDCASE_URL
    if (-not $url) { $url = 'https://github.com/BeatsByTrobi/coldcase/releases/latest/download' }
    $bin = $env:COLDCASE_BIN
    if (-not $bin) { $bin = Join-Path $env:LOCALAPPDATA 'Programs\coldcase' }

    Write-Host
    Write-Host 'COLDCASE' -ForegroundColor Cyan -NoNewline
    Write-Host "  Solve your codebase's old bugs"
    Write-Host
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Install-Missing 'git' 'Git.Git' 'https://git-scm.com/downloads/win'
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            throw 'git did not install. Install it from https://git-scm.com/downloads/win, open a new window, then try again.'
        }
    }
    $python = Find-Python
    if (-not $python) {
        Install-Missing 'Python' 'Python.Python.3.13' 'https://www.python.org/downloads/'
        $python = Find-Python
        if (-not $python) {
            throw 'Python did not install. Install it from https://www.python.org/downloads/, open a new window, then try again.'
        }
    }

    Write-Done 'git and Python are ready'
    Write-Step 'Downloading Coldcase...'

    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    $new = Join-Path $bin 'coldcase.new.pyz'
    try {
        Invoke-WebRequest -UseBasicParsing "$url/coldcase.pyz" -OutFile $new
        $exe, $rest = $python -split ' '
        $version = & $exe @rest $new --version
        if ($LASTEXITCODE -ne 0) { throw 'the download is damaged; nothing was installed.' }
        Move-Item -Force $new (Join-Path $bin 'coldcase.pyz')
    } finally {
        Remove-Item -Force -ErrorAction SilentlyContinue $new
    }
    Set-Content -Encoding ascii -Path (Join-Path $bin 'coldcase.cmd') -Value "@$python `"%~dp0coldcase.pyz`" %*"
    Write-Done "Installed $version to $bin"
    try {
        $exe, $rest = $python -split ' '
        & $exe @rest (Join-Path $bin 'coldcase.pyz') dashboard --restart-if-installed
    } catch { }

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
            Write-Done 'Added it to your PATH'
        }
    } finally {
        $key.Close()
    }
    if (($env:Path -split ';') -notcontains $bin) { $env:Path = "$env:Path;$bin" }
    Write-Host
    Write-Host 'Try it inside one of your projects: ' -NoNewline
    Write-Host 'coldcase scan' -ForegroundColor Cyan
    Write-Host
}

try {
    Install-Coldcase
} catch {
    Write-Host 'x coldcase: ' -ForegroundColor Red -NoNewline
    Write-Host $_.Exception.Message
    $global:LASTEXITCODE = 1
}
