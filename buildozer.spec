[app]
title = THANA RTL Verifier
package.name = thanaverifier
package.domain = org.thana

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,v,sv
source.include_patterns = bin_arm64/*

version = 1.0
requirements = python3,kivy==2.3.0

orientation = portrait
fullscreen = 0

android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a
android.allow_backup = True
android.accept_sdk_license = True

p4a.fork = kivy
p4a.branch = master

[buildozer]
log_level = 2
warn_on_root = 0
