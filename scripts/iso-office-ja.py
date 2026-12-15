"""Build-time APT installation for the normal and live Lubuntu layers."""
import filecmp
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile

PACKAGE = "libreoffice-l10n-ja"
COMPONENTS = ("libreoffice-core", "libreoffice-common", "libreoffice-writer")
VERSION = "4:26.2.5.2-0ubuntu0.26.04.1"
# Phase 8 authenticated this digest through Ubuntu's signed resolute-updates index.
DIGEST = "45c8070c2a97b23b5bcdbfa0d09575025a91600aba622c3a4583f39bda1a3e9a"
ARCHIVE = f"{PACKAGE}_{VERSION.split(':')[1]}_all.deb"
URL = f"https://snapshot.ubuntu.com/ubuntu/20260827T000000Z/pool/main/libr/libreoffice/{ARCHIVE}"


def installed(package):
    result = subprocess.run(
        ["dpkg-query", "-W", "-f=${db:Status-Status} ${Version}", package],
        capture_output=True, text=True, check=False,
    )
    if result.returncode == 0 and result.stdout.startswith("installed "):
        return result.stdout.split()[1]
    return None


def install():
    archive = Path("/var/cache/apt/archives") / ARCHIVE
    if not archive.exists():
        subprocess.run(["/usr/lib/apt/apt-helper", "download-file", URL, str(archive),
                        f"SHA256:{DIGEST}"], check=True)
    if archive.stat().st_size != 837_694 or hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError(f"Unexpected SHA-256 for {archive}")
    # APT also blocks local file acquisition with --no-download. Only the verified
    # local deb is a source for this transaction (the Phase 8 offline procedure).
    # APT_CONFIG also reaches apt-extracttemplates, which otherwise builds caches
    # from the image's full index even when the parent apt-get has local options.
    with NamedTemporaryFile(mode="w", dir="/tmp") as config:
        config.write('Dir::Etc::SourceList "/dev/null";\nDir::Etc::SourceParts "/dev/null";\n'
                     'Dir::Cache::pkgcache "";\nDir::Cache::srcpkgcache "";\nDPkg::Use-Pty "false";\n')
        config.flush()
        env = dict(os.environ, APT_CONFIG=config.name)
        apt = ["apt-get", "--no-install-recommends", "--no-remove"]
        plan = subprocess.check_output([*apt, "-s", "install", str(archive)], text=True, env=env)
        changes = [line.split()[1] for line in plan.splitlines() if line.startswith("Inst ")]
        if changes != [PACKAGE]:
            raise ValueError(f"Unexpected APT transaction:\n{plan}")
        subprocess.run([*apt, "-y", "install", str(archive)], check=True, env=env)


def configure(layer):
    if layer == "minimal":
        for package in (*COMPONENTS, PACKAGE):
            if installed(package):
                raise ValueError(f"Unexpected {package} in minimal")
        return
    if layer not in ("minimal.standard", "minimal.standard.live"):
        raise ValueError(f"Unknown layer {layer}")
    for component in COMPONENTS:
        version = installed(component)
        if version != VERSION:
            raise ValueError(f"{component}: expected {VERSION}, found {version}")
    if installed(PACKAGE) is None:
        install()
    if installed(PACKAGE) != VERSION:
        raise ValueError(f"{PACKAGE}: expected {VERSION}")


def inherit(upper, standard, names):
    """Drop identical regular payload copies after unmount; keep the live dpkg database."""
    for name in names:
        relative = Path(name.lstrip("/"))
        if not relative.parts or ".." in relative.parts:
            continue
        top, lower = upper / relative, standard / relative
        if top.is_symlink() or lower.is_symlink() or not (top.is_file() and lower.is_file()):
            continue
        a, b = top.stat(), lower.stat()
        if (stat.S_IMODE(a.st_mode), a.st_uid, a.st_gid) != (stat.S_IMODE(b.st_mode), b.st_uid, b.st_gid):
            continue
        if hasattr(os, "listxattr") and (os.listxattr(top) or os.listxattr(lower)):
            continue
        if filecmp.cmp(top, lower, shallow=False):
            top.unlink()


if __name__ == "__main__":
    if sys.argv[1] == "inherit":
        inherit(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]).read_text().splitlines())
    else:
        os.environ.update(LC_ALL="C", DEBIAN_FRONTEND="noninteractive")
        configure(sys.argv[1])
