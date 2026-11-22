"""Native macOS window for the local Streamlit app."""

from contextlib import ExitStack
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time

import objc
from AppKit import (
    NSAlert, NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered,
    NSMenu, NSMenuItem, NSModalResponseOK, NSOpenPanel, NSRunningApplication, NSSavePanel,
    NSTextField, NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskResizable, NSWindowStyleMaskTitled, NSWorkspace,
)
from Foundation import NSBundle, NSObject, NSMakeRect, NSMakeSize, NSTimer, NSURL, NSURLRequest
from WebKit import (
    WKMediaCaptureTypeMicrophone, WKNavigationActionPolicyAllow, WKNavigationActionPolicyCancel,
    WKNavigationActionPolicyDownload, WKNavigationResponsePolicyAllow, WKNavigationResponsePolicyCancel,
    WKNavigationResponsePolicyDownload, WKNavigationTypeLinkActivated, WKPermissionDecisionDeny,
    WKPermissionDecisionPrompt, WKWebView, WKWebViewConfiguration,
)

from scripts.desktop_app import browser_url, lock_instance, port_is_free, ready, runtime_directory, serve_for_launcher


def alert(message):
    panel = NSAlert.alloc().init()
    panel.setMessageText_("MockMate")
    panel.setInformativeText_(message)
    panel.runModal()


def make_menu(app):
    bar = NSMenu.alloc().init()
    for title, actions in (
        ("MockMate", (("退出 MockMate", "terminate:", "q"),)),
        ("编辑", (("剪切", "cut:", "x"), ("复制", "copy:", "c"), ("粘贴", "paste:", "v"), ("全选", "selectAll:", "a"))),
    ):
        item = NSMenuItem.alloc().init()
        submenu = NSMenu.alloc().initWithTitle_(title)
        for label, selector, shortcut in actions:
            submenu.addItemWithTitle_action_keyEquivalent_(label, selector, shortcut)
        item.setSubmenu_(submenu)
        bar.addItem_(item)
    app.setMainMenu_(bar)


def activate_owner(lock):
    lock.seek(0)
    try:
        pid = int(lock.read(16))
    except ValueError:
        return False
    owner = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if owner and owner.bundleIdentifier() == NSBundle.mainBundle().bundleIdentifier():
        owner.unhide()
        owner.activateWithOptions_(0)
        return True
    return False


class RoomWindow(NSObject):
    @objc.python_method
    def configure(self, port, token, worker, resources):
        self.port = port
        self.token = token
        self.worker = worker
        self.resources = resources
        self.started = time.monotonic()
        self.downloads = {}
        mask = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 1120, 760), mask, NSBackingStoreBuffered, False,
        )
        self.window.setTitle_("MockMate")
        self.window.setContentMinSize_(NSMakeSize(620, 460))
        self.window.setReleasedWhenClosed_(False)
        self.window.center()
        self.status = NSTextField.labelWithString_("正在启动 MockMate…")
        self.status.setFrame_(NSMakeRect(28, 36, 540, 24))
        self.window.contentView().addSubview_(self.status)
        # The default WebKit data store persists this app’s local drafts and transcripts.
        configuration = WKWebViewConfiguration.alloc().init()
        configuration.setAllowsAirPlayForMediaPlayback_(False)
        self.web = WKWebView.alloc().initWithFrame_configuration_(self.window.contentView().bounds(), configuration)
        self.web.setUIDelegate_(self)
        self.web.setNavigationDelegate_(self)
        self.window.makeKeyAndOrderFront_(None)
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(0.2, self, "pollWorker:", None, True)

    @objc.typedSelector(b"v@:@")
    def pollWorker_(self, timer):
        if self.worker.poll() is not None or time.monotonic() - self.started > 25:
            timer.invalidate()
            self.status.setStringValue_("无法启动本地服务。请退出 MockMate 后重试。")
            self.resources.close()
        elif ready(self.port, self.token):
            timer.invalidate()
            self.window.setContentView_(self.web)
            url = NSURL.URLWithString_(browser_url(self.port, self.token))
            self.web.loadRequest_(NSURLRequest.requestWithURL_(url))

    def applicationShouldTerminateAfterLastWindowClosed_(self, _app):
        return True

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
        self.window.makeKeyAndOrderFront_(None)
        return True

    def applicationWillTerminate_(self, _notice):
        self.web.stopLoading()
        for staging, _destination in self.downloads.values():
            staging.cleanup()
        self.resources.close()

    @objc.python_method
    def local_url(self, url):
        return bool(url and url.scheme() == "http" and url.host() == "127.0.0.1" and url.port() == self.port)

    @objc.python_method
    def open_external_link(self, action):
        url = action.request().URL()
        if url and url.scheme() in ("http", "https") and action.navigationType() == WKNavigationTypeLinkActivated:
            NSWorkspace.sharedWorkspace().openURL_(url)

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, web, action, decide):
        url = action.request().URL()
        if self.local_url(url) or (url and url.scheme() == "blob" and
                                   self.local_url(NSURL.URLWithString_(url.resourceSpecifier()))):
            if action.shouldPerformDownload():
                decide(WKNavigationActionPolicyDownload)
            else:
                decide(WKNavigationActionPolicyAllow)
            return
        if action.sourceFrame().isMainFrame():
            self.open_external_link(action)
        decide(WKNavigationActionPolicyCancel)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, web, config, action, features):
        if action.sourceFrame().isMainFrame():
            if self.local_url(action.request().URL()):
                web.loadRequest_(action.request())
            else:
                self.open_external_link(action)
        return None

    def webView_decidePolicyForNavigationResponse_decisionHandler_(self, web, response, decide):
        if not self.local_url(response.response().URL()):
            decide(WKNavigationResponsePolicyCancel)
        elif response.canShowMIMEType():
            decide(WKNavigationResponsePolicyAllow)
        else:
            decide(WKNavigationResponsePolicyDownload)

    def webView_requestMediaCapturePermissionForOrigin_initiatedByFrame_type_decisionHandler_(
        self, _web, origin, frame, capture_type, decide,
    ):
        trusted = origin.protocol() == "http" and origin.host() == "127.0.0.1" and origin.port() == self.port
        if trusted and frame.isMainFrame() and capture_type == WKMediaCaptureTypeMicrophone:
            decide(WKPermissionDecisionPrompt)
        else:
            decide(WKPermissionDecisionDeny)

    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, web, parameters, frame, complete):
        if not (self.local_url(web.URL()) and frame.isMainFrame()):
            complete(None)
            return
        panel = NSOpenPanel.openPanel()
        panel.setAllowsMultipleSelection_(parameters.allowsMultipleSelection())
        panel.setCanChooseDirectories_(parameters.allowsDirectories())
        panel.beginSheetModalForWindow_completionHandler_(
            self.window, lambda result: complete(panel.URLs() if result == NSModalResponseOK else None),
        )

    def webView_navigationAction_didBecomeDownload_(self, _web, _action, download):
        download.setDelegate_(self)

    def webView_navigationResponse_didBecomeDownload_(self, _web, _response, download):
        download.setDelegate_(self)

    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(
        self, download, _response, filename, complete,
    ):
        panel = NSSavePanel.savePanel()
        panel.setNameFieldStringValue_(Path(filename).name)

        def selected(result):
            if result != NSModalResponseOK:
                complete(None)
                return
            try:
                staging = TemporaryDirectory(prefix="mockmate-download-")
            except OSError:
                complete(None)
                alert("无法准备下载。请检查系统存储空间后重试。")
                return
            self.downloads[download] = (staging, panel.URL().path())
            complete(NSURL.fileURLWithPath_(str(Path(staging.name) / "download")))

        panel.beginSheetModalForWindow_completionHandler_(self.window, selected)

    def downloadDidFinish_(self, download):
        staging, destination = self.downloads.pop(download)
        try:
            shutil.move(str(Path(staging.name) / "download"), destination)
        except OSError:
            alert("无法保存文件。请选择可写入的位置后重试。")
        finally:
            staging.cleanup()

    def download_didFailWithError_resumeData_(self, download, _error, _data):
        export = self.downloads.pop(download, None)
        if export:
            export[0].cleanup()
            alert("下载中断。请从面试记录重新下载。")


def show_window(port):
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    with ExitStack() as resources:
        try:
            directory = runtime_directory()
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            lock = resources.enter_context((directory / f"instance-{port}.lock").open("a+b", buffering=0))
            if not lock_instance(lock):
                if not activate_owner(lock):
                    app.activateIgnoringOtherApps_(True)
                    alert("已有 MockMate 实例正在运行。若从浏览器版升级，请退出旧的启动器再打开。")
                return
            lock.truncate(0)
            lock.write(str(os.getpid()).encode("ascii"))
            app.activateIgnoringOtherApps_(True)
            if not port_is_free(port):
                alert(f"本机端口 {port} 已被占用。关闭占用该端口的应用后重试。")
                return
            token, worker = resources.enter_context(serve_for_launcher(port, directory))
        except OSError:
            alert("无法启动本地服务。请检查安装或重新打开。")
            return
        make_menu(app)
        delegate = RoomWindow.alloc().init()
        delegate.configure(port, token, worker, resources)
        app.setDelegate_(delegate)
        app.run()
