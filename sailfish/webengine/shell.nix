# The host tools to cross-build QtWebEngine 6.8 for the phone: nix-shell sailfish/webengine/shell.nix
# Pinned nixpkgs 24.11, its Qt moved to the phone's 6.8.4 for moc, rcc, syncqt and qmlcachegen
# (built here once), clang 18 (the generation Chromium 122 was built with).
let
  pkgs = import (fetchTarball {
    url = "https://github.com/NixOS/nixpkgs/archive/50ab793786d9de88ee30ec4e4c24fb4236fc2674.tar.gz";
    sha256 = "1s2gr5rcyqvpr58vxdcb095mdhblij9bfzaximrva2243aal3dgx";
  }) {};
  llvm = pkgs.llvmPackages_18;
  qt = pkgs.qt6.overrideScope (self: super: let
    v = m: sha256: super.${m}.overrideAttrs {
      version = "6.8.4";
      src = pkgs.fetchurl {
        url = "https://download.qt.io/archive/qt/6.8/6.8.4/submodules/${m}-everywhere-opensource-src-6.8.4.tar.xz";
        inherit sha256;
      };
    };
  in {
    qtbase = v "qtbase" "0bsk4p8qpzgaza7sgkdf9q2dl2ah3klaj7j46zx6ig1wzbrznbak";
    qtdeclarative = v "qtdeclarative" "1z38szfgigakarvxms6cpyi5c6z5mcgn5k8fczdbkyq79jnqmrp4";
    qtshadertools = v "qtshadertools" "1gbyr23xv70ff23lkg3awzsgdxsr8wn12sbqi613p42j5dlp16ip";
  });
  qtHost = pkgs.symlinkJoin {
    name = "qt-host-6.8.4";
    paths = with qt; [ qtbase qtdeclarative qtshadertools ];
  };
in
(pkgs.mkShell.override { stdenv = llvm.stdenv; }) {
  packages = with pkgs; [
    llvm.lld llvm.llvm cmake ninja pkg-config gperf bison flex perl nodejs git
    (python3.withPackages (p: [ p.html5lib ]))
    curl rpm cpio xz ccache
  ];
  QT_HOST_PATH = qtHost;
  # Chromium's host tools find their libraries (the system ones it uses) with this pkg-config.
  # Chromium clears PKG_CONFIG_PATH before it runs it, so the path (Nix's, with what the
  # libraries pull in) is written inside.
  PKG_CONFIG_HOST = pkgs.runCommand "pkg-config-host" {
    nativeBuildInputs = [ pkgs.pkg-config ];
    buildInputs = with pkgs; [ nss libevent libjpeg libpng libwebp fontconfig freetype harfbuzz libopus dbus libdrm mesa ];
  } ''
    printf '#!/bin/sh\nPKG_CONFIG_PATH=%s exec %s "$@"\n' \
      "$PKG_CONFIG_PATH" ${pkgs.pkg-config-unwrapped}/bin/pkg-config > $out
    chmod +x $out
  '';
  # The phone's code: clang without Nix's wrapper, so no Nix paths or flags reach it.
  TARGET_CLANG = "${llvm.clang-unwrapped}/bin";
  CLANG_RESOURCE_DIR = "${llvm.clang}/resource-root";
}
