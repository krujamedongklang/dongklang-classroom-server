import os
import sys
import json
import shutil
import subprocess
import winreg
import tkinter as tk
from tkinter import simpledialog, messagebox

def run_installer():
    # Initialize a hidden Tkinter root for GUI dialogs
    root = tk.Tk()
    root.withdraw()
    
    # Check if running on Windows
    if sys.platform != "win32":
        messagebox.showerror("Error", "สคริปต์นี้สำหรับระบบปฏิบัติการ Windows เท่านั้น")
        return
    
    # 1. Ask the teacher for the Server Address / Domain
    teacher_ip = simpledialog.askstring(
        "ตั้งค่าระบบนักเรียน",
        "กรอกโดเมนเซิร์ฟเวอร์ หรือ IP เครื่องควบคุมของคุณครู:",
        initialvalue="dongklang-classroom-server.onrender.com"
    )
    
    if not teacher_ip:
        messagebox.showwarning("ยกเลิก", "การติดตั้งถูกยกเลิกเนื่องจากไม่ได้กรอกที่อยู่เซิร์ฟเวอร์")
        return
        
    teacher_ip = teacher_ip.strip()
    
    # Auto-detect port (443 for Render cloud / HTTPS domain, 8000 for local IP)
    port = "443" if (".onrender.com" in teacher_ip or not teacher_ip.replace(".", "").isdigit()) else "8000"
    
    try:
        # 2. Install dependencies automatically
        messagebox.showinfo("กำลังติดตั้ง", "ระบบจะเริ่มติดตั้งไลบรารีที่จำเป็นในเครื่องนักเรียน กรุณารอสักครู่ (อาจใช้เวลาประมาณ 10-20 วินาที)...")
        
        dependencies = ["pillow", "mss", "pyautogui", "psutil", "websocket-client"]
        subprocess.check_call([sys.executable, "-m", "pip", "install"] + dependencies)
        
        # 3. Create target directory
        install_dir = r"C:\DK_Classroom"
        os.makedirs(install_dir, exist_ok=True)
        
        # 4. Copy student.py to the target directory
        # Find where student.py is located relative to this installer script
        installer_dir = os.path.dirname(os.path.abspath(__file__))
        source_student = os.path.join(installer_dir, "student.py")
        target_student = os.path.join(install_dir, "student.py")
        
        if not os.path.exists(source_student):
            # Try workspace absolute path fallback
            source_student = r"student.py"
            
        shutil.copy2(source_student, target_student)
        
        # 5. Write config.json
        config_path = os.path.join(install_dir, "config.json")
        config_data = {
            "server_ip": teacher_ip,
            "port": port
        }
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=4, ensure_ascii=False)
            
        # 6. Register inside Windows Registry for Autostart on boot
        # Locate pythonw.exe (Windowless Python launcher)
        python_exe = sys.executable
        pythonw_exe = python_exe.lower().replace("python.exe", "pythonw.exe")
        
        if not os.path.exists(pythonw_exe):
            # Fallback to python.exe if pythonw.exe is not found
            pythonw_exe = python_exe
            
        # Write registry key
        registry_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_path, 0, winreg.KEY_SET_VALUE)
        
        # Command line command to run silently: "pythonw.exe" "C:\DK_Classroom\student.py"
        run_command = f'"{pythonw_exe}" "{target_student}"'
        winreg.SetValueEx(key, "DKClassroomStudent", 0, winreg.REG_SZ, run_command)
        winreg.CloseKey(key)
        
        # 7. Ask if the teacher wants to run it in the background now
        run_now = messagebox.askyesno(
            "ติดตั้งสำเร็จ",
            f"ติดตั้งระบบรันอัตโนมัติเสร็จสมบูรณ์!\n\n"
            f"• ไฟล์โปรแกรมถูกติดตั้งที่: {install_dir}\n"
            f"• ระบบลงทะเบียนสแกนบน Registry สำเร็จ (เริ่มรันเงียบเมื่อเปิดคอมพิวเตอร์ใหม่)\n\n"
            f"คุณต้องการสั่งเริ่มรันระบบเบื้องหลังในเครื่องนักเรียนเครื่องนี้เลยตอนนี้หรือไม่?"
        )
        
        if run_now:
            # Launch client silently without console window
            subprocess.Popen(
                [pythonw_exe, target_student],
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            messagebox.showinfo("ทำงานเรียบร้อย", "ระบบฝั่งนักเรียนกำลังสตรีมหน้าจอเบื้องหลังแล้วขณะนี้!")
            
    except Exception as e:
        messagebox.showerror("เกิดข้อผิดพลาด", f"ไม่สามารถติดตั้งระบบได้สำเร็จ: {e}")

if __name__ == "__main__":
    run_installer()
