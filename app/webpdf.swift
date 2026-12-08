// webpdf: print a web page to a PDF with WebKit (no browser, no dialogs). The hub's PDF export uses it,
// so nothing launches Chrome (whose updater macOS blocks when the app starts it).
//   webpdf <url> <out.pdf> [width-pt height-pt]      waits for document.title == "ready", then prints
import AppKit
import WebKit

let args = CommandLine.arguments
guard args.count >= 3, let url = URL(string: args[1]) else {
    FileHandle.standardError.write("usage: webpdf <url> <out.pdf> [width-pt height-pt]\n".data(using: .utf8)!)
    exit(2)
}
let out = URL(fileURLWithPath: args[2])
let pageW = CGFloat(Double(args.count > 3 ? args[3] : "960") ?? 960), pageH = CGFloat(Double(args.count > 4 ? args[4] : "540") ?? 540)

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)                  // no Dock icon, no menu bar
let window = NSWindow(contentRect: NSRect(x: -20000, y: -20000, width: pageW * 4 / 3, height: pageH * 4 / 3),
                      styleMask: [.borderless], backing: .buffered, defer: false)
let config = WKWebViewConfiguration()
if #available(macOS 13.3, *) { config.preferences.shouldPrintBackgrounds = true }   // the slides' paper and colors
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: pageW * 4 / 3, height: pageH * 4 / 3), configuration: config)
window.contentView = web
window.orderBack(nil)
web.load(URLRequest(url: url))

final class Done: NSObject {
    @objc func printed(_ op: NSPrintOperation, success: Bool, contextInfo: UnsafeMutableRawPointer?) { exit(success ? 0 : 1) }
}
let done = Done()
let started = Date()

func printPage() {
    let info = NSPrintInfo()
    info.paperSize = NSSize(width: pageW, height: pageH)
    info.topMargin = 0; info.bottomMargin = 0; info.leftMargin = 0; info.rightMargin = 0
    info.horizontalPagination = .fit
    info.verticalPagination = .automatic
    info.isHorizontallyCentered = false
    info.isVerticallyCentered = false
    info.jobDisposition = .save
    info.dictionary()[NSPrintInfo.AttributeKey.jobSavingURL] = out
    let op = web.printOperation(with: info)
    op.showsPrintPanel = false
    op.showsProgressPanel = false
    op.view?.frame = web.bounds
    op.runModal(for: window, delegate: done, didRun: #selector(Done.printed(_:success:contextInfo:)), contextInfo: nil)
}

func waitForReady() {
    web.evaluateJavaScript("document.title") { result, _ in
        if (result as? String) == "ready" {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { printPage() }
        } else if Date().timeIntervalSince(started) > 120 {
            FileHandle.standardError.write("webpdf: the page never said it was ready\n".data(using: .utf8)!)
            exit(1)
        } else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { waitForReady() }
        }
    }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { waitForReady() }
app.run()
