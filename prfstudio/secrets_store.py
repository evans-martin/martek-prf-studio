"""Martek PRF Studio v1.5.2 - passwords go to Windows Credential Manager (via keyring).
If keyring is unavailable the secret simply is not remembered."""
from .version import APP_NAME

_mem: dict = {}


def get(name: str) -> str:
    try:
        import keyring
        v = keyring.get_password(APP_NAME, name)
        if v is not None:
            return v
    except Exception:
        pass
    return _mem.get(name, "")


def put(name: str, value: str, remember: bool) -> None:
    _mem[name] = value
    if not remember:
        delete(name, keep_memory=True)
        return
    try:
        import keyring
        keyring.set_password(APP_NAME, name, value)
    except Exception:
        pass


def delete(name: str, keep_memory: bool = False) -> None:
    if not keep_memory:
        _mem.pop(name, None)
    try:
        import keyring
        keyring.delete_password(APP_NAME, name)
    except Exception:
        pass


def store_name() -> str:
    """Human name of the system password store on this OS."""
    import sys
    if sys.platform.startswith("win"):
        return "Windows Credential Manager"
    if sys.platform == "darwin":
        return "macOS Keychain"
    return "system keyring (Secret Service / KWallet)"
