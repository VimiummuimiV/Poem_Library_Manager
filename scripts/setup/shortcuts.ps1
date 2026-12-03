# Creates or removes the Poem Library shortcuts on the desktop and in the Start menu.
param(
    [Parameter(Mandatory)][string]$Root,
    [switch]$Remove
)

$name = 'Poem Library'
# the folders are asked from Windows, because OneDrive may have moved the desktop
$links = foreach ($folder in 'Desktop', 'Programs') {
    Join-Path ([Environment]::GetFolderPath($folder)) "$name.lnk"
}

if ($Remove) {
    $links | Where-Object { Test-Path $_ } | Remove-Item -Force
    exit 0
}

$shell = New-Object -ComObject WScript.Shell
foreach ($path in $links) {
    $link = $shell.CreateShortcut($path)
    # pythonw of the virtual environment runs the launcher without a console window
    $link.TargetPath = Join-Path $Root '.venv\Scripts\pythonw.exe'
    $link.Arguments = '"' + (Join-Path $Root 'scripts\launchers\launcher.pyw') + '"'
    $link.WorkingDirectory = $Root
    $link.IconLocation = Join-Path $Root 'src\icons\app\app.ico'
    $link.Description = $name
    $link.Save()
}
