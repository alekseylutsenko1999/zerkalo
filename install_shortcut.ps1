$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktop = [Environment]::GetFolderPath('Desktop')
$ws = New-Object -ComObject WScript.Shell
$name = 'ZERKALO.lnk'
function Make-Lnk($dir) {
    $path = Join-Path $dir $name
    $lnk = $ws.CreateShortcut($path)
    $lnk.TargetPath = Join-Path $project '.venv\Scripts\pythonw.exe'
    $lnk.Arguments = '"' + (Join-Path $project 'main.py') + '"'
    $lnk.WorkingDirectory = $project
    $lnk.IconLocation = (Join-Path $project 'assets\zerkalo.ico') + ',0'
    $lnk.Description = 'ZERKALO - AI translator for screen and calls'
    $lnk.WindowStyle = 1
    $lnk.Save()
    Write-Output $path
}
Make-Lnk $desktop
Make-Lnk $project