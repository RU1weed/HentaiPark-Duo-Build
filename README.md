# HentaiPark for iPhone Duo

Unofficial build instructions for [Hentai-Park v0.17.5](https://github.com/twobirdsfly/Hentai-Park/tree/b3cc1b9f44f727bf865e84e2d9e7f53eaaf895aa) using Xcode 27.2 and the iOS 27.2 SDK. The upstream project is licensed under [AGPL-3.0](https://github.com/twobirdsfly/Hentai-Park/blob/b3cc1b9f44f727bf865e84e2d9e7f53eaaf895aa/LICENSE).

## Compatibility changes

The scripts select the iOS 27.2 SDK for dynamic resizing and preserve the original app identity. Three WebKit calls use the result-returning [async overload](https://developer.apple.com/documentation/webkit/wkwebview/evaluatejavascript(_:in:contentworld:)) to retrieve the existing site readiness flag and user agent. Their original frame, isolated content world, validation and error handling stay intact. The build prints the complete app diff. The upstream AGPL-3.0 license applies to these changes.

## Build

Run **Build for iPhone Duo** under **Actions** on the main branch. The workflow fetches the exact upstream source above. Separate ARM64 jobs build the device IPA and check startup on a simulator. Each job limits the cross-platform build to the relevant Apple target. The app version, bundle ID, runtime and bundled site scripts come from upstream.

The device artifact contains an unsigned IPA and its SHA-256 checksum. Use your own signing identity for installation. Back up app data first, especially when switching from the older Flutter client. A successful simulator launch does not verify folding, updates against live sites or migration of an existing installation.

This repository contains only build instructions and verification code. It requires no signing certificates, provisioning profiles or service credentials.
