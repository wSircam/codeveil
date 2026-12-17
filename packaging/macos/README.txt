codeveil for macOS
==================

1. Drag "codeveil.app" to your Applications folder (or anywhere you like).
2. Open it. The codeveil window appears.

First run (Gatekeeper)
----------------------
This build is not signed or notarized, so macOS blocks it the first time:

  - Right-click "codeveil.app" and choose Open, then confirm Open; or
  - if there is no Open button (newer macOS), try to open it once, then go to
    System Settings > Privacy & Security and choose "Open Anyway"; or
  - run this once in Terminal, adjusting the path if you put the app elsewhere:

      xattr -dr com.apple.quarantine /Applications/codeveil.app

Your data is stored in ~/.codeveil (override with the CODEVEIL_HOME environment variable).
