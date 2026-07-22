import os
import sys
import winreg
import subprocess

def setup():
    # Path to script
    script_path = os.path.abspath("keep_alive_service.py")
    
    # Path to pythonw.exe
    python_exe = sys.executable
    pythonw_exe = python_exe.lower().replace("python.exe", "pythonw.exe")
    if not os.path.exists(pythonw_exe):
        pythonw_exe = python_exe

    # Command to run silently
    cmd = f'"{pythonw_exe}" "{script_path}"'

    # Register in Windows Startup Registry
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, "DKClassroomKeepAlive", 0, winreg.REG_SZ, cmd)
        winreg.CloseKey(key)
        print("Successfully registered Keep-Alive service in Windows Startup Registry!")
    except Exception as e:
        print(f"Registry registration error: {e}")

    # Launch process in background now
    try:
        subprocess.Popen([pythonw_exe, script_path], creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
        print("Keep-Alive background process started successfully!")
    except Exception as e:
        print(f"Failed to start background process: {e}")

if __name__ == "__main__":
    setup()
