# Tạo icon "Backlink Manager" trên Desktop (chạy lại trên mỗi máy mới).
$root = Split-Path -Parent $PSScriptRoot
$pyw = Join-Path $root ".venv\Scripts\pythonw.exe"
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Backlink Manager.lnk"
$sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sh.TargetPath = $pyw
$sh.Arguments = "`"$(Join-Path $root 'launcher.pyw')`""
$sh.WorkingDirectory = $root
$sh.IconLocation = (Join-Path $root "app\icon.ico") + ",0"
$sh.Description = "Entity & Backlink Manager"
$sh.Save()
Write-Output "Da tao: $lnk"
