// Mac Clean menu-bar widget.
// A status-bar item showing live CPU %, with a popover (the /widget page of the local
// server). Starts server.py if it isn't running, and stops it on quit if it started it.
// Build: ./menubar/build.sh  ->  "Mac Clean Menu.app" next to server.py

import AppKit
import WebKit

let port = 8765
let base = "http://127.0.0.1:\(port)"
let popoverSize = NSSize(width: 330, height: 560)

final class AppDelegate: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    private var statusItem: NSStatusItem!
    private let popover = NSPopover()
    private var web: WKWebView!
    private var server: Process?
    private var token = ""
    private var timer: Timer?

    func applicationDidFinishLaunching(_ notification: Notification) {
        startServerIfNeeded()

        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            let img = NSImage(systemSymbolName: "sparkles", accessibilityDescription: "Mac Clean")
            img?.isTemplate = true
            button.image = img
            button.imagePosition = .imageLeading
            button.font = NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)
            button.title = " –"
            button.target = self
            button.action = #selector(togglePopover(_:))
        }

        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "native")
        web = WKWebView(frame: NSRect(origin: .zero, size: popoverSize), configuration: config)
        web.navigationDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        let vc = NSViewController()
        vc.view = web
        popover.contentViewController = vc
        popover.contentSize = popoverSize
        popover.behavior = .transient
        popover.animates = true

        loadWidget()
        timer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.updateTitle() }
        updateTitle()
    }

    func applicationWillTerminate(_ notification: Notification) {
        server?.terminate()
    }

    // MARK: server

    private func serverIsUp() -> Bool {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/sbin/lsof")
        p.arguments = ["-ti", "tcp:\(port)", "-sTCP:LISTEN"]
        let out = Pipe()
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return false }
        p.waitUntilExit()
        return !(out.fileHandleForReading.readDataToEndOfFile().isEmpty)
    }

    private func startServerIfNeeded() {
        if let s = server, s.isRunning { return }  // ours is still starting up
        if serverIsUp() { return }
        let script = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("server.py")
        guard FileManager.default.fileExists(atPath: script.path) else {
            NSLog("MacCleanMenu: server.py not found next to the app at \(script.path)")
            return
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [script.path]
        var env = ProcessInfo.processInfo.environment
        env["MAC_CLEAN_NO_BROWSER"] = "1"
        p.environment = env
        p.currentDirectoryURL = script.deletingLastPathComponent()
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do { try p.run(); server = p } catch { NSLog("MacCleanMenu: could not start server: \(error)") }
    }

    // MARK: popover

    private func loadWidget() {
        web.load(URLRequest(url: URL(string: "\(base)/widget")!))
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        // Server still starting (or was restarted): try again shortly.
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            self?.startServerIfNeeded()
            self?.loadWidget()
        }
    }

    @objc private func togglePopover(_ sender: Any?) {
        if popover.isShown {
            popover.performClose(sender)
            return
        }
        guard let button = statusItem.button else { return }
        NSApp.activate(ignoringOtherApps: true)
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
        web.evaluateJavaScript("window.refresh && window.refresh()") { [weak self] _, err in
            if err != nil { self?.loadWidget() }  // page lost its token after a server restart
        }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        switch type {
        case "open":
            let hash = (body["hash"] as? String) ?? ""
            if let url = URL(string: "\(base)/#\(hash)") { NSWorkspace.shared.open(url) }
            popover.performClose(nil)
        case "size":
            if let h = body["h"] as? Double, h > 200, h < 900 {
                popover.contentSize = NSSize(width: popoverSize.width, height: CGFloat(h))
            }
        case "quit":
            NSApp.terminate(nil)
        default:
            break
        }
    }

    // MARK: menu-bar title (live CPU %)

    private func updateTitle() {
        if token.isEmpty { fetchToken(); return }
        var req = URLRequest(url: URL(string: "\(base)/api/stats")!, timeoutInterval: 5)
        req.setValue(token, forHTTPHeaderField: "X-Token")
        URLSession.shared.dataTask(with: req) { [weak self] data, resp, _ in
            guard let self else { return }
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            if code == 403 { DispatchQueue.main.async { self.token = "" }; return }
            if code == 0 {  // server not answering (stopped or crashed): start it again and get its new token
                DispatchQueue.main.async {
                    self.statusItem.button?.title = " –"
                    self.token = ""
                    self.startServerIfNeeded()
                }
                return
            }
            guard code == 200, let data,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                DispatchQueue.main.async { self.statusItem.button?.title = " –" }
                return
            }
            let cpu = (json["cpu"] as? Double).map { String(format: " %.0f%%", $0) } ?? " –"
            let disk = json["disk"] as? [String: Any]
            let mem = json["memory"] as? [String: Any]
            let num = { (d: [String: Any]?, k: String) -> Double in (d?[k] as? NSNumber)?.doubleValue ?? 0 }
            let free = num(disk, "free"), total = num(disk, "total")
            let swapUsed = num(mem, "swap_used"), swapTotal = num(mem, "swap_total")
            let freeGB = free / 1_073_741_824
            let diskLow = total > 0 && free / total < 0.10
            let swapHigh = swapTotal > 0 && swapUsed / swapTotal > 0.90
            DispatchQueue.main.async {
                self.statusItem.button?.title = (diskLow || swapHigh ? " ⚠︎" : "") + cpu
                var tip = String(format: "Mac Clean · CPU%@ · %.0f GB free", cpu, freeGB)
                if diskLow { tip += " · disk almost full" }
                if swapHigh { tip += " · memory pressure high" }
                self.statusItem.button?.toolTip = tip
                if diskLow {
                    self.alert("disk", String(format: "Only %.1f GB free (under 10%%). Open Mac Clean → Smart Scan to free space.", freeGB))
                }
                if swapHigh {
                    self.alert("swap", String(format: "Swap is %.1f GB (over 90%% full). Quit heavy apps in Mac Clean → Memory Relief, or restart.", swapUsed / 1_073_741_824))
                }
            }
        }.resume()
    }

    /// Mac notification, at most once every 6 hours per kind.
    private func alert(_ kind: String, _ text: String) {
        let key = "lastAlert.\(kind)"
        let last = UserDefaults.standard.double(forKey: key)
        let now = Date().timeIntervalSince1970
        guard now - last > 6 * 3600 else { return }
        UserDefaults.standard.set(now, forKey: key)
        let safe = text.replacingOccurrences(of: "\"", with: "'").replacingOccurrences(of: "\\", with: "")
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-e", "display notification \"\(safe)\" with title \"Mac Clean\""]
        try? p.run()
    }

    private func fetchToken() {
        URLSession.shared.dataTask(with: URL(string: "\(base)/widget")!) { [weak self] data, _, _ in
            guard let self, let data, let html = String(data: data, encoding: .utf8),
                  let r = html.range(of: #"name="api-token" content="([^"]+)""#, options: .regularExpression)
            else { DispatchQueue.main.async { self?.startServerIfNeeded() }; return }
            let match = String(html[r])
            let value = match.components(separatedBy: "content=\"").last?.dropLast() ?? ""
            DispatchQueue.main.async { self.token = String(value); self.updateTitle() }
        }.resume()
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)  // menu bar only, no Dock icon
app.run()
