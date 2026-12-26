name: Build ANDROID APK ONLY (Hamoudi)

on:
  workflow_dispatch:
  push:
    paths:
      - '.github/workflows/build_apk.yml'
      - 'main.py'

jobs:
  build-android:
    runs-on: ubuntu-22.04

    steps:
      - name: Checkout Repository
        uses: actions/checkout@v4

      - name: Install Build Dependencies & Static Icarus Verilog
        run: |
          sudo apt-get update
          sudo apt-get install -y \
            autoconf gperf git build-essential zip unzip openjdk-17-jdk \
            python3-pip python3-setuptools libffi-dev libssl-dev libltdl-dev \
            zlib1g-dev libncurses5:i386 libstdc++6:i386 zlib1g:i386 \
            gcc-aarch64-linux-gnu g++-aarch64-linux-gnu

          git clone --depth 1 --branch v12_0 https://github.com /tmp/iverilog-src
          cd /tmp/iverilog-src
          sh autoconf.sh

          mkdir -p "$GITHUB_WORKSPACE/bin_arm64"
          ./configure --host=aarch64-linux-gnu --prefix="$GITHUB_WORKSPACE/bin_arm64" \
            CC=aarch64-linux-gnu-gcc \
            CXX=aarch64-linux-gnu-g++ \
            LDFLAGS="-static" \
            ac_cv_func_malloc_0_nonnull=yes \
            ac_cv_func_realloc_0_nonnull=yes

          make -j$(nproc)
          make install

      - name: Patch Buildozer Source Code to Eliminate 'yes' Broken Pipe Forever
        run: |
          pip install --upgrade pip
          pip install buildozer "cython==0.29.36"

          # تعديل كود مكتبة buildozer نفسه لحذف استدعاء yes الذي يسبب Broken pipe
          python3 - << 'EOF'
          import buildozer, os, glob
          b_dir = os.path.dirname(buildozer.__file__)
          for py_file in glob.glob(os.path.join(b_dir, "**", "*.py"), recursive=True):
              with open(py_file, "r", encoding="utf-8") as f:
                  content = f.read()
              if "yes" in content and "sdkmanager" in content:
                  content = content.replace('sh.yes(', 'sh.echo("y", ')
                  content = content.replace('"yes | "', '""')
                  content = content.replace("'yes | '", "''")
                  with open(py_file, "w", encoding="utf-8") as f:
                      f.write(content)
                  print("Patched:", py_file)
          EOF

      - name: Link Pre-installed SDK & Build APK
        run: |
          mkdir -p "$HOME/.buildozer/android/platform"
          ln -sfn "$ANDROID_SDK_ROOT" "$HOME/.buildozer/android/platform/android-sdk"
          mkdir -p "$ANDROID_SDK_ROOT/tools/bin"
          ln -sfn "$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" "$ANDROID_SDK_ROOT/tools/bin/sdkmanager"

          "$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_SDK_ROOT" \
            "build-tools;33.0.2" \
            "platforms;android-33" \
            "ndk;25.1.8937393"

          ln -sfn "$ANDROID_SDK_ROOT/ndk/25.1.8937393" "$HOME/.buildozer/android/platform/android-ndk-r25b"

          rm -f buildozer.spec
          cat << 'EOF' > buildozer.spec
          [app]
          title = حمودي
          package.name = hamoudi
          package.domain = org.thana
          source.dir = .
          source.include_exts = py,png,jpg,kv,atlas,v,so,vvp,ivl
          version = 2.0
          requirements = python3,kivy
          orientation = portrait
          fullscreen = 0
          android.permissions = INTERNET
          android.api = 33
          android.minapi = 21
          android.ndk = 25b
          android.build_tools = 33.0.2
          android.archs = arm64-v8a
          android.accept_sdk_license = True
          [buildozer]
          log_level = 2
          warn_on_root = 0
          EOF
          python3 -c 'lines=open("buildozer.spec").readlines(); open("buildozer.spec","w").writelines(l[10:] if l.startswith("          ") else l for l in lines)'

          buildozer -v android debug

      - name: Upload Hamoudi Android APK
        uses: actions/upload-artifact@v4
        with:
          name: Hamoudi-THANA-RTL-APK
          path: "bin/*.apk"
          if-no-files-found: error
