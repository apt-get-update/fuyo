# QtWebEngine 6.140 (Chromium 140) for Fuyō alone, whole: libraries, web process, QML modules,
# resources, all in /usr/lib64/fuyo. Chum's qt6-qtwebengine stays as it is for the other apps, so
# nothing here is offered to them (Provides), nor asked of it (Requires).
%global __provides_exclude_from ^%{_libdir}/fuyo/.*$
%global __requires_exclude ^libQt6WebEngine.*$
Name:       fuyo-webengine
Version:    6.140.1
Release:    4
Summary:    QtWebEngine 6.140 with the phone's camera and hardware video, for Fuyō
# Qt's choice (LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only) with RootGPT's droidmedia
# decoder (RooTitanium, GPL-3.0-or-later) leaves GPL-3.0-only.
License:    GPL-3.0-only
URL:        https://github.com/apt-get-update/fuyo
# Qt's private API of 6.8 (rpm finds it: Qt_6.8_PRIVATE_API): a Qt 6.9 on the phone asks for a new build.
Requires:   qt6-qtbase-gui
Requires:   qt6-qtdeclarative
Requires:   droidmedia
Requires:   gecko-camera
# No Conflicts with the Fuyō before 0.5.0: Harpoon reads the name without the version, and refuses
# the two of one release together. Fuyō and its engine come together, by Harpoon and install.sh.

%description
QtWebEngine %{version} (Chromium 140) built for the phone's Qt 6.8, with RooTitanium's droidmedia
video decoder (hardware H.264, H.265, VP9), the phone's cameras through gecko-camera and its GPU
driver, for 扶揺 Fuyō only.

%prep

%build
[ -s %{stage}/usr/lib64/fuyo/libQt6WebEngineCore.so.%{version} ] || { echo "no engine in %{stage}: webengine/build.sh all, or make webengine-cloud" >&2; exit 1; }

%install
mkdir -p %{buildroot}%{_libdir} %{buildroot}%{_datadir}/licenses/%{name}
cp -a %{stage}/usr/lib64/fuyo %{buildroot}%{_libdir}/
cp %{notices}/* %{buildroot}%{_datadir}/licenses/%{name}/
mv %{buildroot}%{_datadir}/licenses/%{name}/licences.txt %{buildroot}%{_libdir}/fuyo/

%files
%{_libdir}/fuyo
%{_datadir}/licenses/%{name}
