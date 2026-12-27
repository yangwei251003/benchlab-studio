$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$desktop = [Environment]::GetFolderPath("Desktop")
$target = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path -LiteralPath $target)) { throw "Missing Python environment" }
$filename = Join-Path $desktop "BenchLab Studio.lnk"
$ws = New-Object -ComObject WScript.Shell
$shortcut = $ws.CreateShortcut($filename)
if ((Test-Path -LiteralPath $filename) -and ($shortcut.WorkingDirectory -ne $root)) { throw "Another shortcut exists" }
$shortcut.TargetPath = $target
$shortcut.Arguments = '-X utf8 "' + (Join-Path $root "main.py") + '"'
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = (Join-Path $root "assets\bench.ico") + ",0"
$shortcut.Description = "BenchLab Studio - Electronics Workbench"
$shortcut.Save()
$ws.CreateShortcut($filename) | Select-Object TargetPath,Arguments,WorkingDirectory
