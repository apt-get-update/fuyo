# 扶揺 Fuyō for Sailfish OS (aarch64): a Silica UI on Keel (Silica on Qt 6, from Reef's repo)
# over QtWebEngine 6.8 (Chum testing). Built by sailfish/build.sh rpm on the build machine.
Name:       fuyo
Version:    0.3.0
Release:    1
Summary:    Web browser, after KDE's Falkon
License:    GPL-3.0-or-later
URL:        https://github.com/apt-get-update/fuyo
Requires:   shipwright-keel-silica >= 0.1.0-36.2
Requires:   shipwright-keel-sailfishapp >= 0.1.0-17.1
Requires:   shipwright-keel-platform-webview
Requires:   shipwright-keel-platform-pickers >= 0.1.0-22.1
Requires:   qt6-qtdeclarative
Requires:   qt6-qtwebengine >= 6.8.4
Requires:   qt6-qtwayland
Requires:   qt6-sfos-maliit-platforminputcontext

%description
扶揺 Fuyō: a Silica browser on QtWebEngine, after KDE's Falkon. The site's colour on the bar
and the pages, the Speed Dial, Falkon's bookmarks and history files, YouTube on Invidious,
EasyList through Falkon's AdBlock core.

%prep
# Built by sailfish/build.sh on the build machine, from the source tree (%{src}).

%build
[ -x %{src}/%{name} ] || { echo "run sailfish/build.sh rpm: it builds %{name} first" >&2; exit 1; }

%install
cd %{src}
install -Dm755 %{name} %{buildroot}%{_bindir}/%{name}
install -d %{buildroot}%{_datadir}/%{name}
cp -r qml data %{buildroot}%{_datadir}/%{name}/
find %{buildroot} -name .claude -prune -exec rm -rf {} + # a tool's scratch folders, if any
install -d %{buildroot}%{_datadir}/%{name}/translations # Keel's SailfishApp loads fuyo-<lang>.qm there
install -m644 translations/*.qm %{buildroot}%{_datadir}/%{name}/translations/
install -Dm644 %{name}.desktop %{buildroot}%{_datadir}/applications/%{name}.desktop
install -Dm644 dragon.%{name}.service %{buildroot}%{_datadir}/dbus-1/services/dragon.%{name}.service
for n in 86 108 128 172; do
    install -Dm644 icons/$n.png %{buildroot}%{_datadir}/icons/hicolor/${n}x${n}/apps/%{name}.png
done

%post
# The links it opens (MimeType): the launcher learns them.
/usr/bin/update-desktop-database -q || :

%postun
/usr/bin/update-desktop-database -q || :

%files
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/dbus-1/services/dragon.%{name}.service
%{_datadir}/icons/hicolor/*/apps/%{name}.png
