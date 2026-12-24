// The Mac window around the reader. Starts the bundled server, shows it, and stops it on quit.
import Cocoa
import UniformTypeIdentifiers
import WebKit

let appName = "BOS Reader"
let support = ProcessInfo.processInfo.environment["READER_DATA"].map { URL(fileURLWithPath: $0) }
    ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent(appName)

final class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    var window: NSWindow!
    var web: WKWebView!
    let status = NSTextField(wrappingLabelWithString: "Starting \(appName)…")
    let server = Process()
    let lifeline = Pipe()
    var origin: URL?
    var quitting = false
    var titleWatch: NSKeyValueObservation?
    var colorWatch: NSKeyValueObservation?
    var activity: NSObjectProtocol?

    func applicationDidFinishLaunching(_ note: Notification) {
        buildMenu()
        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isHidden = true
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 960, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = appName
        // The page's color runs up under the title bar. It starts as it was last time, so light mode doesn't open dark.
        window.titlebarAppearsTransparent = true
        let last = UserDefaults.standard.array(forKey: "pageColor") as? [Double] ?? []
        paint(last.count == 3 ? last : [0x18 / 255, 0x5C / 255, 0x4C / 255])
        window.minSize = NSSize(width: 420, height: 480)
        window.isReleasedWhenClosed = false
        let content = window.contentView!
        web.frame = content.bounds
        web.autoresizingMask = [.width, .height]
        content.addSubview(web)
        status.alignment = .center
        status.isSelectable = true
        status.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(status)
        NSLayoutConstraint.activate([
            status.centerXAnchor.constraint(equalTo: content.centerXAnchor),
            status.centerYAnchor.constraint(equalTo: content.centerYAnchor),
            status.widthAnchor.constraint(lessThanOrEqualToConstant: 440)])
        window.center()
        window.setFrameAutosaveName("Main")
        window.makeKeyAndOrderFront(nil)
        titleWatch = web.observe(\.title) { [weak self] web, _ in
            self?.window.title = web.title?.isEmpty == false ? web.title! : appName
        }
        colorWatch = web.observe(\.themeColor) { [weak self] web, _ in
            guard let color = web.themeColor?.usingColorSpace(.sRGB) else { return }
            let rgb = [color.redComponent, color.greenComponent, color.blueComponent].map(Double.init)
            self?.paint(rgb)
            UserDefaults.standard.set(rgb, forKey: "pageColor")
        }
        // Keep reading and preparing chapters at full speed while other windows are in front.
        activity = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep, reason: "Reading aloud")
        start()
    }

    func paint(_ rgb: [Double]) {
        window.backgroundColor = NSColor(srgbRed: rgb[0], green: rgb[1], blue: rgb[2], alpha: 1)
        window.appearance = NSAppearance(named: 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2] > 0.55 ? .aqua : .darkAqua)
    }

    func start() {
        let inside = Bundle.main.resourceURL!
        let python = inside.appendingPathComponent("python/bin/python3.12")
        // The voice model is inside the app only in full builds. Otherwise it's downloaded next to the library.
        let bundled = inside.appendingPathComponent("reader/models/qwen")
        let model = FileManager.default.fileExists(atPath: bundled.path) ? bundled : support.appendingPathComponent("models/qwen")
        let log = support.appendingPathComponent("reader.log")
        do {
            try FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
            FileManager.default.createFile(atPath: log.path, contents: nil)
            server.executableURL = python
            server.arguments = ["-m", "app.main"]
            server.currentDirectoryURL = inside.appendingPathComponent("reader")
            server.environment = [
                "PATH": "/usr/bin:/bin", "HOME": NSHomeDirectory(), "TMPDIR": NSTemporaryDirectory(), "LANG": "en_US.UTF-8",
                "READER_IN_APP": "1", "PORT": "8771", "READER_DATA": support.path,
                "PYTHONPATH": inside.appendingPathComponent("packages").path,
                "READER_QWEN_PACKAGES": inside.appendingPathComponent("qwen-packages").path,
                "READER_QWEN_PYTHON": python.path,
                "READER_QWEN_MODEL": model.path,
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1"]  // the app's own files must not change
            server.standardInput = lifeline
            server.standardError = try FileHandle(forWritingTo: log)
            let output = Pipe()
            server.standardOutput = output
            var said = ""
            output.fileHandleForReading.readabilityHandler = { handle in
                let data = handle.availableData
                if data.isEmpty { handle.readabilityHandler = nil; return }
                DispatchQueue.main.async {
                    said += String(decoding: data, as: UTF8.self)
                    guard self.origin == nil, said.contains("\n"),
                          let found = said.range(of: #"http://localhost:\d+"#, options: .regularExpression) else { return }
                    self.origin = URL(string: String(said[found]))
                    self.load()
                }
            }
            server.terminationHandler = { _ in
                DispatchQueue.main.async {
                    if !self.quitting { self.fail("\(appName) stopped unexpectedly. Quit and open it again.\n\nDetails are in \(log.path)") }
                }
            }
            try server.run()
        } catch {
            fail("\(appName) couldn't start: \(error.localizedDescription)")
        }
    }

    func load() { if let origin { web.load(URLRequest(url: origin)) } }

    func fail(_ text: String) {
        web.isHidden = true
        status.stringValue = text
        status.isHidden = false
    }

    // The server announces itself a moment before it answers, so try again until it does.
    var tries = 0
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        tries += 1
        if tries > 100 { return fail("\(appName) couldn't start. Quit and open it again.") }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { if self.server.isRunning { self.load() } }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        status.isHidden = true
        web.isHidden = false
        window.makeFirstResponder(web)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { load() }

    // Only our own pages open in the window.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        let ours = url?.scheme == "http" && url?.host == "localhost" && url?.port == origin?.port
        decisionHandler(!ours ? .cancel : action.shouldPerformDownload ? .download : .allow)
    }

    // Exported chapters: ask where to save them.
    var saving: URL?
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping @MainActor (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedFilename
        panel.allowedContentTypes = [.mpeg4Audio]
        panel.beginSheetModal(for: window) { answer in
            guard answer == .OK, let url = panel.url else { return completionHandler(nil) }
            try? FileManager.default.removeItem(at: url)  // the panel has already asked about replacing it
            self.saving = url
            completionHandler(url)
        }
    }

    func downloadDidFinish(_ download: WKDownload) { tell("Saved “\(saving?.lastPathComponent ?? "your chapter")”.") }
    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if (error as? URLError)?.code != .cancelled { tell("Couldn't save the file. \(error.localizedDescription)") }
    }
    func tell(_ text: String) {
        web.callAsyncJavaScript("notice(text)", arguments: ["text": text], in: nil, in: .page)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.allowedContentTypes = [.epub, .pdf, .plainText] + [UTType(filenameExtension: "md")].compactMap { $0 }
        panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        let delete = message.hasPrefix("Delete")
        alert.addButton(withTitle: delete ? "Delete" : "OK").hasDestructiveAction = delete
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }
    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ note: Notification) {
        quitting = true
        try? lifeline.fileHandleForWriting.close()
        if server.isRunning { server.terminate() }
    }

    @objc func openPreferences() { web.evaluateJavaScript("openPreferences()") }
    @objc func zoomIn() { web.pageZoom = min(2.5, web.pageZoom + 0.1) }
    @objc func zoomOut() { web.pageZoom = max(0.6, web.pageZoom - 0.1) }
    @objc func zoomReset() { web.pageZoom = 1 }

    func buildMenu() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let top = NSMenuItem(), sub = NSMenu(title: title)
            items.forEach(sub.addItem)
            top.submenu = sub
            bar.addItem(top)
            if title == "Window" { NSApp.windowsMenu = sub }
        }
        func item(_ title: String, _ action: Selector, _ key: String = "", _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            return i
        }
        menu(appName, [item("About \(appName)", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), .separator(),
                       item("Preferences…", #selector(openPreferences), ","), .separator(),
                       item("Hide \(appName)", #selector(NSApplication.hide(_:)), "h"),
                       item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]), .separator(),
                       item("Quit \(appName)", #selector(NSApplication.terminate(_:)), "q")])
        menu("Edit", [item("Undo", Selector(("undo:")), "z"), item("Redo", Selector(("redo:")), "z", [.command, .shift]), .separator(),
                      item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
                      item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("View", [item("Actual Size", #selector(zoomReset), "0"), item("Zoom In", #selector(zoomIn), "="), item("Zoom Out", #selector(zoomOut), "-"), .separator(),
                      item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        menu("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Close", #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.activate()
app.run()
