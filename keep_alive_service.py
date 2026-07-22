import time
import urllib.request
import sys
import os

URL = "https://dongklang-classroom-server.onrender.com/"
INTERVAL = 300  # Ping every 5 minutes (300 seconds)

def ping_server():
    try:
        req = urllib.request.Request(
            URL, 
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) DKKeepAlive/1.0'}
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            status = response.status
            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Ping successful! Status code: {status}")
    except Exception as e:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Ping failed: {e}")

if __name__ == "__main__":
    print(f"Starting Keep-Alive Service for {URL}...")
    # Do an immediate initial ping
    ping_server()
    
    while True:
        time.sleep(INTERVAL)
        ping_server()
