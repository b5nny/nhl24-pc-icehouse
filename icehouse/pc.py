"""The "This PC" card: graphics card, its memory, RAM and the screen. Read from Windows; nothing leaves this PC."""
import os
import shutil

GB = 1024 ** 3
VIDEO = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
STAND_INS = ("microsoft", "virtual", "remote", "parsec")


def cards():
    """[(name, video memory in bytes)] of the graphics cards, the one with the most memory first."""
    import winreg
    out = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, VIDEO) as cls:
        for i in range(100):
            try:
                with winreg.OpenKey(cls, f"{i:04d}") as k:
                    name = str(winreg.QueryValueEx(k, "DriverDesc")[0])
                    try:
                        size = int(winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0])
                    except (OSError, TypeError, ValueError):
                        size = 0
            except OSError:
                continue
            if not any(w in name.lower() for w in STAND_INS):
                out[name] = max(size, out.get(name, 0))
    return sorted(out.items(), key=lambda c: -c[1])


def driver_version():
    """The version of the graphics driver of the first card, e.g. "32.0.15.6094"; None when Windows does not say."""
    if os.name != "nt":
        return None
    import winreg
    try:
        first = cards()[0][0]
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, VIDEO) as cls:
            for i in range(100):
                try:
                    with winreg.OpenKey(cls, f"{i:04d}") as k:
                        if str(winreg.QueryValueEx(k, "DriverDesc")[0]) == first:
                            return str(winreg.QueryValueEx(k, "DriverVersion")[0])
                except OSError:
                    continue
    except (OSError, IndexError):
        pass
    return None


def ram():
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
            "total", "free", "page", "page_free", "virtual", "virtual_free", "extended")]
    s = Status(length=ctypes.sizeof(Status))
    return s.total if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else 0


def refresh():
    """The main screen's refresh rate in Hz, or None."""
    import ctypes
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    user.GetDC.restype, user.GetDC.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    user.ReleaseDC.argtypes, gdi.GetDeviceCaps.argtypes = [ctypes.c_void_p, ctypes.c_void_p], [ctypes.c_void_p, ctypes.c_int]
    dc = user.GetDC(None)
    try:
        hz = gdi.GetDeviceCaps(dc, 116)          # VREFRESH; 0 and 1 mean "the hardware's default"
    finally:
        user.ReleaseDC(None, dc)
    return hz if hz > 1 else None


def read():
    """{"gpu", "vram", "ram"} in whole GB; a part that Windows doesn't tell is None."""
    out = {"gpu": None, "gpu_name": None, "vram": None, "ram": None, "hz": None}
    if os.name != "nt":
        return out
    try:
        name, size = cards()[0]
        out["gpu_name"] = name
        out["gpu"] = name.replace("NVIDIA ", "")
        out["vram"] = round(size / GB) or None
    except (OSError, IndexError):
        pass
    try:
        out["ram"] = round(ram() / GB) or None
        out["hz"] = refresh()
    except (OSError, AttributeError):
        pass
    return out


def free_gb(folder):
    """Free space on the drive of this folder (or of its nearest parent that exists)."""
    folder = os.path.abspath(folder)
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    try:
        return shutil.disk_usage(folder).free // GB
    except OSError:
        return None
