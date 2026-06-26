import os
import json
import base64
import time
import asyncio
from typing import Dict, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse

app = FastAPI(title="Dongklang Classroom Manager Server")

# Ensure required directories exist
os.makedirs("static", exist_ok=True)
os.makedirs("static/shared_files", exist_ok=True)
os.makedirs("collected_files", exist_ok=True)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Connection Managers
class ConnectionManager:
    def __init__(self):
        # student_name -> WebSocket
        self.active_students: Dict[str, WebSocket] = {}
        # Store student states (name -> dict)
        self.student_states: Dict[str, dict] = {}
        # Active teacher WebSockets
        self.active_teachers: Set[WebSocket] = set()
        # Broadcast state
        self.is_broadcasting = False

    async def connect_student(self, name: str, websocket: WebSocket):
        await websocket.accept()
        # If student already exists, close the old connection
        if name in self.active_students:
            try:
                await self.active_students[name].close()
            except Exception:
                pass
        self.active_students[name] = websocket
        self.student_states[name] = {
            "name": name,
            "ip": websocket.client.host if websocket.client else "Unknown",
            "locked": False,
            "current_window": "None",
            "connected_at": time.time(),
            "last_active": time.time(),
            "limited_apps": []
        }
        print(f"Student connected: {name} ({websocket.client.host})")
        await self.notify_teachers_student_list()

    def disconnect_student(self, name: str):
        if name in self.active_students:
            del self.active_students[name]
        if name in self.student_states:
            del self.student_states[name]
        print(f"Student disconnected: {name}")
        asyncio.create_task(self.notify_teachers_student_list())

    async def connect_teacher(self, websocket: WebSocket):
        await websocket.accept()
        self.active_teachers.add(websocket)
        print("Teacher connected")
        # Send initial student list
        await websocket.send_json({
            "type": "student_list",
            "students": list(self.student_states.values())
        })

    def disconnect_teacher(self, websocket: WebSocket):
        self.active_teachers.remove(websocket)
        print("Teacher disconnected")

    async def send_to_student(self, name: str, message: dict):
        if name in self.active_students:
            try:
                await self.active_students[name].send_json(message)
            except Exception:
                self.disconnect_student(name)

    async def broadcast_to_students(self, message: dict):
        dead_links = []
        for name, ws in self.active_students.items():
            try:
                await ws.send_json(message)
            except Exception:
                dead_links.append(name)
        for name in dead_links:
            self.disconnect_student(name)

    async def broadcast_to_teachers(self, message: dict):
        dead_teachers = []
        for ws in self.active_teachers:
            try:
                await ws.send_json(message)
            except Exception:
                dead_teachers.append(ws)
        for ws in dead_teachers:
            self.active_teachers.remove(ws)

    async def notify_teachers_student_list(self):
        await self.broadcast_to_teachers({
            "type": "student_list",
            "students": list(self.student_states.values())
        })

manager = ConnectionManager()

# HTTP API Routes
@app.get("/")
async def get_root():
    # Redirect to teacher dashboard
    if os.path.exists("static/index.html"):
        return FileResponse("static/index.html")
    return {"message": "Dongklang Classroom Manager Server is running. Please place static files in static/."}

@app.post("/api/distribute-file")
async def distribute_file(file: UploadFile = File(...)):
    """
    Teacher uploads a file to distribute to all students.
    """
    file_path = os.path.join("static/shared_files", file.filename)
    with open(file_path, "wb") as f:
        f.write(await file.read())
    
    # Broadcast download command to all students
    # Use relative path so it works over LAN using host IP
    download_url = f"/static/shared_files/{file.filename}"
    
    await manager.broadcast_to_students({
        "type": "download_file",
        "url": download_url,
        "filename": file.filename
    })
    
    return JSONResponse(content={"status": "success", "filename": file.filename, "url": download_url})

@app.post("/api/collect-file")
async def collect_file(
    student_name: str = Form(...),
    filename: str = Form(...),
    file: UploadFile = File(...)
):
    """
    Students upload files to submit them to the teacher.
    """
    # Save inside a folder named after the student
    student_folder = os.path.join("collected_files", student_name)
    os.makedirs(student_folder, exist_ok=True)
    
    file_path = os.path.join(student_folder, filename)
    with open(file_path, "wb") as f:
        f.write(await file.read())
        
    print(f"Collected file from {student_name}: {filename}")
    
    # Notify teachers that a file has been submitted
    await manager.broadcast_to_teachers({
        "type": "file_collected",
        "student": student_name,
        "filename": filename,
        "time": time.strftime("%H:%M:%S")
    })
    
    return JSONResponse(content={"status": "success", "message": f"Saved file {filename}"})

@app.get("/api/collected-files")
async def list_collected_files():
    """
    Lists all files submitted by students.
    """
    files_list = []
    if os.path.exists("collected_files"):
        for student_dir in os.listdir("collected_files"):
            student_path = os.path.join("collected_files", student_dir)
            if os.path.isdir(student_path):
                for filename in os.listdir(student_path):
                    files_list.append({
                        "student": student_dir,
                        "filename": filename,
                        "size": os.path.getsize(os.path.join(student_path, filename)),
                        "time": time.ctime(os.path.getmtime(os.path.join(student_path, filename)))
                    })
    return files_list

@app.get("/api/server-ip")
async def get_server_ip():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Connect to a public DNS server to detect local interface IP (doesn't send packet)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return {"ip": ip}

# WebSocket Endpoints
@app.websocket("/ws/teacher")
async def websocket_teacher(websocket: WebSocket):
    await manager.connect_teacher(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            msg_type = message.get("type")
            
            if msg_type == "lock_all":
                # Lock all students
                lock_msg = message.get("message", "หน้าจอถูกล็อกโดยคุณครู")
                for name in list(manager.student_states.keys()):
                    manager.student_states[name]["locked"] = True
                await manager.broadcast_to_students({"type": "lock", "message": lock_msg})
                await manager.notify_teachers_student_list()
                
            elif msg_type == "unlock_all":
                # Unlock all students
                for name in list(manager.student_states.keys()):
                    manager.student_states[name]["locked"] = False
                await manager.broadcast_to_students({"type": "unlock"})
                await manager.notify_teachers_student_list()
                
            elif msg_type == "lock_student":
                # Lock specific student
                student_name = message.get("student")
                lock_msg = message.get("message", "หน้าจอถูกล็อกโดยคุณครู")
                if student_name in manager.student_states:
                    manager.student_states[student_name]["locked"] = True
                await manager.send_to_student(student_name, {"type": "lock", "message": lock_msg})
                await manager.notify_teachers_student_list()
                
            elif msg_type == "unlock_student":
                # Unlock specific student
                student_name = message.get("student")
                if student_name in manager.student_states:
                    manager.student_states[student_name]["locked"] = False
                await manager.send_to_student(student_name, {"type": "unlock"})
                await manager.notify_teachers_student_list()
                
            elif msg_type == "limit_apps":
                # Set prohibited applications/websites
                apps = message.get("apps", [])
                for name in list(manager.student_states.keys()):
                    manager.student_states[name]["limited_apps"] = apps
                await manager.broadcast_to_students({"type": "limit_apps", "apps": apps})
                await manager.notify_teachers_student_list()
                
            elif msg_type == "teacher_frame":
                # Teacher screen broadcast frame -> send to all students
                frame_data = message.get("image")
                await manager.broadcast_to_students({
                    "type": "broadcast_frame",
                    "image": frame_data
                })
                
            elif msg_type == "start_broadcast":
                manager.is_broadcasting = True
                await manager.broadcast_to_students({"type": "start_broadcast"})
                
            elif msg_type == "stop_broadcast":
                manager.is_broadcasting = False
                await manager.broadcast_to_students({"type": "stop_broadcast"})
                
            elif msg_type == "remote_control":
                # Forward mouse/keyboard input to student
                student_name = message.get("student")
                action = message.get("action")
                # Forward action dictionary directly to the target student
                await manager.send_to_student(student_name, {
                    "type": "remote_control",
                    "action": action
                })

            elif msg_type == "collect_request":
                # Send collection request to students
                await manager.broadcast_to_students({
                    "type": "collect_request",
                    "file_pattern": message.get("file_pattern", "*.*")
                })
                
    except WebSocketDisconnect:
        manager.disconnect_teacher(websocket)
    except Exception as e:
        print(f"Error in teacher websocket: {e}")
        manager.disconnect_teacher(websocket)

@app.websocket("/ws/student/{student_name}")
async def websocket_student(websocket: WebSocket, student_name: str):
    await manager.connect_student(student_name, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            msg_type = message.get("type")
            
            if msg_type == "screen_frame":
                # Update student metadata and active window title
                current_window = message.get("window", "None")
                if student_name in manager.student_states:
                    manager.student_states[student_name]["current_window"] = current_window
                    manager.student_states[student_name]["last_active"] = time.time()
                
                # Forward screen frame directly to teachers
                await manager.broadcast_to_teachers({
                    "type": "student_frame",
                    "student": student_name,
                    "image": message.get("image"),
                    "window": current_window
                })
                
            elif msg_type == "lock_status":
                locked = message.get("locked", False)
                if student_name in manager.student_states:
                    manager.student_states[student_name]["locked"] = locked
                await manager.notify_teachers_student_list()

            elif msg_type == "file_download_status":
                status = message.get("status")
                filename = message.get("filename")
                await manager.broadcast_to_teachers({
                    "type": "notification",
                    "message": f"นักเรียน {student_name} ดาวน์โหลดไฟล์ {filename} {status}"
                })
                
    except WebSocketDisconnect:
        manager.disconnect_student(student_name)
    except Exception as e:
        print(f"Error in student websocket ({student_name}): {e}")
        manager.disconnect_student(student_name)

if __name__ == "__main__":
    import uvicorn
    # Bind to all interfaces to allow external LAN connections
    uvicorn.run(app, host="0.0.0.0", port=8000)
