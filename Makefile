# 扶揺 Fuyō's builds. `make` lists the targets.
# PHONE: the phone's ssh name (default jolla). WORK: webengine/build.sh's work folder, for the
# fuyo-webengine package (default sailfish/webengine/.work; kept when already built).
PHONE ?= jolla
SAILFISH = sailfish/build.sh

.PHONY: help docs test test-qml test-app check secrets bench phone phone-install phone-dev phone-dials store clean

help:
	@echo "make test            the C++ tests and fuzzing with ASan/UBSan, the tab stacks tag rules, make test-qml and make test-app"
	@echo "make test-qml        the QML host tests on a host Keel build (KEEL_QML=<build>/qml; offscreen, then OpenGL under Xvfb)"
	@echo "make test-app        the real app on mock sites, used by a mock finger (KEEL_QML=, as test-qml; Xvfb)"
	@echo "make check           all of src/ with strict warnings and GCC's static analyzer (sailfish/tests/check.sh), then make secrets"
	@echo "make secrets         gitleaks: the git history, the changes and the new files (.gitleaksignore)"
	@echo "make bench           the AdBlock benchmark, with its time budgets (sailfish/tests/run.sh bench)"
	@echo "make phone           Sailfish OS packages (sailfish/RPMS/: fuyo and fuyo-webengine; WORK=)"
	@echo "make phone-install   build and install it on PHONE"
	@echo "make phone-dev       a test copy on PHONE (~/fuyo-dev, its own data; run: sh ~/fuyo-dev/dev.sh)"
	@echo "make phone-dials     the desktop's Speed Dial (folders too) to Fuyō on PHONE (DEV=1: the test copy)"
	@echo "make store           one zip per plugin in dist/ (store.kde.org)"
	@echo "make docs            the Harpoon QR code (docs/add-to-harpoon.png)"
	@echo "make clean           remove the Sailfish build leftovers (the packages in RPMS/ stay)"

test:
	sailfish/tests/run.sh
	python3 -m unittest discover -s plugins/tabstack -p 'test_*.py'
	sailfish/tests/qml.sh
	sailfish/tests/app.sh

test-qml:
	sailfish/tests/qml.sh

test-app:
	sailfish/tests/app.sh

# The README's Harpoon QR code (PNG: a forced dark theme inverts SVG boxes).
docs:
	qrencode -o docs/add-to-harpoon.png -s 8 -m 2 https://github.com/apt-get-update/fuyo

check:
	@rc=0; sailfish/tests/check.sh || rc=1; sailfish/tests/secrets.sh || rc=1; exit $$rc

secrets:
	sailfish/tests/secrets.sh

bench:
	sailfish/tests/run.sh bench

phone:
	$(SAILFISH) rpm

phone-install:
	$(SAILFISH) install $(PHONE)

phone-dev:
	$(SAILFISH) $(PHONE)

phone-dials:
	sailfish/dials.sh $(PHONE) $(if $(DEV),dev)

store:
	./store.sh

clean:
	cd sailfish && rm -rf fuyo .moc .obj .rpmbuild tests/.build

