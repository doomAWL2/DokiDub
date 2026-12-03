# Asks to install Python. Uses winget first, then the python.org installer as a fallback.
Add-Type -AssemblyName System.Windows.Forms
$answer = [System.Windows.Forms.MessageBox]::Show(
    "DokiDub needs Python to build itself, and Python doesn't seem to be installed on this PC.`n`nDownload and install Python 3.13 now?",
    "DokiDub - Python needed", "YesNo", "Question")
if ($answer -ne "Yes") { exit 1 }

$ok = $false
try {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.13 --scope user --silent --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -eq 0) { $ok = $true }
    }
} catch { }

if (-not $ok) {
    try {
        $url = "https://www.python.org/ftp/python/3.13.3/python-3.13.3-amd64.exe"
        $tmp = Join-Path $env:TEMP "dokidub-python-setup.exe"
        Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
        $p = Start-Process -FilePath $tmp -ArgumentList "/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_launcher=1" -Wait -PassThru
        if ($p.ExitCode -eq 0) { $ok = $true }
    } catch { }
}

if ($ok) {
    [System.Windows.Forms.MessageBox]::Show("Python is installed. DokiDub setup will continue.", "DokiDub", "OK", "Information") | Out-Null
    exit 0
}
[System.Windows.Forms.MessageBox]::Show("Python couldn't be installed automatically. The Python download page will open so you can install it by hand.", "DokiDub", "OK", "Warning") | Out-Null
Start-Process "https://www.python.org/downloads/"
exit 1
