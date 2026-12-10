$ErrorActionPreference = 'Stop'

$projectFolder = Split-Path -Parent $PSScriptRoot
$watchFolder = Join-Path $projectFolder '_patches'
$logPath = Join-Path $watchFolder 'watcher.log'
$pollIntervalMs = 1000
$stableIntervalMs = 500
$stableChecksRequired = 4
$removeArchiveAfterSuccess = $true

New-Item -ItemType Directory -Path $watchFolder -Force | Out-Null

function Write-Log {
    param(
        [Parameter(Mandatory = $true)][string]$Message,
        [ConsoleColor]$Color = [ConsoleColor]::Gray
    )

    $line = '[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Write-Host $line -ForegroundColor $Color

    try {
        Add-Content -LiteralPath $script:logPath -Value $line -Encoding UTF8 -ErrorAction Stop
    }
    catch {
        Write-Host ('Log write failed: {0}' -f $_.Exception.Message) -ForegroundColor Red
    }
}

function Test-ZipReady {
    param([Parameter(Mandatory = $true)][string]$Path)

    $previousSignature = $null
    $stableChecks = 0

    for ($attempt = 0; $attempt -lt 240; $attempt++) {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
            return $false
        }

        try {
            $file = Get-Item -LiteralPath $Path -ErrorAction Stop
            $signature = '{0}:{1}' -f $file.Length, $file.LastWriteTimeUtc.Ticks
            $stream = [System.IO.File]::Open(
                $Path,
                [System.IO.FileMode]::Open,
                [System.IO.FileAccess]::Read,
                [System.IO.FileShare]::None
            )
            $stream.Dispose()

            if ($signature -eq $previousSignature) {
                $stableChecks++
            }
            else {
                $previousSignature = $signature
                $stableChecks = 0
            }

            if ($stableChecks -ge $stableChecksRequired) {
                return $true
            }
        }
        catch [System.IO.IOException] {
            $stableChecks = 0
            $previousSignature = $null
        }
        catch [System.UnauthorizedAccessException] {
            $stableChecks = 0
            $previousSignature = $null
        }

        Start-Sleep -Milliseconds $stableIntervalMs
    }

    return $false
}

function Expand-ZipSafely {
    param(
        [Parameter(Mandatory = $true)][string]$ZipPath,
        [Parameter(Mandatory = $true)][string]$Destination
    )

    $root = [System.IO.Path]::GetFullPath($Destination).TrimEnd([char[]](92, 47))
    $rootPrefix = $root + [System.IO.Path]::DirectorySeparatorChar
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)

    try {
        foreach ($entry in $archive.Entries) {
            if ([string]::IsNullOrWhiteSpace($entry.FullName)) {
                continue
            }

            $relativePath = $entry.FullName.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
            $targetPath = [System.IO.Path]::GetFullPath(
                [System.IO.Path]::Combine($root, $relativePath)
            )
            $isRoot = [string]::Equals(
                $targetPath,
                $root,
                [System.StringComparison]::OrdinalIgnoreCase
            )
            $isInsideRoot = $targetPath.StartsWith(
                $rootPrefix,
                [System.StringComparison]::OrdinalIgnoreCase
            )

            if (-not $isRoot -and -not $isInsideRoot) {
                throw ('Unsafe path in archive: {0}' -f $entry.FullName)
            }

            $isDirectory = $entry.FullName.EndsWith('/') -or $entry.FullName.EndsWith('\')
            if ($isDirectory -or $isRoot) {
                New-Item -ItemType Directory -Path $targetPath -Force | Out-Null
                continue
            }

            $parent = [System.IO.Path]::GetDirectoryName($targetPath)
            if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
                New-Item -ItemType Directory -Path $parent -Force | Out-Null
            }

            [System.IO.Compression.ZipFileExtensions]::ExtractToFile(
                $entry,
                $targetPath,
                $true
            )
        }
    }
    finally {
        $archive.Dispose()
    }
}

try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    Write-Log 'ZIP patch watcher started.' Cyan
    Write-Log ('Project: {0}' -f $projectFolder)
    Write-Log ('Patch folder: {0}' -f $watchFolder)
    Write-Log 'Place ZIP patches directly in the _patches folder.'
    Write-Log 'ZIP files in the project root and other folders are ignored.'
    Write-Log 'A patch ZIP is deleted only after successful extraction.'
    Write-Log 'Press Ctrl+C to stop the watcher.'
    Write-Log ('Log file: {0}' -f $logPath)

    $failedArchives = @{}

    while ($true) {
        $archives = Get-ChildItem -LiteralPath $watchFolder -Filter '*.zip' -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTimeUtc

        foreach ($archiveFile in $archives) {
            $zipPath = $archiveFile.FullName
            $signature = '{0}:{1}' -f $archiveFile.Length, $archiveFile.LastWriteTimeUtc.Ticks

            if ($failedArchives.ContainsKey($zipPath) -and $failedArchives[$zipPath] -eq $signature) {
                continue
            }

            Write-Log ('Archive detected: {0}' -f $archiveFile.Name) Yellow

            if (-not (Test-ZipReady -Path $zipPath)) {
                Write-Log ('Archive is still being written or is unavailable: {0}' -f $archiveFile.Name) DarkYellow
                continue
            }

            try {
                Expand-ZipSafely -ZipPath $zipPath -Destination $projectFolder
                Write-Log ('Successfully extracted: {0}' -f $archiveFile.Name) Green
                $failedArchives.Remove($zipPath)

                if ($removeArchiveAfterSuccess -and (Test-Path -LiteralPath $zipPath -PathType Leaf)) {
                    try {
                        Remove-Item -LiteralPath $zipPath -Force -ErrorAction Stop
                        Write-Log ('Source ZIP deleted: {0}' -f $archiveFile.Name) DarkGray
                    }
                    catch {
                        Write-Log ('Could not delete ZIP after extraction: {0}' -f $_.Exception.Message) Red
                    }
                }
            }
            catch {
                $errorRecord = $_
                $failedArchives[$zipPath] = $signature
                Write-Log ('ERROR processing {0}: {1}' -f $archiveFile.Name, $errorRecord.Exception.Message) Red
                if ($errorRecord.ScriptStackTrace) {
                    Write-Log ('Stack: {0}' -f $errorRecord.ScriptStackTrace) DarkRed
                }
                Write-Log 'The archive was kept. It will be retried after the file changes or the watcher restarts.' DarkYellow
            }

            Write-Host ''
        }

        Start-Sleep -Milliseconds $pollIntervalMs
    }
}
catch {
    $errorRecord = $_
    Write-Log ('FATAL ERROR: {0}' -f $errorRecord.Exception.Message) Red
    if ($errorRecord.InvocationInfo.PositionMessage) {
        Write-Log $errorRecord.InvocationInfo.PositionMessage Red
    }
    if ($errorRecord.ScriptStackTrace) {
        Write-Log ('Stack: {0}' -f $errorRecord.ScriptStackTrace) Red
    }
    exit 1
}
