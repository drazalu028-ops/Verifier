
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
    container:
      image: kivy/buildozer:latest
      options: --user root

    steps:
      - name: Checkout Repository
        uses: actions/checkout@v4

      - name: Cross-Compile Icarus Verilog v12_0 for arm64-v8a
        run: |
          apt-get update && apt-get install -y autoconf gperf git build-essential
          export NDK=$(find /root/.buildozer/android/platform -maxdepth 1 -name "android-ndk-*" | head -n 1)
          export TOOLCHAIN="$NDK/toolchains/llvm/prebuilt/linux-x86_64"
          export TARGET=aarch64-linux-android
          export API=21
          export AR="$TOOLCHAIN/bin/llvm-ar"
          export CC="$TOOLCHAIN/bin/$TARGET$API-clang"
          export AS="$CC"
          export CXX="$TOOLCHAIN/bin/$TARGET$API-clang++"
          export LD="$TOOLCHAIN/bin/ld"
          export RANLIB="$TOOLCHAIN/bin/llvm-ranlib"
          export STRIP="$TOOLCHAIN/bin/llvm-strip"

          git clone --depth 1 --branch v12_0 https://github.com /tmp/iverilog-src
          cd /tmp/iverilog-src
          sh autoconf.sh

          mkdir -p "$GITHUB_WORKSPACE/bin_arm64"
          ./configure --host=$TARGET --prefix="$GITHUB_WORKSPACE/bin_arm64" \
            ac_cv_func_malloc_0_nonnull=yes \
            ac_cv_func_realloc_0_nonnull=yes

          make -j$(nproc)
          make install

      - name: Build APK with Buildozer (Fixing Aidl & Paths)
        run: |
          cd "$GITHUB_WORKSPACE"

          export ANDROID_SDK_ROOT="$HOME/android-sdk"
          mkdir -p "$ANDROID_SDK_ROOT/licenses"
          printf "\n24333f8a63b6825ea9c5514f83c2829b004d1fee\n8933bad161af4178b1185d1a37fbf41ea5269c55\nd56f5187479451eabf01fb78af6dfcb131a6481e" > "$ANDROID_SDK_ROOT/licenses/android-sdk-license"
          printf "\n84831b9409646a918e30573bab4c9c91346d8abd\n504667f4c0de7af1a06de9f4b1727b84351f2910" > "$ANDROID_SDK_ROOT/licenses/android-sdk-preview-license"

          SDKMANAGER=$(find / -name "sdkmanager" 2>/dev/null | head -n 1)
          "$SDKMANAGER" --sdk_root="$ANDROID_SDK_ROOT" \
            "platform-tools" \
            "platforms;android-33" \
            "build-tools;33.0.2"

          export ANDROID_NDK_ROOT=$(find /root/.buildozer/android/platform -maxdepth 1 -name "android-ndk-*" | head -n 1)

          buildozer init || true
          sed -i 's/^title = .*/title = حمودي/' buildozer.spec
          sed -i 's/^package.name = .*/package.name = hamoudi/' buildozer.spec
          sed -i 's/^package.domain = .*/package.domain = org.thana/' buildozer.spec
          sed -i 's/^#android.archs = .*/android.archs = arm64-v8a/' buildozer.spec
          sed -i 's/^android.archs = .*/android.archs = arm64-v8a/' buildozer.spec
          sed -i 's/^#android.accept_sdk_license = .*/android.accept_sdk_license = True/' buildozer.spec
          sed -i 's/^android.accept_sdk_license = .*/android.accept_sdk_license = True/' buildozer.spec
          sed -i 's/^#android.build_tools = .*/android.build_tools = 33.0.2/' buildozer.spec
          sed -i 's/^android.build_tools = .*/android.build_tools = 33.0.2/' buildozer.spec
          sed -i "s|^#android.sdk_path = .*|android.sdk_path = $ANDROID_SDK_ROOT|" buildozer.spec
          sed -i "s|^android.sdk_path = .*|android.sdk_path = $ANDROID_SDK_ROOT|" buildozer.spec
          sed -i "s|^#android.ndk_path = .*|android.ndk_path = $ANDROID_NDK_ROOT|" buildozer.spec
          sed -i "s|^android.ndk_path = .*|android.ndk_path = $ANDROID_NDK_ROOT|" buildozer.spec

          buildozer -v android debug

      - name: Upload Hamoudi Android APK
        uses: actions/upload-artifact@v4
        with:
          name: Hamoudi-THANA-RTL-APK
          path: "bin/*.apk"
          if-no-files-found: error
