ZIP PATCH WATCHER
=================

INSTALLATION
------------
Extract the ZipPatchWatcher folder directly into the project root, for example:
   D:\Dev\Poem_Library_Manager\ZipPatchWatcher\

Keep these files together:
   Start-Zip-Patch-Watcher.bat
   Watch-ZipPatches.ps1
   README.txt

The project root is detected automatically as the parent folder of ZipPatchWatcher.
The watcher creates this patch folder when it starts:
   D:\Dev\Poem_Library_Manager\_patches\

START
-----
Double-click:
   ZipPatchWatcher\Start-Zip-Patch-Watcher.bat

USAGE
-----
Save ZIP patches directly into the _patches folder.
The watcher will:
- wait until the ZIP has finished being written;
- extract its contents into the project root, replacing existing files;
- preserve the folder structure stored in the ZIP;
- delete the ZIP only after successful extraction.

ZIP files in the project root or in any other folder are ignored.
Only ZIP files directly inside _patches are processed.

LOG AND ERRORS
--------------
The log is:
   _patches\watcher.log

The BAT launcher creates the log before PowerShell starts. PowerShell writes normal
watcher messages directly to this file. Launcher/parser errors are captured in a
separate temporary file and merged into watcher.log only after PowerShell exits.
This avoids locking watcher.log while the watcher is trying to write to it.
The console remains open after an error and displays the log.

If an archive is invalid or extraction fails, the ZIP is kept in _patches.
The same unchanged failed archive is not retried every second. Change the ZIP or
restart the watcher to retry it.

NOTES
-----
- Keep the watcher console open while using automatic patch installation.
- Press Ctrl+C in the watcher console to stop it.
- Close Poem_Library_Manager before applying patches that replace files currently
  used by the application.
- The watcher uses built-in Windows PowerShell. Python and extra packages are not
  required.
- Run only one watcher instance at a time.
