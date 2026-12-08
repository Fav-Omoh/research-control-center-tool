# Research Command Center.app

A native Mac window around the office (`ui/office.html`). It lives at
`/Applications/Research Command Center.app` (the main Applications folder): open it from Finder, Spotlight, Launchpad or the Dock.

- **Hub server.** On launch the app reuses a hub already answering on `127.0.0.1:8765`. If none is
  running it starts `hub/server.py` through a login shell (so PATH has python3, ssh, rsync, claude,
  jupyter), logging to `hub/lab/server.log`. On quit it stops the server only if it started it.
- **Links.** Notebook links open in a second in-app window (Window › Lab Notebook, ⌘2). Outside links
  (DOIs, arXiv) open in your default browser. View › Reload is ⌘R; File › Open in Browser shows the
  current page in Safari.
- **Log.** `~/Library/Logs/ResearchCommandCenter.log`: launches, server start/stop, page loads, page errors.
- **Rebuild** after editing `RCC.swift`, `icon.swift` or `Info.plist`: `app/build.sh`. Quit the app first.
  It needs only the Command Line Tools.
- Changes to `ui/`, `hub/` and the notebooks need no rebuild; reload the window (⌘R).
- `ui/serve.sh` still works if you'd rather use a browser tab.

Optional `Info.plist` keys: `RCCProjectDir` (project folder), `RCCPort` (8765),
`RCCServerCommand` (`exec python3 hub/server.py`), `RCCServerLog` (`hub/lab/server.log`).
Launching with `open --env RCC_SELFTEST=1 …` clicks a notebook link and a DOI link once, for testing,
and logs the result without opening the browser.
