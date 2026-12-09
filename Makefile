# 扶揺 Fuyō's builds. `make` lists the targets.
# PHONE: the Jolla phone's IP or SSH name (as defaultuser), e.g. `make phone-install PHONE=jolla`.
PHONE ?=
SAILFISH = sailfish/build.sh

.PHONY: help test check bench phone phone-install phone-dev phone-dials store clean need-phone

help:
	@echo "make test            the C++ tests and fuzzing, with AddressSanitizer and UBSan (sailfish/tests/run.sh)"
	@echo "make check           all of src/ with strict warnings and GCC's static analyzer (sailfish/tests/check.sh)"
	@echo "make bench           the AdBlock benchmark, with its time budgets (sailfish/tests/run.sh bench)"
	@echo "make phone           Sailfish OS package (sailfish/RPMS/*.aarch64.rpm)"
	@echo "make phone-install   build and install it on PHONE"
	@echo "make phone-dev       a test copy on PHONE (~/fuyo-dev, its own data; run: sh ~/fuyo-dev/dev.sh)"
	@echo "make phone-dials     the desktop's Speed Dial (folders too) to Fuyō on PHONE (DEV=1: the test copy)"
	@echo "make store           one zip per plugin in dist/ (store.kde.org)"
	@echo "make clean           remove the Sailfish build"

test:
	sailfish/tests/run.sh

check:
	sailfish/tests/check.sh

bench:
	sailfish/tests/run.sh bench

phone:
	$(SAILFISH) rpm

phone-install: need-phone
	$(SAILFISH) install $(PHONE)

phone-dev: need-phone
	$(SAILFISH) $(PHONE)

phone-dials: need-phone
	sailfish/dials.sh $(PHONE) $(if $(DEV),dev)

store:
	./store.sh

clean:
	cd sailfish && rm -rf fuyo .moc .obj .rpmbuild RPMS tests/.build

need-phone:
	@[ -n "$(PHONE)" ] || { echo "set PHONE, e.g. make $(MAKECMDGOALS) PHONE=jolla" >&2; exit 1; }
