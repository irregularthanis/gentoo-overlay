# `x11-drivers/cachyos-eac-nvidia-bin` (BETA, untested)

> ⚠️ **Beta, not tested.** Nobody has run these modules on Gentoo yet. They are packaged and checked (see [What was verified](#what-was-verified)), but no NVIDIA system has booted them. Expect problems, keep your normal boot entry as the default, and please report results, good or bad, in the [issues](https://github.com/irregularthanis/gentoo-overlay/issues).

NVIDIA kernel modules for the CachyOS EAC kernel, repackaged unmodified from CachyOS's `linux-cachyos-eac-nvidia-open` and `linux-cachyos-eac-nvidia-580xx`. The EAC kernel only loads modules signed when CachyOS built it, so Gentoo's own `nvidia-drivers` modules (built on your machine, unsigned) can't load there. These can. This package is an add-on to the [EAC guide](../../sys-kernel/cachyos-eac-kernel-bin/README.md).

## Contents

- [Choosing the variant](#choosing-the-variant)
- [Install](#install)
- [Validate](#validate)
- [Updates](#updates)
- [What was verified](#what-was-verified)
- [Known limits](#known-limits)

## Choosing the variant

| | `USE=kernel-open` | default (580xx) |
|---|---|---|
| Modules | NVIDIA open kernel modules | NVIDIA proprietary modules, 580 legacy branch |
| GPUs | Turing (RTX 20, GTX 16) and newer; the only choice for Blackwell (RTX 50) | Maxwell (GTX 900) through Ada (RTX 40) |
| Required `nvidia-drivers` (exact) | 620.85.02 | 580.196.11 |
| Installable today | ✅ testing only: accept `~amd64` for that version (see Install) | ✅ |

These are the versions for EAC kernel 7.3.9-1; each kernel release may change them.

Turing and newer can use either. NVIDIA's proprietary modules don't support Blackwell GPUs, so an RTX 50 card needs `USE=kernel-open`.

NVIDIA's userspace libraries must be **exactly** the same version as the kernel module, so the package requires that version of `x11-drivers/nvidia-drivers`. That is also the version your normal kernel uses. `nvidia-drivers` keeps building its own modules for your normal kernel as usual. These modules only go into the EAC kernel's module directory.

The module build must also match the EAC kernel build. CachyOS's generic and x86-64-v3 kernels are signed with different keys, so `USE=x86-64-v3` must be the same on this package and on `sys-kernel/cachyos-eac-kernel-bin`. The dependency enforces this.

## Install

On a new install, do this during the guide's [A1](../../sys-kernel/cachyos-eac-kernel-bin/README.md#a1-install), after its `package.use` lines (the first one replaces the file) and before its `emerge`, so that installs this package with the kernel and the [A3](../../sys-kernel/cachyos-eac-kernel-bin/README.md#a3-test-boot) test boot has a GPU driver. On a system that already has the EAC kernel, do it any time. As root:

```sh
# Same x86-64-v3 setting as the kernel; add kernel-open for the open modules
# (USE=kernel-open also needs: echo '=x11-drivers/nvidia-drivers-620.85.02 ~amd64' >> /etc/portage/package.accept_keywords/cachyos-eac)
echo 'x11-drivers/cachyos-eac-nvidia-bin x86-64-v3' >> /etc/portage/package.use/cachyos-eac

# Tie each EAC kernel version to its NVIDIA modules (see Updates)
echo 'sys-kernel/cachyos-eac-kernel-bin nvidia' >> /etc/portage/package.use/cachyos-eac

# Keep nvidia-drivers on the matching branch (580xx shown)
echo '>=x11-drivers/nvidia-drivers-581' >> /etc/portage/package.mask/cachyos-eac-nvidia
```

On a new install, go on with A1's `emerge`. With the EAC kernel already installed:

```sh
mount /dev/<esp> /boot                      # so the EAC entry gets updated
emerge -avuN sys-kernel/cachyos-eac-kernel-bin   # applies USE=nvidia and pulls in this package
```

The kernel is rebuilt first and says "The EAC boot entry switches to <version> when cachyos-eac-nvidia-bin-<version> is installed." This package follows in the same `emerge`, runs `depmod`, and runs `cachyos-eac sync`, which rebuilds the EAC initramfs. Before setup, both only say how to set up the EAC entry.

Installing this package first and setting `USE=nvidia` afterwards works too, but then the kernel is rebuilt at the same version with this package already installed, and warns that you should reinstall its NVIDIA modules. The build didn't change, so that isn't needed then.

## Validate

Before booting, as root:

```sh
ls /lib/modules/*-cachyos-eac/extramodules/          # nvidia*.ko.zst, 5 files
modprobe -S "$(ls /lib/modules | grep cachyos-eac | sort -V | tail -1)" --show-depends nvidia_drm | tail -3
qlist -Iv x11-drivers/nvidia-drivers                # must be the exact required version
```

Then boot the EAC entry:

```sh
lsmod | grep -E '^nvidia'                            # nvidia, nvidia_modeset, nvidia_drm, nvidia_uvm
cat /sys/module/nvidia/version                       # same version as nvidia-drivers
nvidia-smi                                           # driver and GPU listed
glxinfo -B | grep -E 'vendor|renderer'               # NVIDIA, not llvmpipe or nouveau
cachyos-eac status                                   # all [ OK ]
```

If the modules don't load, `dmesg | grep -iE 'nvidia|module verification|key'` shows why. `module verification failed` or `Key was rejected` means the module and kernel builds don't match (check `USE=x86-64-v3` on both). `API mismatch` means `nvidia-drivers` isn't the exact required version.

## Updates

Each EAC kernel release gets a matching ebuild of this package, with the same version and slot. When CachyOS moves the modules to a newer NVIDIA driver, the required `nvidia-drivers` version changes too. Portage then can't install the new version until Gentoo has that exact driver, which is better than installing a mismatched one. `scripts/bump.py` updates the required versions from CachyOS's repository.

The kernel would still update on its own, and the EAC entry would move to a kernel without NVIDIA modules. These prevent that:

- **`USE=nvidia` on `sys-kernel/cachyos-eac-kernel-bin`** (set in [Install](#install)): each kernel version requires this package at the same version. When it can't be installed, `emerge` stops with an error naming what's missing, and nothing changes. To update the rest of the system meanwhile, mask the new kernel version until the driver arrives:

  ```sh
  echo '>=sys-kernel/cachyos-eac-kernel-bin-<new version>' >> /etc/portage/package.mask/cachyos-eac
  ```

- **A kernel without published modules:** when CachyOS publishes a kernel before its NVIDIA modules, the overlay adds the kernel with `NVIDIA_MODULES=0`. With `USE=nvidia` it stops before building and says CachyOS hasn't published its modules yet; mask it as above, or use `USE=-nvidia` for it if you don't need the NVIDIA driver. The bump that adds this package's ebuild of that version sets `NVIDIA_MODULES=1`.
- **`cachyos-eac sync`** (tools 0.9 and newer) refuses to move the entry from a kernel with NVIDIA modules to one without. It keeps the current kernel and says which package to install. `cachyos-eac status` shows the same as a warning.
- **An older version rebuilt** (a USE change with two versions installed): when the EAC entry already boots a newer installed kernel, it is kept, and the message says how to switch by hand.

**Reinstalling the kernel at the same version** (`emerge --oneshot =sys-kernel/cachyos-eac-kernel-bin-<version>`) doesn't reinstall this package. The kernel then syncs the EAC entry itself and asks you to reinstall this package as well, so the modules match the kernel build. The build can change at the same version, when the overlay switches a release whose x86-64-v3 build CachyOS deleted to the generic one:

```sh
emerge --oneshot =x11-drivers/cachyos-eac-nvidia-bin-<version>
```

The full update procedure is in the guide's [Updating the EAC kernel](../../sys-kernel/cachyos-eac-kernel-bin/README.md#updating-the-eac-kernel).

## What was verified

On 2026-12-03, for EAC kernel 7.3.7-2:

- All four variants (open and 580xx, generic and x86-64-v3) install. The modules are byte-identical to CachyOS's.
- Each module carries a signature from "Build time autogenerated kernel key" with the same serial as the corresponding EAC kernel build's own modules. That is the key the kernel accepts with `module.sig_enforce=1`. The generic and v3 builds use different keys.
- `depmod` finds the modules in `extramodules/`, and `modprobe nvidia_drm` resolves its dependencies (`nvidia`, `nvidia-modeset`, DRM/TTM, ACPI video, WMI).
- Module versions: open 620.85.02, 580xx 580.196.07, matching the `nvidia-utils` versions CachyOS pairs them with.

Not verified: booting on an NVIDIA GPU, display output, Vulkan, games, EAC.

## Known limits

- **`USE=kernel-open` needs a testing driver:** Gentoo's `nvidia-drivers-620.85.02` is keyworded `~amd64` only. Accept it with `echo '=x11-drivers/nvidia-drivers-620.85.02 ~amd64' >> /etc/portage/package.accept_keywords/cachyos-eac`.
- **Removal:** Gentoo never deletes files under `/lib/modules` when removing a package, so this package's removal step deletes its modules from `extramodules/` itself and reruns `depmod`. Once `USE=nvidia` is off and the package is removed, the modules can't load anymore.
- **Firmware:** the open modules need the GSP firmware that `nvidia-drivers` installs for the same version.
- **No DKMS or custom modules:** only these signed modules load in the EAC boot.
- **Hybrid graphics** (laptops with Intel/AMD + NVIDIA) are untested and may need extra setup.
- Pinning `nvidia-drivers` to the branch CachyOS uses affects your normal kernel too.
- **Keywords:** the package is `~amd64` like the rest of the overlay, but still untested; see the warning at the top. Its dependency checks are relaxed in this overlay's CI, because Gentoo may not have the exact `nvidia-drivers` version yet.
