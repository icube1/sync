---
name: local-server
category: productivity
description: Runs local HTTP server for static files.
---

# Local HTTP Server

Runs a local HTTP server for serving static files (HTML, CSS, JS, JSON) for web-based dashboards and tools.

## When to Use
Use when you need to serve static files from a local directory for a web-based dashboard or tool, with a simple HTTP server running on localhost.

## Features:
- SimpleHTTPServer (Python 3.x)
- Configurable port (default: 8000)
- Serve directory from current working directory
- Background process mode
- Automatic notifications for port availability

## Usage:

1. **Start server:**
   ```bash
   python -m http.server [PORT]
   ```
   Default: `python -m http.server 8000`

2. **Open files in browser:**
   - `http://localhost:8000/filename.html`
   - `http://localhost:8000/filename.json`

3. **Background mode (with notifications):**
   ```bash
   python -m http.server 8000 &
   ```
   Server runs in background, accessible via http://localhost:8000

4. **Stop server:**
   - Press `Ctrl+C`
   - Or use process management with session_id from background output

## Common Ports:
- 8000 - Development
- 3000 - Node.js apps
- 8080 - Alternative web server

## Use Cases:
- Serve dashboards (dashboard.html)
- Share static files with others
- Test web applications
- Preview HTML/CSS/JS changes locally

## Python Requirements:
- Python 3.x with http.server module (included in stdlib)
- No additional packages needed

## Example:

```bash
# Start server
python -m http.server 8000

# Access files
http://localhost:8000/dashboard.html
http://localhost:8000/health_data/daily_log.json

# Stop
Ctrl+C
```

## Notes:
- Server runs on localhost only (127.0.0.1)
- No authentication by default
- Files are served as-is (no validation)
- Use HTTPS with `python -m http.server` with additional config for production