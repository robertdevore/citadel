# Platform compatibility

| Platform | Current status | Evidence or verification needed |
|---|---|---|
| Intel macOS x86-64, macOS 26.6.2 build 25G83 | Verified for synthetic development use | Kujo 1.10.0, Apple Clang 17, installed native libraries, Chrome, CLI and foreground and background localhost listeners. Verified a same-host source build and headless packaged restore with process networking denied. [Release assessment](release-assessment.md), [offline installation receipt](../artifacts/offline-install-verification.json), [CLI verification](../artifacts/cli-verification.json) |
| Apple Silicon macOS | Unverified | Verify the VM, native adapter linkage, Office worker containment, filesystem failure behavior, browser behavior, and separate local Ollama results. |
| Linux x86-64 and arm64 | Unsupported in this milestone | Implement and verify an OS-specific worker sandbox, private publication semantics, library linkage, and packaging. |
| Windows x86-64 | Unsupported in this milestone | Requires platform-specific storage, subprocess, terminal, and confinement work. |
| Intel macOS desktop development bundle | Verified on the listed Intel host | Manifest verification, packaged Office processing, WebKit startup and listener shutdown. Signing, notarization, and clean-host installation remain open. [Desktop verification](../artifacts/desktop-package-verification.json) |

The application has an ordinary workstation browser interface and headless CLI on the verified target. The workstation and Recovery keyboard fixtures pass in Chromium and Playwright WebKit on the listed Intel host. A windowless macOS `WKWebView` verified TIFF navigation and GIF playback with the desktop app's nonpersistent configuration. Safari, physical input in the desktop window, assistive technology, and physical disconnected installation remain open. Apply the release acceptance gates to each proposed target. [Keyboard verification](../artifacts/webkit-workstation-verification.json), [image preview verification](../artifacts/image-preview-verification.json), [release acceptance gates](release-gates.md)
