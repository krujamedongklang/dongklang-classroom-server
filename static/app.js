// Dongklang Classroom Manager - Dashboard Logic

let socket = null;
let currentTheme = localStorage.getItem('theme') || 'light';
let activeSection = 'dashboard';
let blockedApps = [];
let studentStates = {}; // name -> state
let activeRemoteStudent = null;
let isBroadcasting = false;
let broadcastStream = null;
let broadcastInterval = null;

// Initialize
document.addEventListener("DOMContentLoaded", () => {
    initTheme();
    initNavigation();
    connectWebSocket();
    initFileDistribution();
    initSettings();
    initGlobalControls();
    loadCollectedFiles();
    
    // Auto IP discovery display
    fetchServerIP();
});

// Theme Toggle
function initTheme() {
    document.body.setAttribute('data-theme', currentTheme);
    const btn = document.getElementById('theme-toggle-btn');
    updateThemeButtonIcon();
    
    btn.addEventListener('click', () => {
        currentTheme = currentTheme === 'light' ? 'dark' : 'light';
        document.body.setAttribute('data-theme', currentTheme);
        localStorage.setItem('theme', currentTheme);
        updateThemeButtonIcon();
    });
}

function updateThemeButtonIcon() {
    const btn = document.getElementById('theme-toggle-btn');
    if (currentTheme === 'dark') {
        btn.innerHTML = `<i class="fa-solid fa-sun"></i> สลับโหมดสว่าง`;
    } else {
        btn.innerHTML = `<i class="fa-solid fa-moon"></i> สลับโหมดมืด`;
    }
}

// Navigation
function initNavigation() {
    const navs = [
        { id: 'nav-dashboard', sec: 'section-dashboard' },
        { id: 'nav-files', sec: 'section-files' },
        { id: 'nav-settings', sec: 'section-settings' }
    ];
    
    navs.forEach(nav => {
        document.getElementById(nav.id).addEventListener('click', (e) => {
            e.preventDefault();
            navs.forEach(n => {
                document.getElementById(n.id).classList.remove('active');
                document.getElementById(n.sec).classList.remove('active');
            });
            document.getElementById(nav.id).classList.add('active');
            document.getElementById(nav.sec).classList.add('active');
            activeSection = nav.id.replace('nav-', '');
            
            if (activeSection === 'files') {
                loadCollectedFiles();
            }
        });
    });
}

// Fetch server local IP
function fetchServerIP() {
    fetch('/api/server-ip')
        .then(res => res.json())
        .then(data => {
            document.getElementById('server-ip').textContent = `${data.ip}:8000`;
        })
        .catch(err => {
            // Fallback to location hostname
            document.getElementById('server-ip').textContent = `${window.location.hostname}:8000`;
        });
}

// WebSocket Connection
function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/teacher`;
    
    showToast("ระบบกำลังเชื่อมต่อ...", "info");
    socket = new WebSocket(wsUrl);
    
    socket.onopen = () => {
        showToast("เชื่อมต่อเซิร์ฟเวอร์เรียบร้อย", "success");
    };
    
    socket.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        handleSocketMessage(msg);
    };
    
    socket.onclose = () => {
        showToast("ตัดการเชื่อมต่อจากเซิร์ฟเวอร์ กำลังลองใหม่ใน 5 วินาที...", "danger");
        setTimeout(connectWebSocket, 5000);
    };
    
    socket.onerror = (err) => {
        console.error("WS error:", err);
    };
}

// Handle WebSocket messages
function handleSocketMessage(msg) {
    switch (msg.type) {
        case "student_list":
            updateStudentList(msg.students);
            break;
            
        case "student_frame":
            updateStudentFrame(msg.student, msg.image, msg.window);
            break;
            
        case "file_collected":
            showToast(`ไฟล์ใหม่ถูกอัปโหลดจาก ${msg.student}: ${msg.filename}`, "success");
            loadCollectedFiles();
            break;
            
        case "notification":
            showToast(msg.message, "info");
            break;
            
        default:
            console.log("Unknown WS msg:", msg);
    }
}

// Update Student Card Grid
function updateStudentList(students) {
    const grid = document.getElementById("student-grid");
    const emptyMsg = document.getElementById("empty-msg");
    const countBadge = document.getElementById("student-count");
    
    countBadge.textContent = students.length;
    
    // Clear dead student cards
    const currentStudentNames = students.map(s => s.name);
    Object.keys(studentStates).forEach(name => {
        if (!currentStudentNames.includes(name)) {
            const card = document.getElementById(`card-${name}`);
            if (card) card.remove();
            delete studentStates[name];
            
            // If active remote student disconnected, close modal
            if (activeRemoteStudent === name) {
                closeRemoteModal();
                showToast(`เครื่องนักเรียน ${name} ขาดการเชื่อมต่อ`, "danger");
            }
        }
    });
    
    if (students.length === 0) {
        emptyMsg.classList.remove("hidden");
        return;
    } else {
        emptyMsg.classList.add("hidden");
    }
    
    students.forEach(student => {
        studentStates[student.name] = student;
        let card = document.getElementById(`card-${student.name}`);
        
        // Create card if not exists
        if (!card) {
            card = createStudentCard(student);
            grid.appendChild(card);
        } else {
            // Update existing card state
            updateStudentCardState(card, student);
        }
    });
}

function createStudentCard(student) {
    const card = document.createElement("div");
    card.id = `card-${student.name}`;
    card.className = `student-card ${student.locked ? 'locked-state' : ''}`;
    
    card.innerHTML = `
        <div class="card-header">
            <div class="student-name-group">
                <h4><i class="fa-solid fa-circle-user" style="color: ${getRandomColor(student.name)}"></i> ${student.name}</h4>
                <span>${student.ip}</span>
            </div>
            <div class="card-status-icons">
                <i class="fa-solid fa-lock status-lock-icon ${student.locked ? '' : 'hidden'}" id="lock-icon-${student.name}"></i>
            </div>
        </div>
        <div class="card-screen" id="screen-container-${student.name}">
            <canvas id="canvas-${student.name}"></canvas>
            <div class="screen-placeholder" id="placeholder-${student.name}">
                <i class="fa-solid fa-circle-notch fa-spin"></i>
                <span>กำลังรอภาพหน้าจอ...</span>
            </div>
            <div class="card-lock-overlay ${student.locked ? '' : 'hidden'}" id="lock-overlay-${student.name}">
                <i class="fa-solid fa-lock"></i>
                <p>หน้าจอถูกล็อกอยู่</p>
            </div>
        </div>
        <div class="card-footer">
            <div class="active-app-info">
                <span>เปิดโปรแกรม: <strong id="app-${student.name}">${student.current_window}</strong></span>
            </div>
            <div class="card-actions">
                <button class="${student.locked ? 'btn-card-unlock' : 'btn-card-lock'}" id="btn-lock-${student.name}">
                    ${student.locked ? '<i class="fa-solid fa-lock-open"></i> ปลดล็อก' : '<i class="fa-solid fa-lock"></i> ล็อกเครื่อง'}
                </button>
                <button class="btn-card-assist" id="btn-assist-${student.name}">
                    <i class="fa-solid fa-handshake-angle"></i> รีโมทช่วย
                </button>
            </div>
        </div>
    `;
    
    // Add Event Listeners to Card buttons
    const lockBtn = card.querySelector(`#btn-lock-${student.name}`);
    lockBtn.addEventListener("click", () => toggleStudentLock(student.name));
    
    const assistBtn = card.querySelector(`#btn-assist-${student.name}`);
    assistBtn.addEventListener("click", () => openRemoteModal(student.name));
    
    return card;
}

function updateStudentCardState(card, student) {
    const lockIcon = card.querySelector(`#lock-icon-${student.name}`);
    const lockOverlay = card.querySelector(`#lock-overlay-${student.name}`);
    const appEl = card.querySelector(`#app-${student.name}`);
    const lockBtn = card.querySelector(`#btn-lock-${student.name}`);
    
    appEl.textContent = truncateString(student.current_window, 30);
    
    if (student.locked) {
        card.classList.add("locked-state");
        lockIcon.classList.remove("hidden");
        lockOverlay.classList.remove("hidden");
        lockBtn.className = "btn-card-unlock";
        lockBtn.innerHTML = '<i class="fa-solid fa-lock-open"></i> ปลดล็อก';
    } else {
        card.classList.remove("locked-state");
        lockIcon.classList.add("hidden");
        lockOverlay.classList.add("hidden");
        lockBtn.className = "btn-card-lock";
        lockBtn.innerHTML = '<i class="fa-solid fa-lock"></i> ล็อกเครื่อง';
    }
}

// Update Screen frame
function updateStudentFrame(studentName, base64Image, windowTitle) {
    // 1. Update Thumbnail in Student Card
    const canvas = document.getElementById(`canvas-${studentName}`);
    const placeholder = document.getElementById(`placeholder-${studentName}`);
    
    if (canvas && base64Image) {
        if (placeholder) placeholder.classList.add("hidden");
        
        const ctx = canvas.getContext('2d');
        const img = new Image();
        img.onload = function() {
            // Match canvas width/height to image aspect ratio
            canvas.width = img.width;
            canvas.height = img.height;
            ctx.drawImage(img, 0, 0);
        };
        img.src = 'data:image/jpeg;base64,' + base64Image;
    }
    
    // 2. Update Remote Assistance viewport if active
    if (activeRemoteStudent === studentName) {
        const remoteCanvas = document.getElementById("remote-canvas");
        if (remoteCanvas && base64Image) {
            const ctx = remoteCanvas.getContext('2d');
            const img = new Image();
            img.onload = function() {
                remoteCanvas.width = img.width;
                remoteCanvas.height = img.height;
                ctx.drawImage(img, 0, 0);
            };
            img.src = 'data:image/jpeg;base64,' + base64Image;
        }
    }
}

// Lock/Unlock Actions
function toggleStudentLock(name) {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    
    const isCurrentlyLocked = studentStates[name].locked;
    if (isCurrentlyLocked) {
        socket.send(JSON.stringify({
            type: "unlock_student",
            student: name
        }));
    } else {
        socket.send(JSON.stringify({
            type: "lock_student",
            student: name,
            message: "กรุณาตั้งใจฟังคุณครู"
        }));
    }
}

// Global Commands
function initGlobalControls() {
    document.getElementById("btn-lock-all").addEventListener("click", () => {
        if (!socket) return;
        socket.send(JSON.stringify({
            type: "lock_all",
            message: "หน้าจอถูกล็อกโดยคุณครู กรุณาตั้งใจฟังผู้สอน"
        }));
        showToast("ส่งคำสั่งล็อกหน้าจอทั้งหมด", "danger");
    });
    
    document.getElementById("btn-unlock-all").addEventListener("click", () => {
        if (!socket) return;
        socket.send(JSON.stringify({
            type: "unlock_all"
        }));
        showToast("ส่งคำสั่งปลดล็อกหน้าจอทั้งหมด", "success");
    });
    
    document.getElementById("btn-refresh").addEventListener("click", () => {
        fetchServerIP();
        if (activeSection === 'files') {
            loadCollectedFiles();
        }
        showToast("รีเฟรชหน้าต่างควบคุมสำเร็จ", "info");
    });
    
    // Screen Broadcasting (Teacher -> All Students)
    const btnBroadcast = document.getElementById("btn-broadcast");
    const badgeBroadcast = document.getElementById("broadcast-status");
    
    btnBroadcast.addEventListener("click", async () => {
        if (isBroadcasting) {
            // Stop Broadcast
            stopTeacherScreenBroadcast();
        } else {
            // Start Broadcast
            await startTeacherScreenBroadcast();
        }
    });
    
    // Open Blocker settings shortcut
    document.getElementById("btn-open-blocker").addEventListener("click", () => {
        document.getElementById("nav-settings").click();
    });
}

// Teacher Screen Broadcast Handler
async function startTeacherScreenBroadcast() {
    const btnBroadcast = document.getElementById("btn-broadcast");
    const badgeBroadcast = document.getElementById("broadcast-status");
    
    try {
        // Capture teacher's screen
        broadcastStream = await navigator.mediaDevices.getDisplayMedia({
            video: { cursor: "always", frameRate: 10 },
            audio: false
        });
        
        isBroadcasting = true;
        btnBroadcast.innerHTML = '<i class="fa-solid fa-stop"></i> หยุดการแชร์หน้าจอ';
        btnBroadcast.className = "btn btn-danger";
        badgeBroadcast.classList.remove("hidden");
        
        socket.send(JSON.stringify({ type: "start_broadcast" }));
        showToast("เริ่มบรอดแคสต์หน้าจอครูไปยังนักเรียนทุกคน", "success");
        
        // Setup hidden video to grab frames
        const video = document.createElement("video");
        video.srcObject = broadcastStream;
        video.play();
        
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        
        // Handle stream stop by browser control bar
        broadcastStream.getVideoTracks()[0].onended = () => {
            stopTeacherScreenBroadcast();
        };
        
        broadcastInterval = setInterval(() => {
            if (video.readyState === video.HAVE_ENOUGH_DATA) {
                // Keep dimensions light for networking
                const maxDim = 960;
                let width = video.videoWidth;
                let height = video.videoHeight;
                
                if (width > maxDim) {
                    height = Math.round((height * maxDim) / width);
                    width = maxDim;
                }
                
                canvas.width = width;
                canvas.height = height;
                ctx.drawImage(video, 0, 0, width, height);
                
                // Compress to jpeg
                const base64Data = canvas.toDataURL("image/jpeg", 0.5).split(",")[1];
                
                if (socket && socket.readyState === WebSocket.OPEN) {
                    socket.send(JSON.stringify({
                        type: "teacher_frame",
                        image: base64Data
                    }));
                }
            }
        }, 200); // 5 FPS is enough for slides/desktop demo
        
    } catch (err) {
        console.error("Failed screen broadcast:", err);
        showToast("ไม่สามารถเข้าถึงหน้าจอของคุณได้: " + err.message, "danger");
    }
}

function stopTeacherScreenBroadcast() {
    const btnBroadcast = document.getElementById("btn-broadcast");
    const badgeBroadcast = document.getElementById("broadcast-status");
    
    isBroadcasting = false;
    btnBroadcast.innerHTML = '<i class="fa-solid fa-bullhorn"></i> บรอดแคสต์หน้าจอครู';
    btnBroadcast.className = "btn btn-primary";
    badgeBroadcast.classList.add("hidden");
    
    if (broadcastInterval) {
        clearInterval(broadcastInterval);
        broadcastInterval = null;
    }
    
    if (broadcastStream) {
        broadcastStream.getTracks().forEach(track => track.stop());
        broadcastStream = null;
    }
    
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "stop_broadcast" }));
    }
    
    showToast("หยุดแชร์หน้าจอครูแล้ว", "info");
}

// File Distribution and Collection
function initFileDistribution() {
    const dropZone = document.getElementById("file-drop-zone");
    const fileInput = document.getElementById("distribute-file-input");
    const progressContainer = document.getElementById("file-upload-progress");
    const progressBar = document.getElementById("distribute-progress");
    const progressText = document.getElementById("distribute-progress-text");
    
    dropZone.addEventListener("click", () => fileInput.click());
    
    dropZone.addEventListener("dragover", (e) => {
        e.preventDefault();
        dropZone.classList.add("dragover");
    });
    
    dropZone.addEventListener("dragleave", () => {
        dropZone.classList.remove("dragover");
    });
    
    dropZone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropZone.classList.remove("dragover");
        if (e.dataTransfer.files.length > 0) {
            handleFileUpload(e.dataTransfer.files[0]);
        }
    });
    
    fileInput.addEventListener("change", (e) => {
        if (e.target.files.length > 0) {
            handleFileUpload(e.target.files[0]);
        }
    });
    
    // Quick link sender
    document.getElementById("btn-send-link").addEventListener("click", () => {
        const linkInput = document.getElementById("quick-link-input");
        const url = linkInput.value.trim();
        if (!url) return;
        
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({
                type: "download_file",
                url: url,
                filename: "link",
                is_link: true
            }));
            showToast(`ส่งลิงก์ไปยังเครื่องนักเรียน: ${url}`, "success");
            linkInput.value = "";
        }
    });
    
    // Collect files command
    document.getElementById("btn-collect-request").addEventListener("click", () => {
        if (!socket) return;
        socket.send(JSON.stringify({
            type: "collect_request"
        }));
        showToast("เปิดคำสั่งเก็บไฟล์งานบนหน้าจอนักเรียนทุกคน", "info");
    });
}

function handleFileUpload(file) {
    const progressContainer = document.getElementById("file-upload-progress");
    const progressBar = document.getElementById("distribute-progress");
    const progressText = document.getElementById("distribute-progress-text");
    
    progressContainer.classList.remove("hidden");
    progressText.textContent = `กำลังอัปโหลด ${file.name}...`;
    progressBar.style.width = '0%';
    
    const formData = new FormData();
    formData.append("file", file);
    
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/distribute-file", true);
    
    xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
            const percent = Math.round((e.loaded / e.total) * 100);
            progressBar.style.width = percent + '%';
            progressText.textContent = `อัปโหลด ${percent}% (${file.name})`;
        }
    };
    
    xhr.onload = () => {
        if (xhr.status === 200) {
            showToast(`อัปโหลดและส่งไฟล์ ${file.name} ให้ห้องเรียนสำเร็จ!`, "success");
            setTimeout(() => {
                progressContainer.classList.add("hidden");
            }, 2000);
        } else {
            showToast(`เกิดข้อผิดพลาดในการอัปโหลดไฟล์`, "danger");
            progressContainer.classList.add("hidden");
        }
    };
    
    xhr.onerror = () => {
        showToast(`เน็ตเวิร์กขัดข้องขณะอัปโหลดไฟล์`, "danger");
        progressContainer.classList.add("hidden");
    };
    
    xhr.send(formData);
}

function loadCollectedFiles() {
    fetch("/api/collected-files")
        .then(res => res.json())
        .then(files => {
            const body = document.getElementById("collected-files-body");
            body.innerHTML = "";
            
            if (files.length === 0) {
                body.innerHTML = `
                    <tr>
                        <td colspan="5" class="text-center">ยังไม่มีไฟล์งานส่งกลับมาจากนักเรียน</td>
                    </tr>
                `;
                return;
            }
            
            files.forEach(f => {
                const row = document.createElement("tr");
                row.innerHTML = `
                    <td><strong>${f.student}</strong></td>
                    <td><a href="/static/collected_files/${f.student}/${f.filename}" download>${f.filename}</a></td>
                    <td>${formatBytes(f.size)}</td>
                    <td>${f.time}</td>
                    <td>
                        <a href="/collected_files/${f.student}/${f.filename}" class="btn btn-secondary btn-sm" download>
                            <i class="fa-solid fa-download"></i> โหลดไฟล์
                        </a>
                    </td>
                `;
                body.appendChild(row);
            });
        })
        .catch(err => console.error("Error loading collected files:", err));
}

// Application and Website Limiting Configuration
function initSettings() {
    const input = document.getElementById("blocked-apps-input");
    const saveBtn = document.getElementById("btn-save-blocks");
    
    // Load existing items from localStorage if any
    const savedBlocks = localStorage.getItem("blocked_list");
    if (savedBlocks) {
        blockedApps = JSON.parse(savedBlocks);
        input.value = blockedApps.join(", ");
        renderBlockTags();
    }
    
    saveBtn.addEventListener("click", () => {
        const text = input.value.trim();
        blockedApps = text ? text.split(",").map(t => t.trim().toLowerCase()).filter(t => t !== "") : [];
        
        localStorage.setItem("blocked_list", JSON.stringify(blockedApps));
        renderBlockTags();
        
        // Push configuration to students via WS
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({
                type: "limit_apps",
                apps: blockedApps
            }));
            showToast("ปรับปรุงเกณฑ์การบล็อกเว็บ/แอปพลิเคชัน ไปยังเครื่องนักเรียนแล้ว", "success");
        }
    });
}

function renderBlockTags() {
    const container = document.getElementById("active-block-tags");
    container.innerHTML = "";
    
    if (blockedApps.length === 0) {
        container.innerHTML = `<span style="font-size: 0.8rem; color: var(--text-secondary)">ยังไม่มีการบล็อกความปลอดภัย</span>`;
        return;
    }
    
    blockedApps.forEach(tag => {
        const span = document.createElement("span");
        span.className = "block-tag";
        span.innerHTML = `${tag} <i class="fa-solid fa-circle-xmark"></i>`;
        
        span.querySelector("i").addEventListener("click", () => {
            blockedApps = blockedApps.filter(t => t !== tag);
            document.getElementById("blocked-apps-input").value = blockedApps.join(", ");
            localStorage.setItem("blocked_list", JSON.stringify(blockedApps));
            renderBlockTags();
            
            // Push changes
            if (socket && socket.readyState === WebSocket.OPEN) {
                socket.send(JSON.stringify({
                    type: "limit_apps",
                    apps: blockedApps
                }));
            }
        });
        container.appendChild(span);
    });
}

// Remote Assistance Control Handling
function openRemoteModal(studentName) {
    activeRemoteStudent = studentName;
    const modal = document.getElementById("remote-modal");
    const nameEl = document.getElementById("remote-student-name");
    
    nameEl.textContent = studentName;
    modal.classList.add("active");
    
    // Clear canvas first
    const canvas = document.getElementById("remote-canvas");
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#000000';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    
    // Register event listeners for remote mouse & keyboard control
    setupRemoteInputListeners();
}

function closeRemoteModal() {
    activeRemoteStudent = null;
    document.getElementById("remote-modal").classList.remove("active");
    removeRemoteInputListeners();
}

function sendRemoteAction(action) {
    if (!socket || socket.readyState !== WebSocket.OPEN || !activeRemoteStudent) return;
    
    socket.send(JSON.stringify({
        type: "remote_control",
        student: activeRemoteStudent,
        action: action
    }));
}

// Remote Input Listeners (Teacher browser interaction -> Forwarded to Student OS)
function setupRemoteInputListeners() {
    const canvas = document.getElementById("remote-canvas");
    document.getElementById("btn-close-remote").addEventListener("click", closeRemoteModal);
    
    canvas.addEventListener("mousemove", onRemoteMouseMove);
    canvas.addEventListener("mousedown", onRemoteMouseDown);
    canvas.addEventListener("mouseup", onRemoteMouseUp);
    canvas.addEventListener("contextmenu", onRemoteContextMenu);
    canvas.addEventListener("wheel", onRemoteMouseWheel);
    window.addEventListener("keydown", onRemoteKeyDown);
}

function removeRemoteInputListeners() {
    const canvas = document.getElementById("remote-canvas");
    
    canvas.removeEventListener("mousemove", onRemoteMouseMove);
    canvas.removeEventListener("mousedown", onRemoteMouseDown);
    canvas.removeEventListener("mouseup", onRemoteMouseUp);
    canvas.removeEventListener("contextmenu", onRemoteContextMenu);
    canvas.removeEventListener("wheel", onRemoteMouseWheel);
    window.removeEventListener("keydown", onRemoteKeyDown);
}

// Coordinates translation to percentages (0.0 to 1.0)
function getCanvasPercentageCoordinates(e, canvas) {
    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) / rect.width;
    const y = (e.clientY - rect.top) / rect.height;
    return { x: Math.max(0, Math.min(1, x)), y: Math.max(0, Math.min(1, y)) };
}

function onRemoteMouseMove(e) {
    const coords = getCanvasPercentageCoordinates(e, e.target);
    sendRemoteAction({
        type: "mousemove",
        x: coords.x,
        y: coords.y
    });
}

function onRemoteMouseDown(e) {
    e.preventDefault();
    const coords = getCanvasPercentageCoordinates(e, e.target);
    let button = "left";
    if (e.button === 1) button = "middle";
    if (e.button === 2) button = "right";
    
    sendRemoteAction({
        type: "mousedown",
        button: button,
        x: coords.x,
        y: coords.y
    });
}

function onRemoteMouseUp(e) {
    e.preventDefault();
    const coords = getCanvasPercentageCoordinates(e, e.target);
    let button = "left";
    if (e.button === 1) button = "middle";
    if (e.button === 2) button = "right";
    
    sendRemoteAction({
        type: "mouseup",
        button: button,
        x: coords.x,
        y: coords.y
    });
}

function onRemoteContextMenu(e) {
    e.preventDefault(); // Block browser right click context menu inside canvas viewport
}

function onRemoteMouseWheel(e) {
    e.preventDefault();
    sendRemoteAction({
        type: "scroll",
        clicks: e.deltaY > 0 ? -1 : 1
    });
}

function onRemoteKeyDown(e) {
    if (!activeRemoteStudent) return;
    
    // Allow ESC to escape out of Remote Assist modal
    if (e.key === "Escape") {
        closeRemoteModal();
        return;
    }
    
    e.preventDefault(); // Block keyboard defaults like Backspace going back page
    
    sendRemoteAction({
        type: "keypress",
        key: e.key
    });
}

// Utilities
function showToast(message, type = "info") {
    const container = document.getElementById("toast-container");
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    
    let iconClass = "fa-circle-info";
    if (type === "success") iconClass = "fa-circle-check";
    if (type === "danger") iconClass = "fa-triangle-exclamation";
    
    toast.innerHTML = `
        <i class="fa-solid ${iconClass}"></i>
        <div class="toast-message">${message}</div>
    `;
    
    container.appendChild(toast);
    
    // Auto remove
    setTimeout(() => {
        toast.style.animation = "slideOut 0.3s ease-in forwards";
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

function getRandomColor(str) {
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
        hash = str.charCodeAt(i) + ((hash << 5) - hash);
    }
    const colors = ['#f59e0b', '#10b981', '#3b82f6', '#8b5cf6', '#ec4899', '#ef4444', '#06b6d4'];
    return colors[Math.abs(hash) % colors.length];
}

function formatBytes(bytes, decimals = 2) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const dm = decimals < 0 ? 0 : decimals;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
}

function truncateString(str, num) {
    if (str.length <= num) return str;
    return str.slice(0, num) + '...';
}
