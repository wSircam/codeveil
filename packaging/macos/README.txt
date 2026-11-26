codeveil for macOS
==================

1. Copy this folder's contents somewhere you like (for example your home folder).
2. Double-click "Start codeveil.command". Terminal opens, codeveil starts and
   your browser opens the page. Close the Terminal window (or press Ctrl+C) to stop it.

First run (Gatekeeper)
----------------------
This build is not signed or notarized, so macOS blocks it the first time:

  - Right-click "Start codeveil.command" and choose Open, then confirm Open; or
  - run this once in Terminal, pointing at the folder you copied the files to:

      xattr -dr com.apple.quarantine /path/to/folder

The same applies to the "codeveil" binary if macOS complains about it.

Your data is stored in ~/.codeveil (override with the CODEVEIL_HOME environment variable).
