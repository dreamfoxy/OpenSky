"""API keys kept in the operating system's own credential store.

Windows: Credential Manager (pywin32 `win32cred`, in process).
Linux: Secret Service (`libsecret`'s `secret-tool` command, secret on stdin).
macOS: the Keychain (`security`), which the app itself uses too.

The key is stored under the service `OpenSky` and the vendor as its account.
The brain asks here only when the environment has no key for that vendor, and
a value read from here is never written to a file, the record or the screen.
"""

from __future__ import annotations

import shutil
import subprocess
import sys


class KeyStoreError(RuntimeError):
    """The store exists and refused, or the platform has no store at all."""


def _platform(platform: str | None) -> str:
    return sys.platform if platform is None else platform


def label(platform: str | None = None) -> str:
    platform = _platform(platform)
    if platform == "win32":
        return "Windows Credential Manager"
    if platform == "darwin":
        return "the Keychain"
    return "the Secret Service"


def available(platform: str | None = None) -> bool:
    """True when this computer has a credential store this module can use."""
    platform = _platform(platform)
    if platform == "win32":
        try:
            import win32cred  # noqa: F401
        except Exception:
            return False
        return True
    if platform == "darwin":
        return shutil.which("security") is not None
    return shutil.which("secret-tool") is not None


# ---------------------------------------------------------------- Windows
def _win(vendor: str) -> tuple[str, int]:
    import win32cred

    return f"OpenSky:{vendor}", win32cred.CRED_TYPE_GENERIC


def _win_store(vendor: str, secret: str) -> None:
    import pywintypes
    import win32cred

    target, kind = _win(vendor)
    try:
        win32cred.CredWrite(
            {
                "Type": kind,
                "TargetName": target,
                "UserName": vendor,
                "CredentialBlob": secret,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                "Comment": "OpenSky API key",
            }
        )
    except pywintypes.error as exc:
        raise KeyStoreError(f"Windows Credential Manager refused: {exc}") from None


def _win_load(vendor: str) -> str | None:
    import pywintypes
    import win32cred

    target, kind = _win(vendor)
    try:
        cred = win32cred.CredRead(target, kind)
    except pywintypes.error:
        return None
    blob = cred.get("CredentialBlob") if cred else None
    if blob is None:
        return None
    if isinstance(blob, str):
        return blob.rstrip("\x00") or None
    # pywin32 hands the blob back as UTF-16LE bytes.
    try:
        text = blob.decode("utf-16-le")
    except UnicodeDecodeError:
        text = blob.decode("utf-8", "replace")
    return text.rstrip("\x00") or None


def _win_delete(vendor: str) -> bool:
    import pywintypes
    import win32cred

    target, kind = _win(vendor)
    try:
        win32cred.CredDelete(target, kind)
    except pywintypes.error:
        return False
    return True


# ------------------------------------------------------------------ Linux
def _secret_tool(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["secret-tool", *args],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


# ------------------------------------------------------------------- macOS
def _security(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["security", *args],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


# --------------------------------------------------------------- interface
def store(vendor: str, secret: str, platform: str | None = None) -> None:
    """Save one key under the vendor's name. Raises KeyStoreError."""
    platform = _platform(platform)
    vendor = vendor.strip().lower()
    if not vendor or not secret:
        raise KeyStoreError("A vendor name and a key are needed.")
    if platform == "win32":
        _win_store(vendor, secret)
        return
    if platform == "darwin":
        if not shutil.which("security"):
            raise KeyStoreError("macOS's security tool is missing.")
        done = _security("add-generic-password", "-U", "-a", vendor, "-s", "OpenSky", "-w", secret)
    else:
        if not shutil.which("secret-tool"):
            raise KeyStoreError(
                "No Secret Service tool here. Install libsecret-tools (Debian/Ubuntu) so OpenSky can save a key."
            )
        done = _secret_tool(
            "store", "--label", f"OpenSky: {vendor}", "service", "OpenSky", "account", vendor, stdin=secret
        )
    if done.returncode != 0:
        raise KeyStoreError((done.stderr or "the credential store refused").strip())


def load(vendor: str, platform: str | None = None) -> str | None:
    """The saved key for this vendor, or None when there is none (or no store)."""
    platform = _platform(platform)
    vendor = vendor.strip().lower()
    try:
        if platform == "win32":
            return _win_load(vendor)
        if platform == "darwin":
            if not shutil.which("security"):
                return None
            done = _security("find-generic-password", "-a", vendor, "-s", "OpenSky", "-w")
        else:
            if not shutil.which("secret-tool"):
                return None
            done = _secret_tool("lookup", "service", "OpenSky", "account", vendor)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    value = done.stdout.strip()
    return value or None


def delete(vendor: str, platform: str | None = None) -> bool:
    """Forget one saved key. False when there was none or no store."""
    platform = _platform(platform)
    vendor = vendor.strip().lower()
    try:
        if platform == "win32":
            return _win_delete(vendor)
        if platform == "darwin":
            if not shutil.which("security"):
                return False
            done = _security("delete-generic-password", "-a", vendor, "-s", "OpenSky")
        else:
            if not shutil.which("secret-tool"):
                return False
            done = _secret_tool("clear", "service", "OpenSky", "account", vendor)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0
