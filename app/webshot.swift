// webshot: screenshots of a web page with WebKit (no browser, no screen-recording permission), for the guide.
//   webshot <url> <plan.json> [width height] [prelude.js]
// plan.json: [{"js": "...", "wait": 2.5, "out": "shots/a.png", "clip": [x, y, w, h]}, ...]
// Each step runs its JavaScript (optional), waits, then saves the view (or the clip, in CSS pixels) as a PNG.
// The page's storage is private to this run, so nothing the app remembers (open sections, seen decks) changes.
// prelude.js runs before the page's own scripts (e.g. to stage example data for a screenshot).
import AppKit
import WebKit

let args = CommandLine.arguments
guard args.count >= 3, let url = URL(string: args[1]),
      let data = FileManager.default.contents(atPath: args[2]),
      let plan = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] else {
    FileHandle.standardError.write("usage: webshot <url> <plan.json> [width height]\n".data(using: .utf8)!)
    exit(2)
}
let width = CGFloat(Double(args.count > 3 ? args[3] : "1440") ?? 1440), height = CGFloat(Double(args.count > 4 ? args[4] : "900") ?? 900)

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let window = NSWindow(contentRect: NSRect(x: -20000, y: -20000, width: width, height: height),
                      styleMask: [.borderless], backing: .buffered, defer: false)
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
if #available(macOS 14.0, *) { config.preferences.inactiveSchedulingPolicy = .none }   // keep animating (the 3D office) off screen
// Read-only: the page can't post anything (no approvals, no "seen" marks, no uploads) while it's photographed.
let readOnly = """
(() => { const f = window.fetch.bind(window);
  window.fetch = (u, o) => (o && (o.method || "GET").toUpperCase() !== "GET")
    ? Promise.resolve(new Response(JSON.stringify({ ok: false, message: "read-only screenshot" }), { status: 200, headers: { "Content-Type": "application/json" } }))
    : f(u, o); })();
"""
config.userContentController.addUserScript(WKUserScript(source: readOnly, injectionTime: .atDocumentStart, forMainFrameOnly: false))
if args.count > 5, let prelude = try? String(contentsOfFile: args[5], encoding: .utf8) {
    config.userContentController.addUserScript(WKUserScript(source: prelude, injectionTime: .atDocumentStart, forMainFrameOnly: true))
}
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: width, height: height), configuration: config)
window.contentView = web
window.orderBack(nil)
// An off-screen window counts as hidden, so WebKit would stop animation frames and the 3D office never draws.
let occlusion = NSSelectorFromString("_setWindowOcclusionDetectionEnabled:")
if web.responds(to: occlusion) {
    typealias Setter = @convention(c) (AnyObject, Selector, Bool) -> Void
    unsafeBitCast(web.method(for: occlusion), to: Setter.self)(web, occlusion, false)
}
web.load(URLRequest(url: url))

func say(_ s: String) { FileHandle.standardError.write((s + "\n").data(using: .utf8)!) }

func save(_ step: [String: Any], then next: @escaping () -> Void) {
    let snap = WKSnapshotConfiguration()
    if let c = step["clip"] as? [Double], c.count == 4 { snap.rect = CGRect(x: c[0], y: c[1], width: c[2], height: c[3]) }
    web.takeSnapshot(with: snap) { image, error in
        guard let image = image, let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
              let png = rep.representation(using: .png, properties: [:]), let out = step["out"] as? String else {
            say("webshot: snapshot failed: \(error?.localizedDescription ?? "?")"); exit(1)
        }
        try? FileManager.default.createDirectory(at: URL(fileURLWithPath: out).deletingLastPathComponent(), withIntermediateDirectories: true)
        do { try png.write(to: URL(fileURLWithPath: out)) } catch { say("webshot: \(error)"); exit(1) }
        say("saved \(out)")
        next()
    }
}

func run(_ i: Int) {
    if i >= plan.count { exit(0) }
    let step = plan[i]
    let go = {
        let wait = step["wait"] as? Double ?? 1.0
        DispatchQueue.main.asyncAfter(deadline: .now() + wait) {
            if step["out"] != nil { save(step) { run(i + 1) } } else { run(i + 1) }
        }
    }
    if let js = step["js"] as? String {
        web.evaluateJavaScript(js) { result, error in
            if let error = error { say("webshot: step \(i + 1) script: \(error.localizedDescription)") }
            if let text = result as? String, step["log"] as? Bool == true { say("step \(i + 1): \(text)") }
            go()
        }
    } else { go() }
}

let started = Date()
func waitForLoad() {
    web.evaluateJavaScript("document.readyState") { result, _ in
        if (result as? String) == "complete" { run(0) }
        else if Date().timeIntervalSince(started) > 60 { say("webshot: the page never loaded"); exit(1) }
        else { DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { waitForLoad() } }
    }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { waitForLoad() }
app.run()
