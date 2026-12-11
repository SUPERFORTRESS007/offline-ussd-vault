[app]
title = LBK USSD Vault
package.name = ussdvault
package.domain = org.lbk

source.dir = .
source.include_exts = py,json
source.exclude_dirs = .git,.github,.buildozer,bin,__pycache__

version = 1.0.0

requirements = python3,kivy==2.3.0,pyjnius

orientation = portrait
fullscreen = 0

# No permissions needed: the app uses ACTION_DIAL, not CALL_PHONE
android.permissions =

android.api = 34
android.minapi = 24
android.build_tools_version = 34.0.0
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
