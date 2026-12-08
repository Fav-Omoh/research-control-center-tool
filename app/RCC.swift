// Research Command Center: a native Mac window around the office (ui/office.html).
// On launch it reuses a hub server already listening on the port, or starts hub/server.py
// through a login shell and stops it again on quit. Build with app/build.sh.

import Cocoa
import WebKit

// MARK: - Settings (Info.plist)

struct Settings {
    let projectDir: String
    let port: Int
    let serverCommand: String
    let serverLog: String

    var base: String { "http://127.0.0.1:\(port)" }
    var officeURL: URL { URL(string: base + "/ui/office.html")! }
    var notebookURL: URL { URL(string: base + "/notebooks/html/lab-notebook.html")! }
    var sessionURL: URL { URL(string: base + "/api/session")! }

    static func load() -> Settings {
        let info = Bundle.main.infoDictionary ?? [:]
        let dir = info["RCCProjectDir"] as? String ?? NSHomeDirectory() + "/Research control center"
        let port = info["RCCPort"] as? Int ?? Int(info["RCCPort"] as? String ?? "") ?? 8765
        let cmd = info["RCCServerCommand"] as? String ?? "exec python3 hub/server.py"
        var log = info["RCCServerLog"] as? String ?? "hub/lab/server.log"
        if !log.hasPrefix("/") { log = dir + "/" + log }
        return Settings(projectDir: dir, port: port, serverCommand: cmd, serverLog: log)
    }
}

func shellQuote(_ s: String) -> String { "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
func htmlEscape(_ s: String) -> String {
    s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
     .replacingOccurrences(of: ">", with: "&gt;")
}

// MARK: - Log (~/Library/Logs/ResearchCommandCenter.log)

enum Log {
    static let path = NSHomeDirectory() + "/Library/Logs/ResearchCommandCenter.log"
    private static let stamp: DateFormatter = {
        let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"; return f
    }()

    static func now() -> String { stamp.string(from: Date()) }

    static func rotate() {
        let fm = FileManager.default
        if let size = (try? fm.attributesOfItem(atPath: path))?[.size] as? Int, size > 1_000_000 {
            try? fm.removeItem(atPath: path + ".1")
            try? fm.moveItem(atPath: path, toPath: path + ".1")
        }
    }

    static func write(_ message: String) {
        let line = "\(stamp.string(from: Date())) [\(ProcessInfo.processInfo.processIdentifier)] \(message)\n"
        let fm = FileManager.default
        if !fm.fileExists(atPath: path) {
            try? fm.createDirectory(atPath: (path as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
            fm.createFile(atPath: path, contents: nil)
        }
        guard let h = FileHandle(forWritingAtPath: path) else { return }
        h.seekToEndOfFile()
        h.write(line.data(using: .utf8)!)
        h.closeFile()
    }
}

// MARK: - Hub server

final class Hub {
    let settings: Settings
    private(set) var process: Process?
    private(set) var startedOne = false
    private var stopping = false
    var onUnexpectedExit: ((Int32) -> Void)?

    private let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: c)
    }()

    init(_ settings: Settings) { self.settings = settings }

    var ownsServer: Bool { process?.isRunning == true }

    /// True when our hub (not just anything) answers /api/session with a token.
    func probe(timeout: TimeInterval = 2, _ done: @escaping (Bool) -> Void) {
        var request = URLRequest(url: settings.sessionURL)
        request.timeoutInterval = timeout
        session.dataTask(with: request) { data, response, _ in
            let json = (try? JSONSerialization.jsonObject(with: data ?? Data())) as? [String: Any]
            let ok = (response as? HTTPURLResponse)?.statusCode == 200 && json?["token"] != nil
            DispatchQueue.main.async { done(ok) }
        }.resume()
    }

    func start() throws {
        let fm = FileManager.default
        try? fm.createDirectory(atPath: (settings.serverLog as NSString).deletingLastPathComponent,
                                withIntermediateDirectories: true)
        if !fm.fileExists(atPath: settings.serverLog) { fm.createFile(atPath: settings.serverLog, contents: nil) }
        let out = try FileHandle(forWritingTo: URL(fileURLWithPath: settings.serverLog))
        out.seekToEndOfFile()
        out.write("\n--- started by Research Command Center at \(Log.now()) ---\n".data(using: .utf8)!)

        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/zsh")
        // Login shell, so PATH has python3, ssh, rsync, claude and jupyter as in Terminal.
        p.arguments = ["-lc", "cd \(shellQuote(settings.projectDir)) && \(settings.serverCommand)"]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = out
        p.standardError = out
        p.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async {
                guard let self = self else { return }
                Log.write("hub server exited (status \(proc.terminationStatus))")
                self.process = nil
                if !self.stopping { self.onUnexpectedExit?(proc.terminationStatus) }
            }
        }
        try p.run()
        process = p
        startedOne = true
        stopping = false
        Log.write("started the hub server: pid \(p.processIdentifier), log \(settings.serverLog)")
    }

    /// Stops only a server this app started. SIGINT lets server.py shut down cleanly.
    func stop() {
        guard let p = process, p.isRunning else { return }
        stopping = true
        Log.write("stopping the hub server this app started (pid \(p.processIdentifier))")
        p.interrupt()
        let deadline = Date().addingTimeInterval(4)
        while p.isRunning && Date() < deadline { usleep(50_000) }
        if p.isRunning { p.terminate(); Log.write("hub server ignored SIGINT; sent SIGTERM") }
    }

    func logTail(lines: Int = 20) -> String {
        guard let text = try? String(contentsOfFile: settings.serverLog, encoding: .utf8) else { return "" }
        return text.split(separator: "\n", omittingEmptySubsequences: false).suffix(lines).joined(separator: "\n")
    }
}

// MARK: - Pages shown while the hub is starting or down

func statusPage(title: String, detail: String, spinner: Bool, log: String = "", actions: String = "") -> String {
    """
    <!doctype html><html><head><meta charset="utf-8"><style>
    html,body{height:100%;margin:0}
    body{font:14px/1.5 -apple-system,system-ui,sans-serif;color:#1f2530;display:flex;align-items:center;
         justify-content:center;background:linear-gradient(180deg,#8ec5e8 0%,#c9e3f0 55%,#f3e6cf 100%)}
    .card{background:rgba(250,251,253,.95);border-radius:12px;padding:26px 30px;max-width:640px;
          box-shadow:0 10px 30px rgba(0,0,0,.12)}
    h1{font-size:18px;margin:0 0 6px} p{margin:0;color:#5b6475}
    .spin{width:22px;height:22px;border:3px solid #c9d6e6;border-top-color:#2563eb;border-radius:50%;
          animation:s 0.9s linear infinite;display:inline-block;vertical-align:-5px;margin-right:10px}
    @keyframes s{to{transform:rotate(360deg)}}
    pre{font:11px/1.4 ui-monospace,Menlo,monospace;background:#eef1f6;padding:10px;border-radius:6px;
        max-height:260px;overflow:auto;white-space:pre-wrap;margin:14px 0 0}
    a.btn{display:inline-block;margin:16px 8px 0 0;padding:6px 12px;border-radius:6px;background:#e8ecf2;
          color:#1f2530;text-decoration:none;font-weight:600} a.btn.primary{background:#2563eb;color:#fff}
    </style></head><body><div class="card">
    <h1>\(spinner ? "<span class=\"spin\"></span>" : "")\(title)</h1><p>\(detail)</p>
    \(log.isEmpty ? "" : "<pre>" + htmlEscape(log) + "</pre>")\(actions)
    </div></body></html>
    """
}

// MARK: - Web view plumbing

/// Forwards console errors from the page to the app log (weak, so the web view doesn't retain the app).
final class ConsoleBridge: NSObject, WKScriptMessageHandler {
    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        Log.write("page: \(String(describing: message.body).prefix(500))")
    }
}

let consoleScript = """
(function () {
  const post = (kind, parts) => { try { window.webkit.messageHandlers.rcclog.postMessage(kind + ": " +
    Array.from(parts).map(String).join(" ")); } catch (e) {} };
  const err = console.error;
  console.error = function () { post("console.error", arguments); err.apply(console, arguments); };
  window.addEventListener("error", (e) => post("error", [e.message + " @ " + e.filename + ":" + e.lineno]));
  window.addEventListener("unhandledrejection", (e) => post("unhandledrejection", [e.reason]));
})();
"""

func makeWebView(pool: WKProcessPool, console: ConsoleBridge?) -> WKWebView {
    let config = WKWebViewConfiguration()
    config.processPool = pool
    config.mediaTypesRequiringUserActionForPlayback = []          // music and sound effects may play
    config.preferences.javaScriptCanOpenWindowsAutomatically = true
    config.defaultWebpagePreferences.allowsContentJavaScript = true
    if let console = console {
        config.userContentController.add(console, name: "rcclog")
        config.userContentController.addUserScript(
            WKUserScript(source: consoleScript, injectionTime: .atDocumentStart, forMainFrameOnly: true))
    }
    let web = WKWebView(frame: .zero, configuration: config)
    web.appearance = NSAppearance(named: .aqua)                  // page content stays light
    web.allowsMagnification = true
    if #available(macOS 13.3, *) { web.isInspectable = true }   // Safari > Develop menu
    return web
}

// MARK: - App

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate {
    let settings = Settings.load()
    lazy var hub = Hub(settings)
    let pool = WKProcessPool()
    let console = ConsoleBridge()

    var window: NSWindow!
    var web: WKWebView!
    var notebookWindow: NSWindow?
    var notebookWeb: WKWebView?
    var titleWatch: NSKeyValueObservation?

    enum Phase { case starting, ready, down }
    var phase = Phase.starting
    var pollTimer: Timer?
    var healthTimer: Timer?
    var healthFailures = 0
    var startDeadline = Date()
    var quitting = false

    func applicationDidFinishLaunching(_ note: Notification) {
        Log.rotate()
        Log.write("launch \(Bundle.main.bundleIdentifier ?? "?") project=\(settings.projectDir) port=\(settings.port)")
        buildMenus()
        buildWindow()
        hub.onUnexpectedExit = { [weak self] status in
            guard let self = self, !self.quitting else { return }
            self.showDown(title: "The hub stopped",
                          detail: "hub/server.py exited (status \(status)). The end of its log is below.",
                          log: self.hub.logTail())
        }
        connect()
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !hasVisibleWindows { window.makeKeyAndOrderFront(nil) }
        return true
    }

    func applicationWillTerminate(_ note: Notification) {
        quitting = true
        pollTimer?.invalidate(); healthTimer?.invalidate()
        if hub.ownsServer { hub.stop() }
        else if hub.startedOne { Log.write("quit (the hub server this app started had already exited)") }
        else { Log.write("quit (left the hub server running: this app didn't start it)") }
    }

    // Closing the office window quits the app (and the hub, if this app started it).
    func windowWillClose(_ note: Notification) {
        if (note.object as? NSWindow) === window { NSApp.terminate(nil) }
    }

    // MARK: Window

    func buildWindow() {
        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let size = NSSize(width: min(1400, screen.width - 40), height: min(900, screen.height - 40))
        window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Research Command Center"
        window.appearance = NSAppearance(named: .darkAqua)          // dark title bar
        window.backgroundColor = NSColor(red: 0.557, green: 0.773, blue: 0.910, alpha: 1)
        window.minSize = NSSize(width: 900, height: 600)
        window.collectionBehavior = [.fullScreenPrimary]
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("RCCMainWindow")
        web = makeWebView(pool: pool, console: console)
        web.navigationDelegate = self
        web.uiDelegate = self
        followSystemAppearance()
        window.contentView = web
        window.makeKeyAndOrderFront(nil)
    }

    // Night and day (2026-12-04): the office page follows the Mac's Light or Dark setting, live (the page reads it
    // as prefers-color-scheme and draws night or day). The window itself stays dark for its title bar; notebooks stay light.
    var appearanceWatch: NSKeyValueObservation?
    func followSystemAppearance() {
        let apply = { [weak self] in
            guard let self = self, let web = self.web else { return }
            let dark = NSApp.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
            web.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
            self.window?.backgroundColor = dark ? NSColor(red: 0.04, green: 0.075, blue: 0.19, alpha: 1)
                                                : NSColor(red: 0.557, green: 0.773, blue: 0.910, alpha: 1)
        }
        apply()
        appearanceWatch = NSApp.observe(\.effectiveAppearance, options: [.new]) { _, _ in DispatchQueue.main.async { apply() } }
    }

    func showNotebook(_ url: URL) {
        if notebookWindow == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1000, height: 820),
                             styleMask: [.titled, .closable, .miniaturizable, .resizable],
                             backing: .buffered, defer: false)
            w.title = "Notebook"
            w.appearance = NSAppearance(named: .darkAqua)
            w.isReleasedWhenClosed = false
            w.collectionBehavior = [.fullScreenPrimary]
            w.center()
            w.setFrameAutosaveName("RCCNotebookWindow")
            let v = makeWebView(pool: pool, console: nil)
            v.navigationDelegate = self
            v.uiDelegate = self
            w.contentView = v
            titleWatch = v.observe(\.title, options: [.new]) { [weak w] view, _ in
                if let t = view.title, !t.isEmpty { w?.title = t }
            }
            notebookWindow = w
            notebookWeb = v
        }
        Log.write("notebook window: \(url.absoluteString)")
        notebookWeb?.load(URLRequest(url: url))
        notebookWindow?.makeKeyAndOrderFront(nil)
    }

    // MARK: Hub lifecycle

    func connect() {
        pollTimer?.invalidate(); healthTimer?.invalidate()
        phase = .starting
        web.loadHTMLString(statusPage(title: "Starting the hub…",
                                      detail: "Opening the lab office. Live cluster data follows once the hub has checked in.",
                                      spinner: true), baseURL: nil)
        hub.probe { [weak self] ok in
            guard let self = self else { return }
            if ok {
                Log.write("reusing the hub server already running on port \(self.settings.port)")
                self.loadOffice()
                return
            }
            if self.hub.process == nil {
                do { try self.hub.start() } catch {
                    Log.write("could not start the hub: \(error)")
                    self.showDown(title: "The hub didn't start", detail: htmlEscape("\(error)"), log: "")
                    return
                }
            }
            self.startDeadline = Date().addingTimeInterval(45)
            self.pollTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in self?.poll() }
        }
    }

    private var polling = false
    func poll() {
        guard phase == .starting, !polling else { return }
        polling = true
        hub.probe(timeout: 1) { [weak self] ok in
            guard let self = self else { return }
            self.polling = false
            guard self.phase == .starting else { return }
            if ok {
                self.pollTimer?.invalidate()
                Log.write("hub is up")
                self.loadOffice()
            } else if Date() > self.startDeadline {
                self.pollTimer?.invalidate()
                Log.write("hub did not answer within 45 s")
                self.showDown(title: "The hub didn't answer",
                              detail: "hub/server.py started but isn't answering on port \(self.settings.port) yet.",
                              log: self.hub.logTail())
            }
        }
    }

    func loadOffice() {
        phase = .ready
        healthFailures = 0
        web.load(URLRequest(url: settings.officeURL))
        healthTimer = Timer.scheduledTimer(withTimeInterval: 10, repeats: true) { [weak self] _ in self?.checkHealth() }
    }

    func checkHealth() {
        guard phase == .ready else { return }
        hub.probe(timeout: 4) { [weak self] ok in
            guard let self = self, self.phase == .ready else { return }
            self.healthFailures = ok ? 0 : self.healthFailures + 1
            if self.healthFailures >= 3 {
                Log.write("hub stopped answering")
                self.showDown(title: "The hub stopped answering",
                              detail: "The office needs hub/server.py for live data and the desk buttons.",
                              log: self.hub.ownsServer ? self.hub.logTail() : "")
            }
        }
    }

    func showDown(title: String, detail: String, log: String) {
        phase = .down
        pollTimer?.invalidate(); healthTimer?.invalidate()
        Log.write("showing: \(title)")
        let actions = "<a class=\"btn primary\" href=\"rcc-app://retry\">Start it again</a>" +
                      "<a class=\"btn\" href=\"rcc-app://log\">Open the server log</a>"
        web.loadHTMLString(statusPage(title: title, detail: detail, spinner: false, log: log, actions: actions),
                           baseURL: nil)
    }

    // MARK: Navigation

    let selfTest = ProcessInfo.processInfo.environment["RCC_SELFTEST"] == "1"

    func openOutside(_ url: URL) {
        Log.write("outside link -> default browser: \(url.absoluteString)\(selfTest ? " (self-test: not opened)" : "")")
        if !selfTest { NSWorkspace.shared.open(url) }
    }

    func isLocal(_ url: URL) -> Bool {
        ["127.0.0.1", "localhost"].contains(url.host ?? "") && url.port == settings.port
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { return decisionHandler(.allow) }
        switch url.scheme {
        case "rcc-app":
            if url.host == "retry" { connect() }
            if url.host == "log" { NSWorkspace.shared.open(URL(fileURLWithPath: settings.serverLog)) }
            return decisionHandler(.cancel)
        case "about", "data", "blob":
            return decisionHandler(.allow)
        default:
            if isLocal(url) { return decisionHandler(.allow) }
            // DOIs, arXiv and other outside links go to the default browser.
            if action.targetFrame?.isMainFrame ?? true {
                openOutside(url)
                return decisionHandler(.cancel)
            }
            return decisionHandler(.allow)
        }
    }

    // <input type=file>: a standard open panel, for the library's "Choose PDF…" and the 📎 Image button in messages.
    // WebKit doesn't pass the page's accept list on macOS, so it offers PDFs and the image types the hub takes.
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.allowedFileTypes = ["pdf", "png", "jpg", "jpeg", "gif", "webp"]
        panel.begin { result in completionHandler(result == .OK ? panel.urls : nil) }
    }

    // target=_blank: local pages (task notebooks) open in the notebook window, outside links in the browser.
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url {
            if isLocal(url) { showNotebook(url) } else { openOutside(url) }
        }
        return nil
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard let url = webView.url, url.scheme != "about" else { return }
        Log.write("loaded \(url.absoluteString)")
        guard webView === web, url == settings.officeURL else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [weak self] in
            let js = "JSON.stringify({title: document.title, canvas: !!document.querySelector('canvas'), " +
                     "panel: (document.querySelector('#panel .sub') || {}).textContent || null})"
            self?.web.evaluateJavaScript(js) { result, error in
                Log.write("page check: \(result as? String ?? error.map { "\($0)" } ?? "nil")")
                if self?.selfTest == true { self?.runSelfTest() }
            }
        }
    }

    /// RCC_SELFTEST=1 (open --env): click a notebook link and an outside link the way the user would.
    func runSelfTest() {
        let js = """
        (() => { const nb = document.querySelector('a[target=_blank][href*="/notebooks/"]');
          if (nb) nb.click();
          const out = document.createElement('a'); out.href = 'https://doi.org/10.1103/PhysRev.140.A1133';
          out.target = '_blank'; document.body.appendChild(out); out.click(); out.remove();
          return nb ? nb.getAttribute('href') : 'no notebook link'; })()
        """
        web.evaluateJavaScript(js) { result, error in
            Log.write("self-test clicked: \(result as? String ?? error.map { "\($0)" } ?? "nil")")
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        Log.write("load failed: \(webView.url?.absoluteString ?? "?"): \(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        Log.write("load failed: \(error.localizedDescription)")
        if webView === web, phase == .ready {
            showDown(title: "The office didn't load", detail: htmlEscape(error.localizedDescription),
                     log: hub.ownsServer ? hub.logTail() : "")
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        Log.write("web content process ended; reloading")
        webView.reload()
    }

    // MARK: Menus

    var keyWebView: WKWebView? {
        (NSApp.keyWindow === notebookWindow ? notebookWeb : nil) ?? web
    }

    @objc func reloadPage(_ sender: Any?) {
        if keyWebView === web, phase != .ready { connect() } else { keyWebView?.reload() }
    }
    @objc func zoomIn(_ sender: Any?) { if let v = keyWebView { v.pageZoom = min(3, v.pageZoom + 0.1) } }
    @objc func zoomOut(_ sender: Any?) { if let v = keyWebView { v.pageZoom = max(0.5, v.pageZoom - 0.1) } }
    @objc func actualSize(_ sender: Any?) { keyWebView?.pageZoom = 1 }
    @objc func goBack(_ sender: Any?) { keyWebView?.goBack() }
    @objc func goForward(_ sender: Any?) { keyWebView?.goForward() }
    @objc func openInBrowser(_ sender: Any?) {
        if let url = keyWebView?.url, url.scheme?.hasPrefix("http") == true { NSWorkspace.shared.open(url) }
    }
    @objc func showOffice(_ sender: Any?) { window.makeKeyAndOrderFront(nil) }
    @objc func showLabNotebook(_ sender: Any?) { showNotebook(settings.notebookURL) }
    @objc func showAbout(_ sender: Any?) {
        let credits = NSAttributedString(
            string: "A lab office: an Opus lab master and Sonnet researchers working on your HPC clusters.\n" +
                    "Office models and sounds: Kenney (CC0). Music: Musopen and HoliznaCC0 (CC0).",
            attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.labelColor])
        NSApp.orderFrontStandardAboutPanel(options: [.credits: credits])
        NSApp.activate(ignoringOtherApps: true)
    }

    func buildMenus() {
        let main = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) -> NSMenu {
            let m = NSMenu(title: title)
            items.forEach { m.addItem($0) }
            let holder = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            holder.submenu = m
            main.addItem(holder)
            return m
        }
        func item(_ title: String, _ action: Selector?, _ key: String = "",
                  _ mods: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            i.target = target
            return i
        }
        let name = "Research Command Center"
        _ = menu(name, [
            item("About \(name)", #selector(showAbout(_:)), target: self),
            .separator(),
            item("Hide \(name)", #selector(NSApplication.hide(_:)), "h"),
            item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
            item("Show All", #selector(NSApplication.unhideAllApplications(_:))),
            .separator(),
            item("Quit \(name)", #selector(NSApplication.terminate(_:)), "q"),
        ])
        _ = menu("File", [
            item("Open in Browser", #selector(openInBrowser(_:)), "o", [.command, .option], target: self),
            .separator(),
            item("Close Window", #selector(NSWindow.performClose(_:)), "w"),
        ])
        _ = menu("Edit", [
            item("Undo", Selector(("undo:")), "z"),
            item("Redo", Selector(("redo:")), "z", [.command, .shift]),
            .separator(),
            item("Cut", #selector(NSText.cut(_:)), "x"),
            item("Copy", #selector(NSText.copy(_:)), "c"),
            item("Paste", #selector(NSText.paste(_:)), "v"),
            item("Select All", #selector(NSText.selectAll(_:)), "a"),
        ])
        _ = menu("View", [
            item("Reload", #selector(reloadPage(_:)), "r", target: self),
            .separator(),
            item("Actual Size", #selector(actualSize(_:)), "0", target: self),
            item("Zoom In", #selector(zoomIn(_:)), "=", target: self),
            item("Zoom Out", #selector(zoomOut(_:)), "-", target: self),
            .separator(),
            item("Back", #selector(goBack(_:)), "[", target: self),
            item("Forward", #selector(goForward(_:)), "]", target: self),
            .separator(),
            item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]),
        ])
        let windows = menu("Window", [
            item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
            item("Zoom", #selector(NSWindow.performZoom(_:))),
            .separator(),
            item("Lab Office", #selector(showOffice(_:)), "1", target: self),
            item("Lab Notebook", #selector(showLabNotebook(_:)), "2", target: self),
            .separator(),
            item("Bring All to Front", #selector(NSApplication.arrangeInFront(_:))),
        ])
        NSApp.mainMenu = main
        NSApp.windowsMenu = windows
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
