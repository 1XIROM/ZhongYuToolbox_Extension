"""Capture only the local, unlocked interactive Windows desktop."""
import ctypes
from ctypes import wintypes

from cloudnotes import CloudError


def capture():
    from PIL import ImageGrab

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user.OpenInputDesktop.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = [wintypes.HANDLE]
    user.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                                wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]

    def unlocked():
        handle = user.OpenInputDesktop(0, False, 0x0001)
        if not handle:
            return False
        try:
            name = ctypes.create_unicode_buffer(256)
            needed = wintypes.DWORD()
            return bool(user.GetUserObjectInformationW(handle, 2, name, ctypes.sizeof(name), ctypes.byref(needed))
                        and name.value.casefold() == "default")
        finally:
            user.CloseDesktop(handle)

    if not unlocked():
        raise CloudError("Desktop is locked or no interactive desktop is available")
    image = ImageGrab.grab(all_screens=False).convert("RGB")
    if not unlocked() or image.getbbox() is None:
        raise CloudError("Desktop locked during capture or returned a black image")
    return image
