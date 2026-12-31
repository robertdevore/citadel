# Platform compatibility

| Platform | Current status | Evidence or verification needed |
|---|---|---|
| Intel macOS x86-64, macOS 26.6.2 build 25G83 | Verified for synthetic development use | Kujo 1.10.0, Apple Clang 17, installed native libraries, Chrome, CLI and foreground and background localhost listeners. Verified a same-host source build and headless packaged restore with process networking denied. [Release assessment](release-assessment.md), [offline installation receipt](../artifacts/offline-install-verification.json), [CLI verification](../artifacts/cli-verification.json) |
| Apple Silicon macOS | Adapter and launcher cross-linked. Runtime verification pending. | Apple Clang linked the arm64 desktop launcher and native host against the macOS 26.1 SDK. The packager’s relocation routine resolved all seven checksum-verified Homebrew libraries in a private Frameworks directory. Verify the Kujo VM, optional OCR, Office worker containment, filesystem failure behavior, browser behavior, and local Ollama on Apple Silicon. [Cross-compilation and linkage receipt](../artifacts/apple-silicon-source-verification.json) |
| Linux x86-64 and arm64 | Unsupported in this milestone | Implement and verify an OS-specific worker sandbox, private publication semantics, library linkage, and packaging. |
| Windows x86-64 | Unsupported in this milestone | Requires platform-specific storage, subprocess, terminal, and confinement work. |
| Intel macOS desktop development bundle | Verified on the listed Intel host | Manifest verification, packaged Office processing, WebKit startup and listener shutdown. Signing, notarization, and clean-host installation remain open. [Desktop verification](../artifacts/desktop-package-verification.json) |

The application has an ordinary workstation browser interface and headless CLI on the verified target. The workstation and Recovery keyboard fixtures pass in Chromium and Playwright WebKit on the listed Intel host. A windowless macOS `WKWebView` verified TIFF navigation and GIF playback with the desktop app's nonpersistent configuration. Safari, physical input in the desktop window, assistive technology, and physical disconnected installation remain open. Apply the release acceptance gates to each proposed target. [Keyboard verification](../artifacts/webkit-workstation-verification.json), [image preview verification](../artifacts/image-preview-verification.json), [release acceptance gates](release-gates.md)

The cross-linked arm64 launcher declares macOS 26.0 as its minimum deployment version. A complete Apple Silicon bundle and its supported macOS versions still require hardware verification. [Cross-compilation receipt](../artifacts/apple-silicon-source-verification.json)

After the arm64 relocation signing change, the Intel desktop package passed its full smoke on retry, verifying all 78 manifest files, WebKit startup, listener shutdown, and vault access after exit. Separate runs verified the synthetic sleep, session deactivation, and screen lock paths. The first smoke and two lock attempts timed out during WebKit startup. [Intel regression receipt](../artifacts/desktop-package-verification.json)

## Repeat the Apple Silicon source check

With the native build headers and OCR development dependencies on the pkg-config path, run `./scripts/check-arm64-source`. For alpha 2 on the Intel host this compiled all 18 native adapter translation units for arm64, including OCR and the export cleanup worker, and linked the arm64 desktop launcher. The script checks the architecture of each output. It does not link the native workers against arm64 dependencies or run the app on Apple Silicon. Those steps still require a target build and execution evidence.
