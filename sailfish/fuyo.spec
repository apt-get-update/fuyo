# 扶揺 Fuyō for Sailfish OS (aarch64): a Silica UI on Keel (Silica on Qt 6, our fork)
# over its own QtWebEngine 6.140 (fuyo-webengine). Built by sailfish/build.sh rpm on the build machine.
Name:       fuyo
Version:    0.5.1
Release:    1
Summary:    Web browser, built on KDE Falkon's code
License:    GPL-3.0-or-later
URL:        https://github.com/apt-get-update/fuyo
Requires:   shipwright-keel-silica >= 0.1.0-36.17
Requires:   shipwright-keel-sailfishapp >= 0.1.0-17.1
Requires:   shipwright-keel-platform-webview
Requires:   shipwright-keel-platform-pickers >= 0.1.0-22.1
# Nemo.Ngf: the haptics (Silica's pulley); without it they are silently gone.
Requires:   shipwright-keel-nemo-compat
Requires:   qt6-qtdeclarative
# Its own engine, never Chum's: an older Chromium on the data of this one loses the cookies.
Requires:   fuyo-webengine >= 6.140.1-1
%global __requires_exclude ^libQt6WebEngine.*$
Requires:   qt6-qtwayland
# Keel's build of the keyboard's plugin: Chum's does not tell the keyboard's size, and the address sits on it.
Requires:   shipwright-keel-maliit >= 1.0.1-2

%description
扶揺 Fuyō: a Silica browser on QtWebEngine, built on KDE Falkon's code. The site's colour on the bar
and the pages, the Speed Dial, Falkon's bookmarks and history files, YouTube on Invidious,
EasyList through Falkon's AdBlock core.

# This description section includes metadata for SailfishOS:Chum, see
# https://github.com/sailfishos-chum/main/blob/main/Metadata.md
%if 0%{?_chum}
Title: Fuyō
Type: desktop-application
DeveloperName: apt-get-update
Categories:
 - Network
 - WebBrowser
Custom:
  Repo: https://github.com/apt-get-update/fuyo
PackageIcon: https://github.com/apt-get-update/fuyo/raw/master/sailfish/icons/172.png
Screenshots:
 - https://github.com/apt-get-update/fuyo/raw/master/docs/shots/sailfish.png
 - https://github.com/apt-get-update/fuyo/raw/master/docs/shots/sailfish-tabs.png
 - https://github.com/apt-get-update/fuyo/raw/master/docs/shots/sailfish-menu.png
 - https://github.com/apt-get-update/fuyo/raw/master/docs/shots/sailfish-settings.png
%endif

%prep
# Built by sailfish/build.sh on the build machine, from the source tree (%{src}).

%build
[ -x %{src}/%{name} ] || { echo "run sailfish/build.sh rpm: it builds %{name} first" >&2; exit 1; }

%install
cd %{src}
install -Dm755 %{name} %{buildroot}%{_bindir}/%{name}
install -d %{buildroot}%{_datadir}/%{name}
cp -r qml data %{buildroot}%{_datadir}/%{name}/
install -Dm644 icons/172.png %{buildroot}%{_datadir}/%{name}/icons/172.png # the About page's
find %{buildroot} -name .claude -prune -exec rm -rf {} + # a tool's scratch folders, if any
install -d %{buildroot}%{_datadir}/%{name}/translations # Keel's SailfishApp loads fuyo-<lang>.qm there
install -m644 translations/*.qm %{buildroot}%{_datadir}/%{name}/translations/
install -Dm644 %{name}.desktop %{buildroot}%{_datadir}/applications/%{name}.desktop
install -Dm644 dragon.%{name}.service %{buildroot}%{_datadir}/dbus-1/services/dragon.%{name}.service
for n in 86 108 128 172; do
    install -Dm644 icons/$n.png %{buildroot}%{_datadir}/icons/hicolor/${n}x${n}/apps/%{name}.png
done

%files
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/dbus-1/services/dragon.%{name}.service
%{_datadir}/icons/hicolor/*/apps/%{name}.png
