# Chum's QtWebEngine 6.8.4 core with camera and hardware video, for Fuyō only.
# Do not replace Chum's library for other apps.
%global __provides_exclude_from ^%{_libdir}/fuyo/.*$
Name:       fuyo-webengine
Version:    6.8.4
Release:    6
Summary:    QtWebEngine core with camera and hardware video, for Fuyō
# Qt's choice (LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only) with RootGPT's droidmedia
# decoder (RooTitanium, GPL-3.0-or-later) leaves GPL-3.0-only.
License:    GPL-3.0-only
URL:        https://github.com/apt-get-update/fuyo
Requires:   qt6-qtwebengine = %{version}
Requires:   droidmedia
Requires:   gecko-camera

%description
Chum's libQt6WebEngineCore %{version} with RooTitanium's droidmedia video decoder (hardware
H.264) and the phone's cameras through gecko-camera, for 扶揺 Fuyō only.

%prep

%build
[ -s %{lib} ] || { echo "no %{lib}: run sailfish/build.sh rpm" >&2; exit 1; }

%install
install -Dm755 %{lib} %{buildroot}%{_libdir}/fuyo/libQt6WebEngineCore.so.%{version}
ln -s libQt6WebEngineCore.so.%{version} %{buildroot}%{_libdir}/fuyo/libQt6WebEngineCore.so.6

%files
%{_libdir}/fuyo
