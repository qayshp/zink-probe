# Android photo sharing and platform scope

Android owners can use C&A Marketing’s official **HP Sprocket** app to receive a
photo from another app. The vendor’s Select support guide documents this
workflow. We verified the Android handoff as far as the photo preview and
deferred a separate Android target for this project. [Google Play listing](https://play.google.com/store/apps/details?id=com.hp.impulse.sprocket) · [Vendor Select app guide](https://sprocketprinters.com/pages/select-photo-printer-using-app)

## Verified Share workflow

On 2026-12-01, a disposable Android 16 (API 36, arm64) emulator ran the original
signed `com.hp.impulse.sprocket` APK, version **3.0.2921.1** (build **74251**),
with its arm64, English, and xxxhdpi splits. The APK hash and provenance are in
[NEWER_APK.md](NEWER_APK.md). A separate fixture app passed a single synthetic
JPEG through the Android Sharesheet using `ACTION_SEND` and a temporary read
grant for the image’s content URI.

1. **Before first-run setup**, selecting **Sprocket** in the system Sharesheet
   displayed **Launch the sprocket app** and asked for acceptance of the terms
   in the main app. The notice could be dismissed.
2. In the main app, **I’ll do it later** skipped account signup. **explore
   sprocket** opened the EULA and terms screen. **Get Started** advanced to
   data collection. We left both optional boxes unchecked, chose **Continue**
   and **Yes, I’m Sure**, and declined notifications.
3. **After setup, two of two cold handoffs passed.** We force-stopped Sprocket and
   verified its process was absent before each share. Selecting **Sprocket**
   opened the actual synthetic photo in the vendor’s print preview, with
   **Add New Printer**, **Copies**, and **Tiles** visible. The terms prompt did
   not recur.

Both post-setup handoffs ran in airplane mode, without an account, a paired
printer, or access to the photo library, Bluetooth, or notifications. The
temporary read grant sufficed for the one shared JPEG. We stopped at preview,
before any job submission. Physical Android pairing and printing, other Android
versions and vendor builds, and the iOS app’s terms behavior remain outside
this result.

## Why we are deferring an Android target

The official app already covers the photo-sharing entry point, including
preview after one-time setup. A small Android receiver is technically feasible.
Shipping one would also require Android Bluetooth permissions and lifecycle
handling, durable job recovery, packaging and updates, and physical device
validation. A system printer in Android’s **Print** menu would be a separate
integration using Android’s `PrintService` API. [Android Sharesheet receiving](https://developer.android.com/develop/ui/compose/sharing/receive) · [Android PrintService](https://developer.android.com/reference/android/printservice/PrintService)

OpenZinkBooth is an open-source option for picking a photo inside the app. Its
README lists the HP Sprocket Select, and the v0.6 manifest declares an app
launcher without an incoming `ACTION_SEND` handler. We did not exercise that
app on a printer in this test. [OpenZinkBooth](https://github.com/oliexdev/openZinkBooth) · [v0.6 Android manifest](https://github.com/oliexdev/openZinkBooth/blob/v0.6/app/src/main/AndroidManifest.xml#L24-L36)

Our current priorities are the desktop print queues and the iPhone Share
workflow. Revisit Android if the official flow breaks reproducibly for Select
owners, if the vendor drops support, or if there is concrete demand for
system-wide printing or an independent client with explicit job recovery.
If revisited, first reproduce the user need and test a one-photo Share workflow
with a physical Android handset and Select before scheduling a system print
service. The separate Android research remains useful for comparing image
preparation and tracing the printer protocol. [Desktop driver roadmap](DRIVER_ROADMAP.md) · [Android renderer experiment](ANDROID_RUNTIME.md)
