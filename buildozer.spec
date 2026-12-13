[app]
title = LBK USSD Vault
package.name = ussdvault
package.domain = org.lbk

source.dir = .
source.include_exts = py,json,png
source.exclude_dirs = .git,.github,.buildozer,bin,__pycache__

version = 1.0.0

requirements = python3,kivy==2.3.0,pyjnius

icon.filename = %(source.dir)s/icon.png

orientation = portrait
fullscreen = 0

# No permissions needed: the app uses ACTION_DIAL, not CALL_PHONE
android.permissions =

android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.ndk = 25b
android.ndk_api = 24
# Pin python-for-android to a stable release (master now builds Python 3.14, which Kivy 2.3.0 can't compile)
p4a.branch = v2024.01.21
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
