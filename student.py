import os
import sys
import json
import time
import base64
import socket
import threading
import argparse
import urllib.request
import urllib.parse
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox
from io import BytesIO
from PIL import Image, ImageTk
import mss
import pyautogui
import psutil
import websocket

# Disable pyautogui fail-safe to prevent students from breaking remote control easily
pyautogui.FAILSAFE = False

class StudentClient:
    def __init__(self, server_host, server_port, name):
        self.server_host = server_host
        self.server_port = server_port
        self.name = name
        # Automatically switch to secure protocols if using port 443 (e.g. Render Cloud)
        if str(server_port) == "443":
            self.server_url = f"https://{server_host}"
            self.ws_url = f"wss://{server_host}/ws/student/{name}"
        else:
            self.server_url = f"http://{server_host}:{server_port}"
            self.ws_url = f"ws://{server_host}:{server_port}/ws/student/{name}"
        
        self.ws = None
        self.is_connected = False
        self.locked = False
        self.banned_apps = []
        self.broadcasting = False
        
        # UI Commands Queue (run on main Tkinter thread)
        self.ui_queue = []
        
        # Tkinter references
        self.root = None
        self.lock_window = None
        self.broadcast_window = None
        self.broadcast_canvas = None
        
        # Screen size cache
        self.screen_width, self.screen_height = pyautogui.size()
        
    def start(self):
        # Start background WebSocket worker thread
        self.network_thread = threading.Thread(target=self.network_loop, daemon=True)
        self.network_thread.start()
        
        # Start application and web limiting thread
        self.limit_thread = threading.Thread(target=self.limiter_loop, daemon=True)
        self.limit_thread.start()
        
        # Start the Tkinter main loop (must be on the main thread)
        self.run_ui()

    # Network loop with Auto-reconnect
    def network_loop(self):
        while True:
            try:
                print(f"Connecting to teacher server at {self.ws_url}...")
                self.ws = websocket.WebSocketApp(
                    self.ws_url,
                    on_open=self.on_ws_open,
                    on_message=self.on_ws_message,
                    on_error=self.on_ws_error,
                    on_close=self.on_ws_close
                )
                self.ws.run_forever()
            except Exception as e:
                print(f"WS execution error: {e}")
            
            self.is_connected = False
            print("Disconnected. Retrying connection in 5 seconds...")
            time.sleep(5)

    def on_ws_open(self, ws):
        print("Connected to Teacher Server successfully!")
        self.is_connected = True
        # Start screen sharing thread
        self.screen_thread = threading.Thread(target=self.screen_stream_loop, daemon=True)
        self.screen_thread.start()

    def on_ws_message(self, ws, message_str):
        try:
            msg = json.loads(message_str)
            msg_type = msg.get("type")
            
            if msg_type == "lock":
                self.locked = True
                lock_msg = msg.get("message", "หน้าจอถูกล็อกโดยคุณครู")
                self.queue_ui_command("lock", lock_msg)
                
            elif msg_type == "unlock":
                self.locked = False
                self.queue_ui_command("unlock")
                
            elif msg_type == "limit_apps":
                self.banned_apps = msg.get("apps", [])
                print(f"Updated banned apps: {self.banned_apps}")
                
            elif msg_type == "download_file":
                url = msg.get("url")
                filename = msg.get("filename")
                is_link = msg.get("is_link", False)
                
                # Resolve full URL relative to server host
                full_url = url if url.startswith("http") else f"{self.server_url}{url}"
                
                if is_link:
                    # Open browser
                    webbrowser.open(full_url)
                else:
                    # Handle download in separate thread to prevent WS blocking
                    threading.Thread(target=self.download_file_job, args=(full_url, filename), daemon=True).start()
                    
            elif msg_type == "start_broadcast":
                self.broadcasting = True
                self.queue_ui_command("start_broadcast")
                
            elif msg_type == "stop_broadcast":
                self.broadcasting = False
                self.queue_ui_command("stop_broadcast")
                
            elif msg_type == "broadcast_frame":
                if self.broadcasting:
                    self.queue_ui_command("broadcast_frame", msg.get("image"))
                    
            elif msg_type == "remote_control":
                action = msg.get("action", {})
                self.execute_remote_action(action)
                
            elif msg_type == "collect_request":
                # Teacher requests file submission
                self.queue_ui_command("collect")
                
        except Exception as e:
            print(f"Error handling message: {e}")

    def on_ws_error(self, ws, error):
        print(f"WS Error: {error}")

    def on_ws_close(self, ws, close_status_code, close_msg):
        print("WS Connection closed")
        self.is_connected = False
        # Remove lock UI if disconnected
        self.queue_ui_command("unlock")
        self.queue_ui_command("stop_broadcast")

    # Screen Capture and Streaming (mss + Pillow)
    def screen_stream_loop(self):
        with mss.mss() as sct:
            # Capture primary monitor
            monitor = sct.monitors[1]
            
            while self.is_connected:
                start_time = time.time()
                try:
                    # Capture screen
                    try:
                        sct_img = sct.grab(monitor)
                        # Convert to PIL Image
                        img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
                        
                        # Resize to compress size for network bandwidth
                        # Target width is 960px, maintaining aspect ratio
                        target_width = 960
                        target_height = int((target_width / img.width) * img.height)
                        img = img.resize((target_width, target_height), Image.Resampling.LANCZOS)
                    except Exception as sct_err:
                        # Fallback for headless environments or graphics errors
                        from PIL import ImageDraw
                        target_width = 960
                        target_height = 540
                        img = Image.new("RGB", (target_width, target_height), color="#0f172a")
                        draw = ImageDraw.Draw(img)
                        # Draw desktop mockup
                        draw.rectangle([20, 20, 940, 520], outline="#1e293b", width=2)
                        # Taskbar mockup
                        draw.rectangle([20, 480, 940, 520], fill="#1e293b")
                        draw.text((40, 492), "Start", fill="#38bdf8")
                        draw.text((860, 492), time.strftime("%H:%M:%S"), fill="#94a3b8")
                        # Background graphics
                        draw.ellipse([300, 100, 660, 460], outline="#1e293b", width=3)
                        draw.text((380, 220), f"Student Name: {self.name}", fill="#e2e8f0")
                        draw.text((380, 250), f"Server: {self.server_host}:{self.server_port}", fill="#94a3b8")
                        active_win = self.get_active_window_title()
                        draw.text((380, 280), f"Active Window: {active_win}", fill="#38bdf8")
                        draw.text((380, 310), "Status: Running", fill="#10b981")
                        
                        if self.locked:
                            draw.rectangle([280, 150, 680, 350], fill="#ef4444", outline="#ffffff", width=2)
                            draw.text((430, 230), "LOCKED BY TEACHER", fill="#ffffff")
                            draw.text((330, 270), "Please pay attention to the teacher.", fill="#ffffff")
                    
                    # Compress to JPEG in memory
                    buffer = BytesIO()
                    img.save(buffer, format="JPEG", quality=55)
                    jpeg_bytes = buffer.getvalue()
                    
                    # Encode to base64
                    base64_str = base64.b64encode(jpeg_bytes).decode('utf-8')
                    
                    # Get active window title
                    active_window = self.get_active_window_title()
                    
                    # Send frame
                    self.ws.send(json.dumps({
                        "type": "screen_frame",
                        "image": base64_str,
                        "window": active_window
                    }))
                    
                except Exception as e:
                    print(f"Error in screen capture loop: {e}")
                    
                # Regulate stream rate to ~4-5 FPS
                elapsed = time.time() - start_time
                wait_time = max(0.2 - elapsed, 0.05)
                time.sleep(wait_time)

    # Active Window Title Discovery (using ctypes)
    def get_active_window_title(self):
        if sys.platform != 'win32':
            return "Non-Windows Platform"
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buffer = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buffer, length + 1)
                return buffer.value
            return "Desktop / Empty"
        except Exception:
            return "Unknown"

    # Application & Website Limiter Loop
    def limiter_loop(self):
        while True:
            time.sleep(1.0) # Check every 1 second
            if not self.banned_apps:
                continue
                
            try:
                # 1. Block active window based on title keywords (Web Limiting)
                import ctypes
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    ctypes.windll.user32.GetWindowTextW(hwnd, buffer, length + 1)
                    title = buffer.value.lower()
                    
                    # Check if title contains any banned keywords
                    for keyword in self.banned_apps:
                        if keyword in title:
                            print(f"Limiter: Blocked window detected '{title}' containing keyword '{keyword}'")
                            # Close the window by sending WM_CLOSE (0x0010) message
                            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
                            
                # 2. Block processes by name (App Limiting)
                for proc in psutil.process_iter(['pid', 'name']):
                    try:
                        pname = proc.info['name'].lower()
                        for keyword in self.banned_apps:
                            # Matches exact filename or substring (e.g., roblox, garena, lol)
                            # Skip closing system processes
                            if keyword in pname and not any(sys_proc in pname for sys_proc in ["system", "svchost", "explorer"]):
                                print(f"Limiter: Terminated restricted process {pname} (PID: {proc.info['pid']})")
                                proc.terminate()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue
            except Exception as e:
                print(f"Error in limiter loop: {e}")

    # File Download Worker
    def download_file_job(self, url, filename):
        try:
            # Create DK_Classroom folder on Desktop
            desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
            download_dir = os.path.join(desktop_path, "DK_Classroom", "Received_Files")
            os.makedirs(download_dir, exist_ok=True)
            
            filepath = os.path.join(download_dir, filename)
            
            print(f"Downloading file from {url} to {filepath}...")
            urllib.request.urlretrieve(url, filepath)
            
            print(f"File downloaded successfully: {filename}")
            
            # Open folder automatically
            os.startfile(download_dir)
            
            # Send success status back to teacher
            if self.ws and self.is_connected:
                self.ws.send(json.dumps({
                    "type": "file_download_status",
                    "status": "success",
                    "filename": filename
                }))
        except Exception as e:
            print(f"Error downloading file: {e}")
            if self.ws and self.is_connected:
                self.ws.send(json.dumps({
                    "type": "file_download_status",
                    "status": "failed",
                    "filename": filename
                }))

    # Multipart file submit via standard urllib
    def submit_file_to_server(self, filepath):
        if not os.path.exists(filepath):
            return
        
        filename = os.path.basename(filepath)
        print(f"Submitting file {filename} to server...")
        
        # Read file bytes
        with open(filepath, "rb") as f:
            file_bytes = f.read()
            
        boundary = '----DKClassroomBoundary' + str(time.time())
        parts = []
        
        # Add form fields
        parts.append(f'--{boundary}')
        parts.append(f'Content-Disposition: form-data; name="student_name"')
        parts.append('')
        parts.append(self.name)
        
        parts.append(f'--{boundary}')
        parts.append(f'Content-Disposition: form-data; name="filename"')
        parts.append('')
        parts.append(filename)
        
        # Add file content
        parts.append(f'--{boundary}')
        parts.append(f'Content-Disposition: form-data; name="file"; filename="{filename}"')
        parts.append('Content-Type: application/octet-stream')
        parts.append('')
        
        # Combine everything
        body = b'\r\n'.join(
            [p.encode('utf-8') if isinstance(p, str) else p for p in parts]
        ) + b'\r\n' + file_bytes + b'\r\n' + f'--{boundary}--'.encode('utf-8') + b'\r\n'
        
        headers = {
            'Content-Type': f'multipart/form-data; boundary={boundary}',
            'Content-Length': str(len(body))
        }
        
        try:
            req = urllib.request.Request(
                f"{self.server_url}/api/collect-file",
                data=body,
                headers=headers,
                method='POST'
            )
            with urllib.request.urlopen(req) as res:
                response = res.read().decode('utf-8')
                print("Submission result:", response)
                
                # Show success modal
                self.root.after(0, lambda: messagebox.showinfo("ส่งงานสำเร็จ", f"ส่งไฟล์งาน '{filename}' ให้คุณครูเรียบร้อยแล้ว"))
        except Exception as e:
            print(f"Error submitting file: {e}")
            self.root.after(0, lambda: messagebox.showerror("ส่งงานล้มเหลว", f"เกิดข้อผิดพลาดในการเชื่อมต่อเซิร์ฟเวอร์: {e}"))

    # Remote Input Executor
    def execute_remote_action(self, action):
        action_type = action.get("type")
        
        # Helper to convert coordinates
        def get_coords():
            rx = action.get("x", 0.0)
            ry = action.get("y", 0.0)
            return int(rx * self.screen_width), int(ry * self.screen_height)
            
        try:
            if action_type == "mousemove":
                tx, ty = get_coords()
                pyautogui.moveTo(tx, ty)
                
            elif action_type == "mousedown":
                tx, ty = get_coords()
                button = action.get("button", "left")
                pyautogui.mouseDown(tx, ty, button=button)
                
            elif action_type == "mouseup":
                tx, ty = get_coords()
                button = action.get("button", "left")
                pyautogui.mouseUp(tx, ty, button=button)
                
            elif action_type == "scroll":
                clicks = action.get("clicks", 1)
                pyautogui.scroll(clicks * 120)
                
            elif action_type == "keypress":
                raw_key = action.get("key")
                # Map browser key name to PyAutoGUI names
                key_map = {
                    "Enter": "enter",
                    "Backspace": "backspace",
                    " ": "space",
                    "ArrowUp": "up",
                    "ArrowDown": "down",
                    "ArrowLeft": "left",
                    "ArrowRight": "right",
                    "Escape": "escape",
                    "Tab": "tab",
                    "Delete": "delete"
                }
                
                mapped_key = key_map.get(raw_key, raw_key.lower())
                try:
                    pyautogui.press(mapped_key)
                except Exception as press_err:
                    print(f"Failed to press mapped key '{mapped_key}': {press_err}")
                    # Try raw character typing as fallback
                    if len(raw_key) == 1:
                        pyautogui.write(raw_key)
                        
        except Exception as e:
            print(f"Error executing remote control action: {e}")

    # UI Commands Manager (Tkinter Thread Safety Handler)
    def queue_ui_command(self, cmd, arg=None):
        self.ui_queue.append((cmd, arg))

    def check_ui_queue(self):
        while self.ui_queue:
            cmd, arg = self.ui_queue.pop(0)
            
            if cmd == "lock":
                self.show_lock_ui(arg)
            elif cmd == "unlock":
                self.hide_lock_ui()
            elif cmd == "start_broadcast":
                self.show_broadcast_ui()
            elif cmd == "stop_broadcast":
                self.hide_broadcast_ui()
            elif cmd == "broadcast_frame":
                self.update_broadcast_frame(arg)
            elif cmd == "collect":
                self.show_collect_dialog()
                
        # Poll queue every 100ms
        self.root.after(100, self.check_ui_queue)

    # Tkinter UI Initialization
    def run_ui(self):
        self.root = tk.Tk()
        self.root.withdraw() # Hide root window, we only use Toplevel popups
        
        # Start queue poller
        self.root.after(100, self.check_ui_queue)
        
        # Run event loop
        self.root.mainloop()

    # Screen Lock UI (Tkinter Full-screen overlay)
    def show_lock_ui(self, message):
        if self.lock_window and tk.Toplevel.winfo_exists(self.lock_window):
            # Update message if window already open
            self.lock_label.config(text=message)
            return
            
        self.lock_window = tk.Toplevel(self.root)
        self.lock_window.configure(bg="#0f172a")
        
        # Make borderless and fullscreen
        self.lock_window.overrideredirect(True)
        self.lock_window.geometry(f"{self.screen_width}x{self.screen_height}+0+0")
        
        # Force Always-on-top and grab inputs
        self.lock_window.attributes("-topmost", True)
        self.lock_window.grab_set()
        
        # Prevent window closing by protocol
        self.lock_window.protocol("WM_DELETE_WINDOW", lambda: None)
        self.lock_window.bind("<Alt-F4>", lambda e: "break")
        
        # Testing bypass: Ctrl+Shift+U to unlock locally, Ctrl+Shift+Q to terminate agent
        self.lock_window.bind("<Control-Shift-U>", lambda e: self.hide_lock_ui())
        self.lock_window.bind("<Control-Shift-Q>", lambda e: self.root.quit())
        
        # Hide mouse cursor inside lock screen
        self.lock_window.config(cursor="none")
        
        # Keep focus forced
        def force_focus():
            if self.locked and self.lock_window and tk.Toplevel.winfo_exists(self.lock_window):
                self.lock_window.focus_force()
                self.lock_window.attributes("-topmost", True)
                self.lock_window.after(200, force_focus)
        
        force_focus()
        
        # Lock Screen Content (Glassmorphism layout simulation)
        main_frame = tk.Frame(self.lock_window, bg="#1e293b", bd=2, relief="ridge")
        main_frame.place(relx=0.5, rely=0.5, anchor="center", width=600, height=400)
        
        lock_icon = tk.Label(main_frame, text="🔒", font=("Segoe UI Emoji", 60), bg="#1e293b", fg="#ef4444")
        lock_icon.pack(pady=(40, 20))
        
        title_label = tk.Label(main_frame, text="หน้าจอถูกล็อกชั่วคราว", font=("Sarabun", 20, "bold"), bg="#1e293b", fg="#f8fafc")
        title_label.pack(pady=5)
        
        self.lock_label = tk.Label(main_frame, text=message, font=("Sarabun", 12), bg="#1e293b", fg="#94a3b8", wrap=500)
        self.lock_label.pack(pady=10)
        
        footer_label = tk.Label(main_frame, text="กรุณาหยุดทำกิจกรรมบนเครื่องคอมพิวเตอร์และหันไปฟังผู้สอน", font=("Sarabun", 10), bg="#1e293b", fg="#64748b")
        footer_label.pack(side="bottom", pady=20)

    def hide_lock_ui(self):
        if self.lock_window:
            self.lock_window.grab_release()
            self.lock_window.destroy()
            self.lock_window = None
            print("Screen unlocked")

    # Screen Broadcast Receiver UI
    def show_broadcast_ui(self):
        if self.broadcast_window and tk.Toplevel.winfo_exists(self.broadcast_window):
            return
            
        self.broadcast_window = tk.Toplevel(self.root)
        self.broadcast_window.title("Teacher Screen Sharing...")
        self.broadcast_window.configure(bg="#000000")
        
        # Borderless fullscreen
        self.broadcast_window.overrideredirect(True)
        self.broadcast_window.geometry(f"{self.screen_width}x{self.screen_height}+0+0")
        self.broadcast_window.attributes("-topmost", True)
        
        # Block Alt+F4 closing it
        self.broadcast_window.protocol("WM_DELETE_WINDOW", lambda: None)
        self.broadcast_window.bind("<Alt-F4>", lambda e: "break")
        
        # Canvas to draw stream
        self.broadcast_canvas = tk.Canvas(
            self.broadcast_window,
            width=self.screen_width,
            height=self.screen_height,
            bg="black",
            highlightthickness=0
        )
        self.broadcast_canvas.pack(fill="both", expand=True)

    def hide_broadcast_ui(self):
        if self.broadcast_window:
            self.broadcast_window.destroy()
            self.broadcast_window = None
            self.broadcast_canvas = None
            print("Broadcast ended")

    def update_broadcast_frame(self, base64_image):
        if not self.broadcast_canvas:
            return
            
        try:
            # Decode frame
            jpeg_bytes = base64.b64decode(base64_image)
            img = Image.open(BytesIO(jpeg_bytes))
            
            # Resize image to fit student monitor dimensions while preserving aspect ratio
            img_width, img_height = img.size
            ratio = min(self.screen_width / img_width, self.screen_height / img_height)
            new_width = int(img_width * ratio)
            new_height = int(img_height * ratio)
            
            img = img.resize((new_width, new_height), Image.Resampling.BILINEAR)
            
            # Convert to ImageTk PhotoImage
            self.photo_img = ImageTk.PhotoImage(img)
            
            # Draw on canvas
            self.broadcast_canvas.delete("all")
            # Center on screen
            x_pos = (self.screen_width - new_width) // 2
            y_pos = (self.screen_height - new_height) // 2
            
            self.broadcast_canvas.create_image(
                x_pos, y_pos,
                anchor="nw",
                image=self.photo_img
            )
            
        except Exception as e:
            print(f"Error drawing broadcast frame: {e}")

    # File Submission Picker Dialog
    def show_collect_dialog(self):
        # Open Tkinter file dialog
        # Toplevel dialog needs focus grab so it works over desktop
        dialog = tk.Toplevel(self.root)
        dialog.withdraw() # Keep it hidden, we just use the askopenfilename dialog
        dialog.attributes("-topmost", True)
        
        filepath = filedialog.askopenfilename(
            parent=dialog,
            title="คุณครูเรียกเก็บไฟล์งาน - กรุณาเลือกไฟล์เพื่อส่งครู",
            filetypes=[("All Files", "*.*")]
        )
        dialog.destroy()
        
        if filepath:
            # Start upload job thread
            threading.Thread(target=self.submit_file_to_server, args=(filepath,), daemon=True).start()
        else:
            print("File selection cancelled by student")

if __name__ == "__main__":
    # Load defaults from config.json if it exists
    default_server = "localhost"
    default_port = "8000"
    
    # Check both current directory and C:\DK_Classroom\config.json
    config_paths = ["config.json", r"C:\DK_Classroom\config.json"]
    for path in config_paths:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    config = json.load(f)
                    default_server = config.get("server_ip", default_server)
                    default_port = config.get("port", default_port)
                break
            except Exception as e:
                print(f"Error loading config from {path}: {e}")

    # Command Line Args Parser
    parser = argparse.ArgumentParser(description="Dongklang Classroom Manager - Student Client")
    parser.add_argument("--server", type=str, default=default_server, help="Teacher server IP/Hostname")
    parser.add_argument("--port", type=str, default=default_port, help="Teacher server port")
    parser.add_argument("--name", type=str, default="", help="Student display name")
    args = parser.parse_args()
    
    # Resolve name from computer hostname if empty
    student_name = args.name.strip()
    if not student_name:
        student_name = socket.gethostname()
        
    client = StudentClient(args.server, args.port, student_name)
    client.start()
