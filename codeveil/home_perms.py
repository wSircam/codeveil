"""Permissions of CODEVEIL_HOME.

Chats (real user code), maps, logs and saved keys live in CODEVEIL_HOME,
so the folder should be readable only by its owner.

- A home that codeveil creates is restricted at once: mode 0o700 on POSIX;
  on Windows a protected DACL that grants full control only to the current
  user and SYSTEM, inherited by every child (no ACE inherited from the
  parent folder survives).
- A folder the user chose and that already exists is never changed:
  `loose_permissions` only says whether other accounts can read it, so the
  UI can warn (POSIX: any group/other bit; Windows: an ACE that grants read
  to Everyone, Authenticated Users or Users).

Standard library only (ctypes on Windows); SIDs are used, so the check does
not depend on the system language.
"""

from __future__ import annotations

import os
import sys

IS_WINDOWS = sys.platform == "win32"

# Well-known SIDs.
SID_SYSTEM = "S-1-5-18"
SID_EVERYONE = "S-1-1-0"
SID_AUTHENTICATED_USERS = "S-1-5-11"
SID_USERS = "S-1-5-32-545"
BROAD_SIDS = (SID_EVERYONE, SID_AUTHENTICATED_USERS, SID_USERS)


def ensure_home(home) -> bool:
    """Creates CODEVEIL_HOME when it is missing and restricts it to the
    current user. True when this call created it. An existing folder is
    left untouched. OSError when the folder cannot be created; a failure to
    restrict a folder just created is also raised (better than leaving a
    readable home behind silently)."""
    path = os.path.abspath(os.path.expanduser(str(home)))
    if os.path.isdir(path):
        return False
    os.makedirs(path, mode=0o700, exist_ok=True)
    restrict_to_owner(path)
    return True


def restrict_to_owner(path) -> None:
    """Makes the folder readable only by its owner (POSIX 0o700; Windows a
    protected DACL with the current user and SYSTEM, full control,
    inherited by files and subfolders)."""
    if IS_WINDOWS:
        _win_restrict(str(path))
    else:
        os.chmod(path, 0o700)


def loose_permissions(path) -> bool:
    """True when accounts other than the owner can read the folder. False
    when it is private, missing or cannot be inspected."""
    try:
        if IS_WINDOWS:
            return _win_loose(str(path))
        return bool(os.stat(path).st_mode & 0o077)
    except (OSError, TypeError, ValueError):
        return False


# -- Windows (ctypes) ----------------------------------------------------------

SE_FILE_OBJECT = 1
DACL_SECURITY_INFORMATION = 0x4
PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
ACL_REVISION = 2
OBJECT_INHERIT_ACE = 0x1
CONTAINER_INHERIT_ACE = 0x2
ACCESS_ALLOWED_ACE_TYPE = 0x0
FILE_ALL_ACCESS = 0x1F01FF
FILE_READ_DATA = 0x1
GENERIC_ALL = 0x10000000
GENERIC_READ = 0x80000000
READ_BITS = FILE_READ_DATA | GENERIC_ALL | GENERIC_READ
TOKEN_QUERY = 0x8
TOKEN_USER_CLASS = 1


def _api():
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    PSID = ctypes.c_void_p
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                          ctypes.POINTER(wintypes.HANDLE)]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                             wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(PSID)]
    advapi32.ConvertStringSidToSidW.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [PSID, ctypes.POINTER(wintypes.LPWSTR)]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi32.GetLengthSid.argtypes = [PSID]
    advapi32.GetLengthSid.restype = wintypes.DWORD
    advapi32.EqualSid.argtypes = [PSID, PSID]
    advapi32.EqualSid.restype = wintypes.BOOL
    advapi32.InitializeAcl.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
    advapi32.InitializeAcl.restype = wintypes.BOOL
    advapi32.AddAccessAllowedAceEx.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                               wintypes.DWORD, PSID]
    advapi32.AddAccessAllowedAceEx.restype = wintypes.BOOL
    advapi32.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetAce.restype = wintypes.BOOL
    advapi32.SetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD,
                                               PSID, PSID, ctypes.c_void_p, ctypes.c_void_p]
    advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
        ctypes.POINTER(PSID), ctypes.POINTER(PSID), ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.GetSecurityDescriptorControl.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(wintypes.DWORD)]
    advapi32.GetSecurityDescriptorControl.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return ctypes, wintypes, advapi32, kernel32


def _win_error(ctypes, code=None):
    code = ctypes.get_last_error() if code is None else code
    return OSError(code, ctypes.FormatError(code))


class _Sid:
    """A SID from its string form, freed on close."""

    def __init__(self, api, text):
        ctypes, _, advapi32, _ = api
        self._api = api
        self.ptr = ctypes.c_void_p()
        if not advapi32.ConvertStringSidToSidW(text, ctypes.byref(self.ptr)):
            raise _win_error(ctypes)

    def close(self):
        if self.ptr:
            self._api[3].LocalFree(self.ptr)
            self.ptr = None


def _current_user_sid(api) -> str:
    """String SID of the user that runs this process."""
    ctypes, wintypes, advapi32, kernel32 = api
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY,
                                     ctypes.byref(token)):
        raise _win_error(ctypes)
    try:
        needed = wintypes.DWORD()
        advapi32.GetTokenInformation(token, TOKEN_USER_CLASS, None, 0, ctypes.byref(needed))
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, TOKEN_USER_CLASS, buffer, needed,
                                            ctypes.byref(needed)):
            raise _win_error(ctypes)
        # TOKEN_USER starts with SID_AND_ATTRIBUTES, whose first field is the PSID.
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        return _sid_text(api, sid)
    finally:
        kernel32.CloseHandle(token)


def _sid_text(api, sid) -> str:
    ctypes, wintypes, advapi32, kernel32 = api
    text = wintypes.LPWSTR()
    if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise _win_error(ctypes)
    try:
        return text.value
    finally:
        kernel32.LocalFree(text)


def _win_restrict(path: str) -> None:
    api = _api()
    ctypes, _, advapi32, _ = api
    sids = [_Sid(api, _current_user_sid(api)), _Sid(api, SID_SYSTEM)]
    try:
        # ACL header (8) + per ACE: header and mask (8) + the SID.
        size = 8 + sum(8 + advapi32.GetLengthSid(sid.ptr) for sid in sids)
        size = (size + 3) & ~3
        acl = ctypes.create_string_buffer(size)
        if not advapi32.InitializeAcl(acl, size, ACL_REVISION):
            raise _win_error(ctypes)
        for sid in sids:
            if not advapi32.AddAccessAllowedAceEx(
                    acl, ACL_REVISION, OBJECT_INHERIT_ACE | CONTAINER_INHERIT_ACE,
                    FILE_ALL_ACCESS, sid.ptr):
                raise _win_error(ctypes)
        result = advapi32.SetNamedSecurityInfoW(
            path, SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None)
        if result != 0:
            raise _win_error(ctypes, result)
    finally:
        for sid in sids:
            sid.close()


def win_dacl(path: str):
    """(protected, entries) of a folder's DACL, entries being
    (ace_type, ace_flags, mask, sid string). entries is None for a NULL DACL
    (everyone has full access). Windows only; used by the loose check and
    the tests."""
    api = _api()
    ctypes, wintypes, advapi32, kernel32 = api
    dacl = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    result = advapi32.GetNamedSecurityInfoW(
        path, SE_FILE_OBJECT, DACL_SECURITY_INFORMATION, None, None,
        ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if result != 0:
        raise _win_error(ctypes, result)
    try:
        control = wintypes.WORD()
        revision = wintypes.DWORD()
        advapi32.GetSecurityDescriptorControl(descriptor, ctypes.byref(control),
                                              ctypes.byref(revision))
        protected = bool(control.value & 0x1000)  # SE_DACL_PROTECTED
        if not dacl.value:
            return protected, None
        # ACL: BYTE revision, BYTE sbz1, WORD size, WORD ace count, WORD sbz2.
        count = ctypes.cast(dacl, ctypes.POINTER(ctypes.c_uint16))[2]
        entries = []
        for index in range(count):
            ace = ctypes.c_void_p()
            if not advapi32.GetAce(dacl, index, ctypes.byref(ace)):
                raise _win_error(ctypes)
            raw = ctypes.cast(ace, ctypes.POINTER(ctypes.c_ubyte))
            ace_type, ace_flags = raw[0], raw[1]
            if ace_type not in (0, 1):  # allowed / denied ACEs carry mask + SID
                entries.append((ace_type, ace_flags, 0, ""))
                continue
            mask = ctypes.cast(ace.value + 4, ctypes.POINTER(ctypes.c_uint32))[0]
            sid = _sid_text(api, ctypes.c_void_p(ace.value + 8))
            entries.append((ace_type, ace_flags, mask, sid))
        return protected, entries
    finally:
        kernel32.LocalFree(descriptor)


def _win_loose(path: str) -> bool:
    if not os.path.exists(path):
        return False
    _, entries = win_dacl(path)
    if entries is None:
        return True
    return any(
        ace_type == ACCESS_ALLOWED_ACE_TYPE and mask & READ_BITS and sid in BROAD_SIDS
        for ace_type, _, mask, sid in entries)
