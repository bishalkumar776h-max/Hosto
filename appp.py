from flask import Flask, render_template_string, request, redirect, url_for, jsonify
import os
import zipfile
import shutil
import threading
import subprocess
import psutil
import json
from datetime import datetime, timedelta
import time
import uuid
import signal
import sys

app = Flask(__name__)
app.secret_key = 'labib-secret-key-here'

# Configuration
UPLOAD_FOLDER = 'uploads'
SERVERS_FOLDER = 'servers'
LOGS_FOLDER = 'logs'
PORT = 25573

# Ensure directories exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(SERVERS_FOLDER, exist_ok=True)
os.makedirs(LOGS_FOLDER, exist_ok=True)

# Global dictionary to track server processes
server_processes = {}

class AutoInstaller:
    """Automatic dependency installer for Python projects"""
    
    @staticmethod
    def install_dependencies(server_path, log_file_path=None):
        """
        Automatically install dependencies from requirements.txt
        Returns: (success, message, log_content)
        """
        requirements_file = os.path.join(server_path, 'requirements.txt')
        
        if not os.path.exists(requirements_file):
            return True, "No requirements.txt found. Skipping dependency installation.", ""
        
        try:
            log_content = []
            log_content.append(f"📦 Installing dependencies from requirements.txt")
            log_content.append(f"📄 Requirements file: {requirements_file}")
            
            # Read requirements
            with open(requirements_file, 'r') as f:
                requirements = f.read().strip()
            
            if not requirements:
                log_content.append("ℹ️ requirements.txt is empty. Skipping.")
                return True, "No dependencies to install.", "\n".join(log_content)
            
            log_content.append(f"📋 Dependencies to install:\n{requirements}")
            
            # Get Python command
            python_cmd = ServerManager().get_python_command()
            
            # Install using pip
            install_cmd = f"{python_cmd} -m pip install -r requirements.txt"
            
            log_content.append(f"🚀 Running: {install_cmd}")
            
            process = subprocess.Popen(
                install_cmd,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=server_path,
                text=True
            )
            
            stdout, stderr = process.communicate(timeout=300)  # 5 minute timeout
            
            log_content.append("=" * 50)
            log_content.append("STDOUT:")
            log_content.append(stdout)
            log_content.append("=" * 50)
            log_content.append("STDERR:")
            log_content.append(stderr)
            log_content.append("=" * 50)
            
            if process.returncode == 0:
                log_content.append("✅ Dependencies installed successfully!")
                success = True
                message = "Dependencies installed successfully."
            else:
                log_content.append(f"❌ Failed to install dependencies. Return code: {process.returncode}")
                success = False
                message = f"Failed to install dependencies. Error: {stderr[:200]}"
            
            # Save installation log
            if log_file_path:
                with open(log_file_path, 'w', encoding='utf-8') as f:
                    f.write("\n".join(log_content))
            
            return success, message, "\n".join(log_content)
            
        except subprocess.TimeoutExpired:
            error_msg = "❌ Dependency installation timed out after 5 minutes."
            if log_file_path:
                with open(log_file_path, 'w', encoding='utf-8') as f:
                    f.write(error_msg)
            return False, "Installation timed out.", error_msg
            
        except Exception as e:
            error_msg = f"❌ Error installing dependencies: {str(e)}"
            if log_file_path:
                with open(log_file_path, 'w', encoding='utf-8') as f:
                    f.write(error_msg)
            return False, f"Error: {str(e)}", error_msg
    
    @staticmethod
    def check_and_install_packages(server_path, packages, log_file_path=None):
        """
        Install specific packages
        packages: List of package names
        """
        if not packages:
            return True, "No packages specified.", ""
        
        try:
            log_content = []
            log_content.append(f"📦 Installing specific packages: {', '.join(packages)}")
            
            python_cmd = ServerManager().get_python_command()
            
            for package in packages:
                log_content.append(f"\n📥 Installing: {package}")
                
                install_cmd = f"{python_cmd} -m pip install {package}"
                log_content.append(f"🚀 Running: {install_cmd}")
                
                process = subprocess.Popen(
                    install_cmd,
                    shell=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=server_path,
                    text=True
                )
                
                stdout, stderr = process.communicate(timeout=120)
                
                if process.returncode == 0:
                    log_content.append(f"✅ Successfully installed {package}")
                    log_content.append(f"Output: {stdout[:200]}...")
                else:
                    log_content.append(f"❌ Failed to install {package}")
                    log_content.append(f"Error: {stderr[:200]}")
            
            # Save log
            if log_file_path:
                with open(log_file_path, 'a', encoding='utf-8') as f:
                    f.write("\n".join(log_content))
            
            return True, "Package installation completed.", "\n".join(log_content)
            
        except Exception as e:
            error_msg = f"❌ Error: {str(e)}"
            if log_file_path:
                with open(log_file_path, 'a', encoding='utf-8') as f:
                    f.write(error_msg)
            return False, f"Error: {str(e)}", error_msg

class ServerManager:
    def __init__(self):
        self.servers_file = 'servers.json'
        self.load_servers()
    
    def load_servers(self):
        if os.path.exists(self.servers_file):
            with open(self.servers_file, 'r') as f:
                self.servers = json.load(f)
        else:
            self.servers = {}
    
    def save_servers(self):
        with open(self.servers_file, 'w') as f:
            json.dump(self.servers, f, indent=4)
    
    def create_server(self, name, expiry_date, zip_file):
        server_id = str(uuid.uuid4())
        server_path = os.path.join(SERVERS_FOLDER, server_id)
        log_path = os.path.join(LOGS_FOLDER, server_id)
        os.makedirs(server_path, exist_ok=True)
        os.makedirs(log_path, exist_ok=True)
        
        # Extract ZIP file
        with zipfile.ZipFile(zip_file, 'r') as zip_ref:
            zip_ref.extractall(server_path)
        
        # Auto-install dependencies
        install_log_path = os.path.join(log_path, 'install.log')
        install_success, install_message, install_log = AutoInstaller.install_dependencies(
            server_path, 
            install_log_path
        )
        
        # Find main Python file
        main_file = self.find_main_file(server_path)
        
        # Save server info
        self.servers[server_id] = {
            'id': server_id,
            'name': name,
            'expiry_date': expiry_date,
            'path': server_path,
            'log_path': log_path,
            'main_file': main_file,
            'status': 'stopped',
            'port': self.get_available_port(),
            'created_at': datetime.now().isoformat(),
            'install_success': install_success,
            'install_message': install_message,
            'install_log_path': install_log_path
        }
        
        self.save_servers()
        return server_id
    
    def find_main_file(self, server_path):
        # Look for common Python entry points
        possible_files = ['app.py', 'main.py', 'server.py', 'run.py', 'application.py', 'index.py', 'wsgi.py']
        
        for file in possible_files:
            if os.path.exists(os.path.join(server_path, file)):
                return file
        
        # If no common file found, look for any Python file
        for root, dirs, files in os.walk(server_path):
            for file in files:
                if file.endswith('.py') and not file.startswith('.'):
                    return file
        
        return None
    
    def get_available_port(self):
        # Start from port 50010 and find an available one
        port = 50010
        while True:
            if not any(server.get('port') == port for server in self.servers.values()):
                return port
            port += 1
    
    def is_server_expired(self, server_id):
        if server_id not in self.servers:
            return True
        
        server = self.servers[server_id]
        try:
            expiry_date = datetime.fromisoformat(server['expiry_date'])
            return datetime.now() > expiry_date
        except:
            return True
    
    def get_python_command(self):
        """Get the correct Python command for the system"""
        if sys.platform.startswith('win'):
            return 'python'
        else:
            # Try python3 first, then python
            try:
                subprocess.check_call(['python3', '--version'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return 'python3'
            except:
                return 'python'
    
    def start_server(self, server_id):
        if server_id not in self.servers:
            return False, "Server not found"
        
        # Check if expired
        if self.is_server_expired(server_id):
            return False, "Server has expired. Please update the expiry date."
        
        server = self.servers[server_id]
        
        # Stop if already running
        self.stop_server(server_id)
        
        # Check if dependencies were installed successfully
        if not server.get('install_success', True):
            return False, f"Dependency installation failed: {server.get('install_message', 'Unknown error')}"
        
        server_path = server['path']
        main_file = server['main_file']
        
        if not main_file:
            return False, "No main Python file found in the server package."
        
        try:
            # Get correct Python command
            python_cmd = self.get_python_command()
            
            # Create log file
            log_file = open(os.path.join(server['log_path'], 'server.log'), 'a')
            log_file.write(f"\n{'='*50}\n")
            log_file.write(f"Server started at {datetime.now()}\n")
            log_file.write(f"Command: {python_cmd} {main_file}\n")
            log_file.write(f"{'='*50}\n")
            
            # Start the process
            process = subprocess.Popen(
                [python_cmd, main_file],
                stdout=log_file,
                stderr=log_file,
                cwd=server_path,
                shell=False,
                preexec_fn=os.setsid if os.name != 'nt' else None
            )
            
            # Store process info
            server_processes[server_id] = {
                'process': process,
                'log_file': log_file
            }
            
            server['status'] = 'running'
            server['started_at'] = datetime.now().isoformat()
            self.save_servers()
            
            # Wait a moment to see if process starts successfully
            time.sleep(3)
            if process.poll() is not None:
                # Process died immediately
                log_file.close()
                server['status'] = 'stopped'
                self.save_servers()
                
                # Read log file for error details
                with open(os.path.join(server['log_path'], 'server.log'), 'r') as f:
                    error_log = f.read()
                
                return False, f"Server failed to start. Check server logs for details."
            
            return True, "Server started successfully"
            
        except Exception as e:
            print(f"Error starting server: {e}")
            return False, f"Error starting server: {str(e)}"
    
    def stop_server(self, server_id):
        if server_id in server_processes:
            process_info = server_processes[server_id]
            process = process_info['process']
            log_file = process_info['log_file']
            
            try:
                if os.name == 'nt':
                    # Windows
                    process.terminate()
                else:
                    # Unix/Linux
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
                
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    if os.name == 'nt':
                        process.kill()
                    else:
                        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                    process.wait()
            except Exception as e:
                print(f"Error stopping server: {e}")
            finally:
                if log_file:
                    log_file.write(f"\n{'='*50}\n")
                    log_file.write(f"Server stopped at {datetime.now()}\n")
                    log_file.close()
            
            del server_processes[server_id]
        
        if server_id in self.servers:
            self.servers[server_id]['status'] = 'stopped'
            if 'started_at' in self.servers[server_id]:
                del self.servers[server_id]['started_at']
            self.save_servers()
        
        return True
    
    def restart_server(self, server_id):
        self.stop_server(server_id)
        time.sleep(2)
        return self.start_server(server_id)
    
    def update_expiry_date(self, server_id, new_date):
        if server_id in self.servers:
            self.servers[server_id]['expiry_date'] = new_date
            self.save_servers()
            return True
        return False
    
    def delete_server(self, server_id):
        if server_id in self.servers:
            self.stop_server(server_id)
            
            # Remove server files
            server_path = self.servers[server_id]['path']
            log_path = self.servers[server_id]['log_path']
            
            if os.path.exists(server_path):
                shutil.rmtree(server_path)
            if os.path.exists(log_path):
                shutil.rmtree(log_path)
            
            # Remove from servers list
            del self.servers[server_id]
            self.save_servers()
            
            return True
        return False
    
    def get_server_logs(self, server_id, lines=50):
        if server_id not in self.servers:
            return "Server not found"
        
        log_file_path = os.path.join(self.servers[server_id]['log_path'], 'server.log')
        
        if not os.path.exists(log_file_path):
            return "No logs available"
        
        try:
            with open(log_file_path, 'r') as f:
                all_lines = f.readlines()
                return ''.join(all_lines[-lines:])
        except Exception as e:
            return f"Error reading logs: {str(e)}"
    
    def get_install_logs(self, server_id):
        """Get dependency installation logs"""
        if server_id not in self.servers:
            return "Server not found"
        
        install_log_path = self.servers[server_id].get('install_log_path')
        if not install_log_path or not os.path.exists(install_log_path):
            return "No installation logs available"
        
        try:
            with open(install_log_path, 'r') as f:
                return f.read()
        except Exception as e:
            return f"Error reading installation logs: {str(e)}"
    
    def install_dependencies_now(self, server_id):
        """Manually install dependencies"""
        if server_id not in self.servers:
            return False, "Server not found", ""
        
        server_path = self.servers[server_id]['path']
        install_log_path = os.path.join(self.servers[server_id]['log_path'], 'install_manual.log')
        
        success, message, log_content = AutoInstaller.install_dependencies(
            server_path,
            install_log_path
        )
        
        # Update server info
        self.servers[server_id]['install_success'] = success
        self.servers[server_id]['install_message'] = message
        self.servers[server_id]['install_log_path'] = install_log_path
        self.save_servers()
        
        return success, message, log_content
    
    def install_specific_package(self, server_id, package_name):
        """Install a specific package"""
        if server_id not in self.servers:
            return False, "Server not found", ""
        
        server_path = self.servers[server_id]['path']
        install_log_path = os.path.join(self.servers[server_id]['log_path'], 'install_manual.log')
        
        success, message, log_content = AutoInstaller.check_and_install_packages(
            server_path,
            [package_name],
            install_log_path
        )
        
        return success, message, log_content
    
    def get_server_files(self, server_id):
        if server_id not in self.servers:
            return []
        
        server_path = self.servers[server_id]['path']
        files = []
        
        for root, dirs, filenames in os.walk(server_path):
            # Skip __pycache__ directories
            dirs[:] = [d for d in dirs if d != '__pycache__' and not d.startswith('.')]
            for filename in filenames:
                if not filename.startswith('.'):
                    file_path = os.path.join(root, filename)
                    relative_path = os.path.relpath(file_path, server_path)
                    files.append(relative_path)
        
        return files
    
    def get_file_content(self, server_id, file_path):
        if server_id not in self.servers:
            return None
        
        server_path = self.servers[server_id]['path']
        full_path = os.path.join(server_path, file_path)
        
        if os.path.exists(full_path) and os.path.isfile(full_path):
            try:
                with open(full_path, 'r', encoding='utf-8') as f:
                    return f.read()
            except:
                try:
                    with open(full_path, 'r', encoding='latin-1') as f:
                        return f.read()
                except:
                    return "Unable to read file content"
        
        return None
    
    def save_file_content(self, server_id, file_path, content):
        if server_id not in self.servers:
            return False
        
        server_path = self.servers[server_id]['path']
        full_path = os.path.join(server_path, file_path)
        
        if os.path.exists(full_path) and os.path.isfile(full_path):
            try:
                with open(full_path, 'w', encoding='utf-8') as f:
                    f.write(content)
                
                # Restart server if it's running
                if self.servers[server_id]['status'] == 'running':
                    self.restart_server(server_id)
                
                return True
            except Exception as e:
                print(f"Error saving file: {e}")
                return False
        
        return False
    
    def execute_command(self, server_id, command):
        """Execute a command in the server's directory"""
        if server_id not in self.servers:
            return False, "Server not found"
        
        server_path = self.servers[server_id]['path']
        
        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=server_path,
                capture_output=True,
                text=True,
                timeout=30
            )
            
            return True, {
                'stdout': result.stdout,
                'stderr': result.stderr,
                'returncode': result.returncode
            }
        except subprocess.TimeoutExpired:
            return False, "Command timed out"
        except Exception as e:
            return False, f"Error executing command: {str(e)}"

# Initialize server manager
server_manager = ServerManager()

# Background task to check for expired servers
def check_expired_servers():
    while True:
        try:
            for server_id, server in server_manager.servers.items():
                if server_manager.is_server_expired(server_id) and server['status'] == 'running':
                    print(f"Stopping expired server: {server['name']}")
                    server_manager.stop_server(server_id)
        except Exception as e:
            print(f"Error in expiry checker: {e}")
        
        time.sleep(30)  # Check every 30 seconds

# Start background thread
expiry_thread = threading.Thread(target=check_expired_servers, daemon=True)
expiry_thread.start()

# HTML Templates
INDEX_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Python Hosting Control Panel</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-color: #f8f9fa;
            --card-bg: #ffffff;
            --text-color: #212529;
            --border-color: #dee2e6;
            --primary-gradient: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            --secondary-gradient: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            --success-gradient: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);
            --warning-gradient: linear-gradient(135deg, #43e97b 0%, #38f9d7 100%);
            --danger-gradient: linear-gradient(135deg, #fa709a 0%, #fee140 100%);
        }

        [data-theme="dark"] {
            --bg-color: #121212;
            --card-bg: #1e1e1e;
            --text-color: #e9ecef;
            --border-color: #343a40;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-color);
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            transition: all 0.3s ease;
        }

        .navbar {
            background: var(--primary-gradient);
        }

        .card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 15px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
            transition: transform 0.3s ease;
            margin-bottom: 20px;
        }

        .card:hover {
            transform: translateY(-5px);
        }

        .server-card {
            border-left: 5px solid #667eea;
        }

        .status-running {
            border-left-color: #28a745 !important;
        }

        .status-stopped {
            border-left-color: #dc3545 !important;
        }

        .status-expired {
            border-left-color: #ffc107 !important;
        }

        .stats-card {
            background: var(--primary-gradient);
            color: white;
        }

        .btn-gradient {
            background: var(--primary-gradient);
            border: none;
            color: white;
        }

        .btn-gradient:hover {
            background: var(--secondary-gradient);
            color: white;
        }

        .btn-success-gradient {
            background: var(--success-gradient);
            border: none;
            color: white;
        }

        .btn-warning-gradient {
            background: var(--warning-gradient);
            border: none;
            color: white;
        }

        .btn-danger-gradient {
            background: var(--danger-gradient);
            border: none;
            color: white;
        }

        .progress {
            height: 10px;
            border-radius: 10px;
        }

        .terminal {
            background-color: #1e1e1e;
            color: #00ff00;
            font-family: 'Courier New', monospace;
            padding: 15px;
            border-radius: 5px;
            height: 400px;
            overflow-y: auto;
            white-space: pre-wrap;
        }

        .log-output {
            font-size: 12px;
            line-height: 1.4;
        }

        .theme-toggle {
            background: none;
            border: none;
            color: white;
            font-size: 1.2rem;
            cursor: pointer;
        }

        .dropdown-menu {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
        }

        .dropdown-item {
            color: var(--text-color);
        }

        .dropdown-item:hover {
            background-color: var(--border-color);
        }

        .file-editor {
            height: 400px;
            border: 1px solid var(--border-color);
            border-radius: 5px;
            font-family: 'Courier New', monospace;
            background-color: var(--card-bg);
            color: var(--text-color);
        }

        .search-replace-panel {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 5px;
            padding: 15px;
            margin-bottom: 15px;
        }

        .command-input {
            background-color: #1e1e1e;
            color: #00ff00;
            border: 1px solid #343a40;
            border-radius: 5px;
            font-family: 'Courier New', monospace;
        }

        .tab-content {
            border: 1px solid var(--border-color);
            border-top: none;
            border-radius: 0 0 5px 5px;
            padding: 15px;
            background-color: var(--card-bg);
        }

        .nav-tabs .nav-link {
            color: var(--text-color);
        }

        .nav-tabs .nav-link.active {
            background-color: var(--card-bg);
            border-color: var(--border-color) var(--border-color) var(--card-bg);
        }

        .file-list {
            max-height: 400px;
            overflow-y: auto;
        }

        .file-item {
            margin-bottom: 5px;
        }

        .three-dots {
            cursor: pointer;
            padding: 5px 10px;
            border-radius: 5px;
            transition: background-color 0.2s;
        }

        .three-dots:hover {
            background-color: var(--border-color);
        }

        .context-menu {
            position: absolute;
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 5px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            z-index: 1000;
            min-width: 150px;
        }

        .context-menu-item {
            padding: 8px 15px;
            cursor: pointer;
            border-bottom: 1px solid var(--border-color);
        }

        .context-menu-item:hover {
            background-color: var(--border-color);
        }

        .context-menu-item:last-child {
            border-bottom: none;
        }
    </style>
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark">
        <div class="container">
            <a class="navbar-brand" href="/">
                <i class="fas fa-server me-2"></i>
                NURROSUL FREE VPS
            </a>
            <div class="navbar-nav ms-auto">
                <button class="theme-toggle nav-link" id="themeToggle">
                    <i class="fas fa-moon"></i>
                </button>
                <a class="nav-link" href="/labib">
                    <i class="fas fa-plus me-1"></i>Create Server
                </a>
                <a class="nav-link" href="/NURROSUL">
                    <i class=" "></i> 
                </a>
            </div>
        </div>
    </nav>

    <div class="container mt-4">
        <div class="row">
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="card-body text-center">
                        <i class="fas fa-microchip fa-2x mb-2"></i>
                        <h5 id="cpu-usage">0%</h5
                        <p class="mb-0">NR</p>
                    </div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="card-body text-center">
                        <i class="fas fa-memory fa-2x mb-2"></i>
                        <h5 id="ram-usage">0%</h5>
                        <p class="mb-0">RAM Usage</p>
                    </div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="card-body text-center">
                        <i class="fas fa-play-circle fa-2x mb-2"></i>
                        <h5>{{ running_servers }}</h5>
                        <p class="mb-0">Running Servers</p>
                    </div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="card-body text-center">
                        <i class="fas fa-stop-circle fa-2x mb-2"></i>
                        <h5>{{ total_servers }}</h5>
                        <p class="mb-0">Total Servers</p>
                    </div>
                </div>
            </div>
        </div>

        <div class="row mt-4">
            <div class="col-12">
                <div class="card">
                    <div class="card-header d-flex justify-content-between align-items-center">
                        <h4 class="mb-0"><i class="fas fa-list me-2"></i>Your Servers</h4>
                        <a href="/labib" class="btn btn-gradient">
                            <i class="fas fa-plus me-1"></i>Create New FUCK Server
                        </a>
                    </div>
                    <div class="card-body">
                        {% if servers %}
                            <div class="row">
                                {% for server_id, server in servers.items() %}
                                    {% set is_expired = server_manager.is_server_expired(server_id) %}
                                    <div class="col-md-6 col-lg-4">
                                        <div class="card server-card 
                                            {% if server.status == 'running' %}status-running
                                            {% elif is_expired %}status-expired
                                            {% else %}status-stopped{% endif %}">
                                            <div class="card-body">
                                                <div class="d-flex justify-content-between align-items-start">
                                                    <h5 class="card-title">
                                                        <i class="fas fa-server me-2"></i>{{ server.name }}
                                                        {% if is_expired %}
                                                            <i class="fas fa-exclamation-triangle text-warning ms-1" title="Expired"></i>
                                                        {% endif %}
                                                    </h5>
                                                    <div class="dropdown">
                                                        <span class="three-dots" data-bs-toggle="dropdown">
                                                            <i class="fas fa-ellipsis-v"></i>
                                                        </span>
                                                        <ul class="dropdown-menu">
                                                            <li><a class="dropdown-item" href="/server/{{ server.id }}"><i class="fas fa-cog me-2"></i>Manage</a></li>
                                                            <li><a class="dropdown-item" href="/server/{{ server.id }}/dependencies"><i class="fas fa-boxes me-2"></i>Dependencies</a></li>
                                                            <li><a class="dropdown-item" href="#" onclick="showServerTerminal('{{ server.id }}')"><i class="fas fa-terminal me-2"></i>Terminal</a></li>
                                                            <li><a class="dropdown-item" href="#" onclick="showFileEditor('{{ server.id }}')"><i class="fas fa-code me-2"></i>File Editor</a></li>
                                                            <li><hr class="dropdown-divider"></li>
                                                            <li><a class="dropdown-item text-danger" href="#" onclick="deleteServer('{{ server.id }}')"><i class="fas fa-trash me-2"></i>Delete</a></li>
                                                        </ul>
                                                    </div>
                                                </div>
                                                <p class="card-text">
                                                    <small class="text-muted">
                                                        <i class="fas fa-calendar me-1"></i>
                                                        Expires: {{ server.expiry_date }}
                                                    </small>
                                                    <br>
                                                    <small class="text-muted">
                                                        <i class="fas fa-network-wired me-1"></i>
                                                        Port: {{ server.port }}
                                                    </small>
                                                    <br>
                                                    <span class="badge 
                                                        {% if server.status == 'running' %}bg-success
                                                        {% elif is_expired %}bg-warning
                                                        {% else %}bg-danger{% endif %}">
                                                        {% if server.status == 'running' %}Running
                                                        {% elif is_expired %}Expired
                                                        {% else %}Stopped{% endif %}
                                                    </span>
                                                </p>
                                                <div class="btn-group w-100">
                                                    <a href="/server/{{ server.id }}" class="btn btn-outline-primary btn-sm">
                                                        <i class="fas fa-cog"></i>
                                                    </a>
                                                    {% if server.status == 'running' %}
                                                        <button onclick="stopServer('{{ server.id }}')" class="btn btn-outline-danger btn-sm">
                                                            <i class="fas fa-stop"></i>
                                                        </button>
                                                        <button onclick="restartServer('{{ server.id }}')" class="btn btn-outline-warning btn-sm">
                                                            <i class="fas fa-redo"></i>
                                                        </button>
                                                    {% else %}
                                                        {% if is_expired %}
                                                            <button onclick="showExpiryModal('{{ server.id }}')" class="btn btn-outline-warning btn-sm">
                                                                <i class="fas fa-calendar-plus"></i>
                                                            </button>
                                                        {% else %}
                                                            <button onclick="startServer('{{ server.id }}')" class="btn btn-outline-success btn-sm">
                                                                <i class="fas fa-play"></i>
                                                            </button>
                                                        {% endif %}
                                                    {% endif %}
                                                </div>
                                            </div>
                                        </div>
                                    </div>
                                {% endfor %}
                            </div>
                        {% else %}
                            <div class="text-center py-5">
                                <i class="fas fa-server fa-4x text-muted mb-3"></i>
                                <h4 class="text-muted">No servers yet</h4>
                                <p class="text-muted">POWER BY NR TEAM</p>
                                <a href="/labib" class="btn btn-gradient">
                                    <i class="fas fa-plus me-1"></i>Create Your FUCK Server
                                </a>
                            </div>
                        {% endif %}
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- Expiry Modal -->
    <div class="modal fade" id="expiryModal" tabindex="-1">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">Update Expiry Date</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <p>This server has expired. Please update the expiry date to start it.</p>
                    <div class="mb-3">
                        <label for="modal-expiry-date" class="form-label">New Expiry Date:</label>
                        <input type="date" id="modal-expiry-date" class="form-control">
                    </div>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                    <button type="button" class="btn btn-primary" onclick="updateExpiryFromModal()">Update & Start</button>
                </div>
            </div>
        </div>
    </div>

    <!-- Server Terminal Modal -->
    <div class="modal fade" id="serverTerminalModal" tabindex="-1">
        <div class="modal-dialog modal-xl">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">Server Terminal - <span id="terminal-server-name"></span></h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <div class="terminal" id="terminal-output" style="height: 400px;"></div>
                    <div class="input-group mt-3">
                        <input type="text" class="form-control command-input" id="terminal-command" placeholder="Enter command...">
                        <button class="btn btn-gradient" onclick="executeTerminalCommand()">
                            <i class="fas fa-play"></i> Execute
                        </button>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- File Editor Modal -->
    <div class="modal fade" id="fileEditorModal" tabindex="-1">
        <div class="modal-dialog modal-xl">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">File Editor - <span id="editor-server-name"></span></h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <div class="row">
                        <div class="col-md-3">
                            <div class="card">
                                <div class="card-header">
                                    <h6 class="mb-0">Files</h6>
                                </div>
                                <div class="card-body file-list" id="modal-file-tree"></div>
                            </div>
                        </div>
                        <div class="col-md-9">
                            <div class="search-replace-panel" id="search-replace-panel" style="display: none;">
                                <div class="row">
                                    <div class="col-md-5">
                                        <label class="form-label">Search:</label>
                                        <input type="text" class="form-control" id="search-text">
                                    </div>
                                    <div class="col-md-5">
                                        <label class="form-label">Replace with:</label>
                                        <input type="text" class="form-control" id="replace-text">
                                    </div>
                                    <div class="col-md-2 d-flex align-items-end">
                                        <div class="btn-group w-100">
                                            <button class="btn btn-sm btn-primary" onclick="replaceAll()">Replace All</button>
                                            <button class="btn btn-sm btn-success" onclick="replaceAndFind()">Replace & Find</button>
                                            <button class="btn btn-sm btn-secondary" onclick="findNext()">Find Next</button>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="mb-3">
                                <div class="d-flex justify-content-between align-items-center mb-2">
                                    <label class="form-label mb-0">File: <span id="modal-current-file">None</span></label>
                                    <div class="btn-group">
                                        <button class="btn btn-sm btn-outline-primary" onclick="toggleSearchPanel()">
                                            <i class="fas fa-search me-1"></i>Search & Replace
                                        </button>
                                        <button class="btn btn-sm btn-outline-success" onclick="saveModalFile()">
                                            <i class="fas fa-save me-1"></i>Save
                                        </button>
                                    </div>
                                </div>
                                <textarea id="modal-file-content" class="form-control file-editor" placeholder="Select a file to edit"></textarea>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        let currentServerId = null;
        let currentTerminalServerId = null;
        let currentEditorServerId = null;
        let currentSearchIndex = -1;

        // Theme toggle
        const themeToggle = document.getElementById('themeToggle');
        const currentTheme = localStorage.getItem('theme') || 'light';
        
        document.documentElement.setAttribute('data-theme', currentTheme);
        updateThemeIcon(currentTheme);

        themeToggle.addEventListener('click', () => {
            const newTheme = currentTheme === 'light' ? 'dark' : 'light';
            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
            updateThemeIcon(newTheme);
        });

        function updateThemeIcon(theme) {
            const icon = themeToggle.querySelector('i');
            icon.className = theme === 'light' ? 'fas fa-moon' : 'fas fa-sun';
        }

        function startServer(serverId) {
            fetch(`/server/${serverId}/start`)
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        location.reload();
                    } else {
                        alert('Failed to start server: ' + data.message);
                    }
                });
        }

        function stopServer(serverId) {
            fetch(`/server/${serverId}/stop`)
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        location.reload();
                    }
                });
        }

        function restartServer(serverId) {
            fetch(`/server/${serverId}/restart`)
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        location.reload();
                    } else {
                        alert('Failed to restart server: ' + data.message);
                    }
                });
        }

        function deleteServer(serverId) {
            if (confirm('Are you sure you want to delete this server? This action cannot be undone.')) {
                fetch(`/server/${serverId}/delete`, { method: 'POST' })
                    .then(response => response.json())
                    .then(data => {
                        if (data.success) {
                            location.reload();
                        }
                    });
            }
        }

        function showExpiryModal(serverId) {
            currentServerId = serverId;
            // Set default date to tomorrow
            const tomorrow = new Date();
            tomorrow.setDate(tomorrow.getDate() + 1);
            document.getElementById('modal-expiry-date').value = tomorrow.toISOString().split('T')[0];
            
            const modal = new bootstrap.Modal(document.getElementById('expiryModal'));
            modal.show();
        }

        function updateExpiryFromModal() {
            if (!currentServerId) return;
            
            const newDate = document.getElementById('modal-expiry-date').value;
            const formData = new FormData();
            formData.append('new_date', newDate);

            fetch(`/server/${currentServerId}/update_expiry`, {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    // Close modal and start server
                    const modal = bootstrap.Modal.getInstance(document.getElementById('expiryModal'));
                    modal.hide();
                    startServer(currentServerId);
                } else {
                    alert('Failed to update expiry date');
                }
            });
        }

        function showServerTerminal(serverId) {
            currentTerminalServerId = serverId;
            const serverName = document.querySelector(`[href="/server/${serverId}"]`).closest('.card').querySelector('.card-title').textContent.trim();
            document.getElementById('terminal-server-name').textContent = serverName;
            
            loadTerminalLogs();
            const modal = new bootstrap.Modal(document.getElementById('serverTerminalModal'));
            modal.show();
        }

        function showFileEditor(serverId) {
            currentEditorServerId = serverId;
            const serverName = document.querySelector(`[href="/server/${serverId}"]`).closest('.card').querySelector('.card-title').textContent.trim();
            document.getElementById('editor-server-name').textContent = serverName;
            
            loadModalFiles();
            const modal = new bootstrap.Modal(document.getElementById('fileEditorModal'));
            modal.show();
        }

        function loadTerminalLogs() {
            if (!currentTerminalServerId) return;
            
            fetch(`/server/${currentTerminalServerId}/logs`)
                .then(response => response.json())
                .then(data => {
                    const terminal = document.getElementById('terminal-output');
                    if (data.logs) {
                        terminal.textContent = data.logs;
                        terminal.scrollTop = terminal.scrollHeight;
                    } else {
                        terminal.textContent = 'No logs available';
                    }
                });
        }

        function executeTerminalCommand() {
            if (!currentTerminalServerId) return;
            
            const command = document.getElementById('terminal-command').value;
            if (!command.trim()) return;

            fetch(`/server/${currentTerminalServerId}/execute`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ command: command })
            })
            .then(response => response.json())
            .then(data => {
                const terminal = document.getElementById('terminal-output');
                terminal.textContent += `\n$ ${command}\n`;
                if (data.success) {
                    terminal.textContent += data.result.stdout || '';
                    if (data.result.stderr) {
                        terminal.textContent += `\nError: ${data.result.stderr}`;
                    }
                } else {
                    terminal.textContent += `Error: ${data.message}`;
                }
                terminal.scrollTop = terminal.scrollHeight;
                document.getElementById('terminal-command').value = '';
            });
        }

        function loadModalFiles() {
            if (!currentEditorServerId) return;
            
            fetch(`/server/${currentEditorServerId}/files`)
                .then(response => response.json())
                .then(data => {
                    const fileTree = document.getElementById('modal-file-tree');
                    fileTree.innerHTML = '';
                    
                    if (data.files && data.files.length > 0) {
                        data.files.forEach(file => {
                            const fileElement = document.createElement('div');
                            fileElement.className = 'file-item mb-1';
                            const escapedFile = file.replace(/'/g, "\\'");
                            fileElement.innerHTML = `
                                <button class="btn btn-sm btn-outline-primary w-100 text-start" onclick="loadModalFile('${escapedFile}')">
                                    <i class="fas fa-file me-1"></i>${file}
                                </button>
                            `;
                            fileTree.appendChild(fileElement);
                        });
                    } else {
                        fileTree.innerHTML = '<p class="text-muted">No files found</p>';
                    }
                });
        }

        function loadModalFile(filePath) {
            if (!currentEditorServerId) return;
            
            fetch(`/server/${currentEditorServerId}/file/${encodeURIComponent(filePath)}`)
                .then(response => response.json())
                .then(data => {
                    document.getElementById('modal-current-file').textContent = filePath;
                    if (data.content) {
                        document.getElementById('modal-file-content').value = data.content;
                    } else {
                        document.getElementById('modal-file-content').value = 'Error loading file content';
                    }
                    currentSearchIndex = -1;
                });
        }

        function saveModalFile() {
            if (!currentEditorServerId) return;
            
            const filePath = document.getElementById('modal-current-file').textContent;
            if (filePath === 'None') return;
            
            const content = document.getElementById('modal-file-content').value;
            const formData = new FormData();
            formData.append('content', content);

            fetch(`/server/${currentEditorServerId}/file/${encodeURIComponent(filePath)}`, {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showNotification('File saved successfully!', 'success');
                } else {
                    showNotification('Failed to save file', 'error');
                }
            });
        }

        function toggleSearchPanel() {
            const panel = document.getElementById('search-replace-panel');
            panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
        }

        function findNext() {
            const searchText = document.getElementById('search-text').value;
            if (!searchText) return;
            
            const content = document.getElementById('modal-file-content');
            const text = content.value;
            const index = text.toLowerCase().indexOf(searchText.toLowerCase(), currentSearchIndex + 1);
            
            if (index !== -1) {
                content.focus();
                content.setSelectionRange(index, index + searchText.length);
                currentSearchIndex = index;
            } else {
                showNotification('No more matches found', 'warning');
                currentSearchIndex = -1;
            }
        }

        function replaceAll() {
            const searchText = document.getElementById('search-text').value;
            const replaceText = document.getElementById('replace-text').value;
            if (!searchText) return;
            
            const content = document.getElementById('modal-file-content');
            const newContent = content.value.replace(new RegExp(searchText, 'gi'), replaceText);
            content.value = newContent;
            showNotification('All occurrences replaced', 'success');
        }

        function replaceAndFind() {
            const searchText = document.getElementById('search-text').value;
            const replaceText = document.getElementById('replace-text').value;
            if (!searchText) return;
            
            const content = document.getElementById('modal-file-content');
            const text = content.value;
            
            if (currentSearchIndex !== -1) {
                const before = text.substring(0, currentSearchIndex);
                const after = text.substring(currentSearchIndex + searchText.length);
                content.value = before + replaceText + after;
                content.setSelectionRange(currentSearchIndex, currentSearchIndex + replaceText.length);
            }
            
            findNext();
        }

        function showNotification(message, type) {
            // Create notification element
            const notification = document.createElement('div');
            notification.className = `alert alert-${type === 'success' ? 'success' : type === 'error' ? 'danger' : 'warning'} alert-dismissible fade show`;
            notification.innerHTML = `
                ${message}
                <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
            `;
            
            // Add to page
            document.body.appendChild(notification);
            
            // Auto remove after 3 seconds
            setTimeout(() => {
                if (notification.parentNode) {
                    notification.parentNode.removeChild(notification);
                }
            }, 3000);
        }

        // Update system stats
        function updateStats() {
            fetch('/system_stats')
                .then(response => response.json())
                .then(data => {
                    document.getElementById('cpu-usage').textContent = data.cpu_percent + '%';
                    document.getElementById('ram-usage').textContent = data.ram_usage + '%';
                });
        }

        // Update stats every 5 seconds
        setInterval(updateStats, 5000);
        updateStats();

        // Terminal command input handler
        document.getElementById('terminal-command').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') {
                executeTerminalCommand();
            }
        });
    </script>
</body>
</html>
'''

CREATE_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Create Server - Python Hosting</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-color: #f8f9fa;
            --card-bg: #ffffff;
            --text-color: #212529;
            --border-color: #dee2e6;
            --primary-gradient: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        }

        [data-theme="dark"] {
            --bg-color: #121212;
            --card-bg: #1e1e1e;
            --text-color: #e9ecef;
            --border-color: #343a40;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-color);
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        }
        .navbar {
            background: var(--primary-gradient);
        }
        .card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 15px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
        }
        .btn-gradient {
            background: var(--primary-gradient);
            border: none;
            color: white;
        }
        .btn-gradient:hover {
            background: linear-gradient(135deg, #764ba2 0%, #667eea 100%);
            color: white;
        }
    </style>
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark">
        <div class="container">
            <a class="navbar-brand" href="/">
                <i class="fas fa-server me-2"></i>
                SERVER  Control Panel
            </a>
            <div class="navbar-nav ms-auto">
                <button class="theme-toggle nav-link" id="themeToggle">
                    <i class="fas fa-moon"></i>
                </button>
                <a class="nav-link" href="/">
                    <i class="fas fa-arrow-left me-1"></i>Back to Dashboard
                </a>
            </div>
        </div>
    </nav>

    <div class="container mt-4">
        <div class="row justify-content-center">
            <div class="col-md-8">
                <div class="card">
                    <div class="card-header">
                        <h4 class="mb-0"><i class="fas fa-plus-circle me-2"></i>Create New FUCK Server</h4>
                    </div>
                    <div class="card-body">
                        <form method="POST" enctype="multipart/form-data">
                            <div class="mb-3">
                                <label for="name" class="form-label">Server Name</label>
                                <input type="text" class="form-control" id="name" name="name" required 
                                       placeholder="Enter a unique name for your server">
                            </div>
                            
                            <div class="mb-3">
                                <label for="expiry_date" class="form-label">Expiry Date</label>
                                <input type="date" class="form-control" id="expiry_date" name="expiry_date" 
                                       value="{{ default_expiry }}" required>
                                <div class="form-text">
                                    The server will automatically stop when this date is reached.
                                </div>
                            </div>
                            
                            <div class="mb-3">
                                <label for="zip_file" class="form-label">ZIP File</label>
                                <input type="file" class="form-control" id="zip_file" name="zip_file" 
                                       accept=".zip" required>
                                <div class="form-text">
                                    Upload a ZIP file containing your Python application. The main file should be named 
                                    app.py, main.py, server.py, or similar.
                                    <br><strong>Auto-install:</strong> If you include a requirements.txt file, 
                                    dependencies will be automatically installed.
                                </div>
                            </div>
                            
                            <div class="alert alert-info">
                                <h6><i class="fas fa-info-circle me-2"></i>Requirements:</h6>
                                <ul class="mb-0">
                                    <li>ZIP file must contain your Python application</li>
                                    <li>Main file should be named app.py, main.py, etc.</li>
                                    <li>Include requirements.txt for auto dependency installation</li>
                                    <li>Application should run on the specified port</li>
                                    <li>Server will automatically stop when expired</li>
                                </ul>
                            </div>
                            
                            <div class="d-grid gap-2">
                                <button type="submit" class="btn btn-gradient btn-lg">
                                    <i class="fas fa-plus me-2"></i>Create Server
                                </button>
                                <a href="/" class="btn btn-outline-secondary">Cancel</a>
                            </div>
                        </form>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        // Theme toggle
        const themeToggle = document.getElementById('themeToggle');
        const currentTheme = localStorage.getItem('theme') || 'light';
        
        document.documentElement.setAttribute('data-theme', currentTheme);
        updateThemeIcon(currentTheme);

        themeToggle.addEventListener('click', () => {
            const newTheme = currentTheme === 'light' ? 'dark' : 'light';
            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
            updateThemeIcon(newTheme);
        });

        function updateThemeIcon(theme) {
            const icon = themeToggle.querySelector('i');
            icon.className = theme === 'light' ? 'fas fa-moon' : 'fas fa-sun';
        }
    </script>
</body>
</html>
'''

SERVER_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ server.name }} - Python Hosting</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-color: #f8f9fa;
            --card-bg: #ffffff;
            --text-color: #212529;
            --border-color: #dee2e6;
            --primary-gradient: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            --secondary-gradient: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            --success-gradient: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);
            --warning-gradient: linear-gradient(135deg, #43e97b 0%, #38f9d7 100%);
            --danger-gradient: linear-gradient(135deg, #fa709a 0%, #fee140 100%);
        }

        [data-theme="dark"] {
            --bg-color: #121212;
            --card-bg: #1e1e1e;
            --text-color: #e9ecef;
            --border-color: #343a40;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-color);
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            transition: all 0.3s ease;
        }
        .navbar {
            background: var(--primary-gradient);
        }
        .card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 15px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
            margin-bottom: 20px;
        }
        .btn-gradient {
            background: var(--primary-gradient);
            border: none;
            color: white;
        }
        .btn-gradient:hover {
            background: var(--secondary-gradient);
            color: white;
        }
        .file-editor {
            height: 400px;
            border: 1px solid var(--border-color);
            border-radius: 5px;
            font-family: 'Courier New', monospace;
            background-color: var(--card-bg);
            color: var(--text-color);
        }
        .file-list {
            max-height: 400px;
            overflow-y: auto;
        }
        .progress {
            height: 10px;
            border-radius: 10px;
        }
        .file-item {
            margin-bottom: 5px;
        }
        .terminal {
            background-color: #1e1e1e;
            color: #00ff00;
            font-family: 'Courier New', monospace;
            padding: 15px;
            border-radius: 5px;
            height: 300px;
            overflow-y: auto;
            white-space: pre-wrap;
            font-size: 12px;
            line-height: 1.4;
        }
        .tab-content {
            border: 1px solid var(--border-color);
            border-top: none;
            border-radius: 0 0 5px 5px;
            padding: 15px;
            background-color: var(--card-bg);
        }
        .nav-tabs .nav-link {
            color: var(--text-color);
        }
        .nav-tabs .nav-link.active {
            background-color: var(--card-bg);
            border-color: var(--border-color) var(--border-color) var(--card-bg);
        }
        .search-replace-panel {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 5px;
            padding: 15px;
            margin-bottom: 15px;
        }
        .command-input {
            background-color: #1e1e1e;
            color: #00ff00;
            border: 1px solid #343a40;
            border-radius: 5px;
            font-family: 'Courier New', monospace;
        }
        .theme-toggle {
            background: none;
            border: none;
            color: white;
            font-size: 1.2rem;
            cursor: pointer;
        }
    </style>
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark">
        <div class="container">
            <a class="navbar-brand" href="/">
                <i class="fas fa-server me-2"></i>
                SERVER  Control Panel
            </a>
            <div class="navbar-nav ms-auto">
                <button class="theme-toggle nav-link" id="themeToggle">
                    <i class="fas fa-moon"></i>
                </button>
                <a class="nav-link" href="/">
                    <i class="fas fa-arrow-left me-1"></i>Back to Dashboard
                </a>
            </div>
        </div>
    </nav>

    <div class="container mt-4">
        <div class="row">
            <div class="col-md-8">
                <div class="card">
                    <div class="card-header d-flex justify-content-between align-items-center">
                        <h4 class="mb-0">
                            <i class="fas fa-server me-2"></i>{{ server.name }}
                            {% if is_expired %}
                                <span class="badge bg-warning ms-2">Expired</span>
                            {% endif %}
                        </h4>
                        <span class="badge 
                            {% if server.status == 'running' %}bg-success
                            {% elif is_expired %}bg-warning
                            {% else %}bg-danger{% endif %}">
                            {% if server.status == 'running' %}Running
                            {% elif is_expired %}Expired
                            {% else %}Stopped{% endif %}
                        </span>
                    </div>
                    <div class="card-body">
                        <div class="row mb-3">
                            <div class="col-md-6">
                                <strong><i class="fas fa-calendar me-2"></i>Expiry Date:</strong>
                                <span id="expiry-display">{{ server.expiry_date }}</span>
                                <button class="btn btn-sm btn-outline-primary ms-2" onclick="showExpiryEditor()">
                                    <i class="fas fa-edit"></i>
                                </button>
                                <div id="expiry-editor" class="input-group mt-2" style="display: none;">
                                    <input type="date" id="new-expiry" class="form-control" value="{{ server.expiry_date }}">
                                    <button class="btn btn-success" onclick="updateExpiry()">
                                        <i class="fas fa-check"></i>
                                    </button>
                                    <button class="btn btn-secondary" onclick="hideExpiryEditor()">
                                        <i class="fas fa-times"></i>
                                    </button>
                                </div>
                            </div>
                            <div class="col-md-6">
                                <strong><i class="fas fa-network-wired me-2"></i>Port:</strong> {{ server.port }}
                            </div>
                        </div>

                        <!-- Dependency Status -->
                        <div class="row mb-3">
                            <div class="col-md-12">
                                {% if server.install_success %}
                                    <div class="alert alert-success">
                                        <i class="fas fa-check-circle me-2"></i>
                                        <strong>Dependencies:</strong> {{ server.install_message }}
                                        <a href="/server/{{ server.id }}/dependencies" class="btn btn-sm btn-outline-success float-end">
                                            <i class="fas fa-boxes me-1"></i>Manage Dependencies
                                        </a>
                                    </div>
                                {% else %}
                                    <div class="alert alert-danger">
                                        <i class="fas fa-exclamation-circle me-2"></i>
                                        <strong>Dependencies Failed:</strong> {{ server.install_message }}
                                        <a href="/server/{{ server.id }}/dependencies" class="btn btn-sm btn-outline-danger float-end">
                                            <i class="fas fa-redo me-1"></i>Fix Dependencies
                                        </a>
                                    </div>
                                {% endif %}
                            </div>
                        </div>

                        <div class="btn-group w-100 mb-4">
                            {% if server.status == 'running' %}
                                <button onclick="stopServer()" class="btn btn-danger">
                                    <i class="fas fa-stop me-2"></i>Stop Server
                                </button>
                                <button onclick="restartServer()" class="btn btn-warning">
                                    <i class="fas fa-redo me-2"></i>Restart Server
                                </button>
                            {% else %}
                                {% if is_expired %}
                                    <button onclick="updateAndStart()" class="btn btn-warning">
                                        <i class="fas fa-calendar-plus me-2"></i>Update Expiry & Start
                                    </button>
                                {% else %}
                                    <button onclick="startServer()" class="btn btn-success">
                                        <i class="fas fa-play me-2"></i>Start Server
                                    </button>
                                {% endif %}
                            {% endif %}
                            <button onclick="deleteServer()" class="btn btn-outline-danger">
                                <i class="fas fa-trash me-2"></i>Delete Server
                            </button>
                        </div>

                        <div class="row">
                            <div class="col-md-6">
                                <div class="card">
                                    <div class="card-header">
                                        <h6 class="mb-0"><i class="fas fa-tachometer-alt me-2"></i>CPU Usage</h6>
                                    </div>
                                    <div class="card-body">
                                        <h3 id="server-cpu">0%</h3>
                                        <div class="progress">
                                            <div id="server-cpu-bar" class="progress-bar" role="progressbar" style="width: 0%"></div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="col-md-6">
                                <div class="card">
                                    <div class="card-header">
                                        <h6 class="mb-0"><i class="fas fa-memory me-2"></i>RAM Usage</h6>
                                    </div>
                                    <div class="card-body">
                                        <h3 id="server-ram">0%</h3>
                                        <div class="progress">
                                            <div id="server-ram-bar" class="progress-bar" role="progressbar" style="width: 0%"></div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Tabs for Terminal and File Editor -->
                <div class="card">
                    <div class="card-header">
                        <ul class="nav nav-tabs card-header-tabs" id="serverTabs" role="tablist">
                            <li class="nav-item" role="presentation">
                                <button class="nav-link active" id="terminal-tab" data-bs-toggle="tab" data-bs-target="#terminal" type="button" role="tab">
                                    <i class="fas fa-terminal me-2"></i>Terminal
                                </button>
                            </li>
                            <li class="nav-item" role="presentation">
                                <button class="nav-link" id="logs-tab" data-bs-toggle="tab" data-bs-target="#logs" type="button" role="tab">
                                    <i class="fas fa-scroll me-2"></i>Logs
                                </button>
                            </li>
                            <li class="nav-item" role="presentation">
                                <button class="nav-link" id="files-tab" data-bs-toggle="tab" data-bs-target="#files" type="button" role="tab">
                                    <i class="fas fa-code me-2"></i>File Editor
                                </button>
                            </li>
                        </ul>
                    </div>
                    <div class="tab-content">
                        <div class="tab-pane fade show active" id="terminal" role="tabpanel">
                            <div class="terminal" id="terminal-output" style="height: 400px;">Loading terminal...</div>
                            <div class="input-group mt-3">
                                <input type="text" class="form-control command-input" id="terminal-command" placeholder="Enter command...">
                                <button class="btn btn-gradient" onclick="executeTerminalCommand()">
                                    <i class="fas fa-play"></i> Execute
                                </button>
                            </div>
                        </div>
                        <div class="tab-pane fade" id="logs" role="tabpanel">
                            <div class="d-flex justify-content-between align-items-center mb-3">
                                <h6 class="mb-0">Server Logs</h6>
                                <button onclick="refreshLogs()" class="btn btn-sm btn-outline-primary">
                                    <i class="fas fa-sync-alt me-1"></i>Refresh
                                </button>
                            </div>
                            <div class="terminal" id="logs-output">
                                Loading logs...
                            </div>
                        </div>
                        <div class="tab-pane fade" id="files" role="tabpanel">
                            <div class="search-replace-panel" id="search-replace-panel" style="display: none;">
                                <div class="row">
                                    <div class="col-md-5">
                                        <label class="form-label">Search:</label>
                                        <input type="text" class="form-control" id="search-text">
                                    </div>
                                    <div class="col-md-5">
                                        <label class="form-label">Replace with:</label>
                                        <input type="text" class="form-control" id="replace-text">
                                    </div>
                                    <div class="col-md-2 d-flex align-items-end">
                                        <div class="btn-group w-100">
                                            <button class="btn btn-sm btn-primary" onclick="replaceAll()">Replace All</button>
                                            <button class="btn btn-sm btn-success" onclick="replaceAndFind()">Replace & Find</button>
                                            <button class="btn btn-sm btn-secondary" onclick="findNext()">Find Next</button>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="row">
                                <div class="col-md-4">
                                    <div class="file-list card">
                                        <div class="card-header">
                                            <h6 class="mb-0">Files</h6>
                                        </div>
                                        <div class="card-body">
                                            <div id="file-tree"></div>
                                        </div>
                                    </div>
                                </div>
                                <div class="col-md-8">
                                    <div class="mb-3">
                                        <div class="d-flex justify-content-between align-items-center mb-2">
                                            <label class="form-label mb-0">Selected File: <span id="current-file">None</span></label>
                                            <div class="btn-group">
                                                <button class="btn btn-sm btn-outline-primary" onclick="toggleSearchPanel()">
                                                    <i class="fas fa-search me-1"></i>Search & Replace
                                                </button>
                                                <button class="btn btn-sm btn-outline-success" onclick="saveFile()" id="save-btn" disabled>
                                                    <i class="fas fa-save me-1"></i>Save Changes
                                                </button>
                                            </div>
                                        </div>
                                        <textarea id="file-content" class="form-control file-editor" placeholder="Select a file to edit"></textarea>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <div class="col-md-4">
                <div class="card">
                    <div class="card-header">
                        <h5 class="mb-0"><i class="fas fa-info-circle me-2"></i>Server Information</h5>
                    </div>
                    <div class="card-body">
                        <p><strong>ID:</strong> {{ server.id }}</p>
                        <p><strong>Created:</strong> {{ server.created_at[:10] }}</p>
                        <p><strong>Main File:</strong> {{ server.main_file or 'Not found' }}</p>
                        <p><strong>Path:</strong> {{ server.path }}</p>
                        
                        {% if is_expired %}
                        <div class="alert alert-warning">
                            <i class="fas fa-exclamation-triangle me-2"></i>
                            This server has expired. Update the expiry date to start it.
                        </div>
                        {% elif server.status == 'running' %}
                        <div class="alert alert-success">
                            <i class="fas fa-check-circle me-2"></i>
                            Server is currently running and accessible.
                        </div>
                        {% else %}
                        <div class="alert alert-danger">
                            <i class="fas fa-stop-circle me-2"></i>
                            Server is stopped. Click start to run it.
                        </div>
                        {% endif %}
                        
                        <div class="d-grid gap-2 mt-3">
                            <a href="/server/{{ server.id }}/dependencies" class="btn btn-info">
                                <i class="fas fa-boxes me-2"></i>Manage Dependencies
                            </a>
                            <a href="/server/{{ server.id }}/install_logs" class="btn btn-outline-info" target="_blank">
                                <i class="fas fa-scroll me-2"></i>View Installation Logs
                            </a>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        const serverId = '{{ server.id }}';
        let currentFile = null;
        let currentSearchIndex = -1;

        // Theme toggle
        const themeToggle = document.getElementById('themeToggle');
        const currentTheme = localStorage.getItem('theme') || 'light';
        
        document.documentElement.setAttribute('data-theme', currentTheme);
        updateThemeIcon(currentTheme);

        themeToggle.addEventListener('click', () => {
            const newTheme = currentTheme === 'light' ? 'dark' : 'light';
            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
            updateThemeIcon(newTheme);
        });

        function updateThemeIcon(theme) {
            const icon = themeToggle.querySelector('i');
            icon.className = theme === 'light' ? 'fas fa-moon' : 'fas fa-sun';
        }

        function startServer() {
            fetch(`/server/${serverId}/start`)
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        location.reload();
                    } else {
                        alert('Failed to start server: ' + data.message);
                    }
                });
        }

        function stopServer() {
            fetch(`/server/${serverId}/stop`)
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        location.reload();
                    }
                });
        }

        function restartServer() {
            fetch(`/server/${serverId}/restart`)
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        location.reload();
                    } else {
                        alert('Failed to restart server: ' + data.message);
                    }
                });
        }

        function deleteServer() {
            if (confirm('Are you sure you want to delete this server? This action cannot be undone.')) {
                fetch(`/server/${serverId}/delete`, { method: 'POST' })
                    .then(response => response.json())
                    .then(data => {
                        if (data.success) {
                            window.location.href = '/';
                        }
                    });
            }
        }

        function updateAndStart() {
            // Set tomorrow as default
            const tomorrow = new Date();
            tomorrow.setDate(tomorrow.getDate() + 1);
            const newDate = tomorrow.toISOString().split('T')[0];
            
            const formData = new FormData();
            formData.append('new_date', newDate);

            fetch(`/server/${serverId}/update_expiry`, {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    startServer();
                } else {
                    alert('Failed to update expiry date');
                }
            });
        }

        function showExpiryEditor() {
            document.getElementById('expiry-display').style.display = 'none';
            document.getElementById('expiry-editor').style.display = 'flex';
        }

        function hideExpiryEditor() {
            document.getElementById('expiry-display').style.display = 'block';
            document.getElementById('expiry-editor').style.display = 'none';
        }

        function updateExpiry() {
            const newDate = document.getElementById('new-expiry').value;
            const formData = new FormData();
            formData.append('new_date', newDate);

            fetch(`/server/${serverId}/update_expiry`, {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    document.getElementById('expiry-display').textContent = newDate;
                    hideExpiryEditor();
                    location.reload();
                } else {
                    alert('Failed to update expiry date');
                }
            });
        }

        // Terminal functions
        function executeTerminalCommand() {
            const command = document.getElementById('terminal-command').value;
            if (!command.trim()) return;

            fetch(`/server/${serverId}/execute`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ command: command })
            })
            .then(response => response.json())
            .then(data => {
                const terminal = document.getElementById('terminal-output');
                terminal.textContent += `\n$ ${command}\n`;
                if (data.success) {
                    terminal.textContent += data.result.stdout || '';
                    if (data.result.stderr) {
                        terminal.textContent += `\nError: ${data.result.stderr}`;
                    }
                } else {
                    terminal.textContent += `Error: ${data.message}`;
                }
                terminal.scrollTop = terminal.scrollHeight;
                document.getElementById('terminal-command').value = '';
            });
        }

        // Load terminal logs
        function loadLogs() {
            fetch(`/server/${serverId}/logs`)
                .then(response => response.json())
                .then(data => {
                    const logsOutput = document.getElementById('logs-output');
                    if (data.logs) {
                        logsOutput.textContent = data.logs;
                        logsOutput.scrollTop = logsOutput.scrollHeight;
                    } else {
                        logsOutput.textContent = 'No logs available';
                    }
                })
                .catch(error => {
                    console.error('Error loading logs:', error);
                    document.getElementById('logs-output').textContent = 'Error loading logs';
                });
        }

        function refreshLogs() {
            loadLogs();
        }

        // Load files
        function loadFiles() {
            fetch(`/server/${serverId}/files`)
                .then(response => response.json())
                .then(data => {
                    const fileTree = document.getElementById('file-tree');
                    fileTree.innerHTML = '';
                    
                    if (data.files && data.files.length > 0) {
                        data.files.forEach(file => {
                            const fileElement = document.createElement('div');
                            fileElement.className = 'file-item mb-1';
                            // Escape file path for JavaScript
                            const escapedFile = file.replace(/'/g, "\\'");
                            fileElement.innerHTML = `
                                <button class="btn btn-sm btn-outline-primary w-100 text-start" onclick="loadFile('${escapedFile}')">
                                    <i class="fas fa-file me-1"></i>${file}
                                </button>
                            `;
                            fileTree.appendChild(fileElement);
                        });
                    } else {
                        fileTree.innerHTML = '<p class="text-muted">No files found</p>';
                    }
                })
                .catch(error => {
                    console.error('Error loading files:', error);
                    document.getElementById('file-tree').innerHTML = '<p class="text-danger">Error loading files</p>';
                });
        }

        function loadFile(filePath) {
            currentFile = filePath;
            document.getElementById('current-file').textContent = filePath;
            document.getElementById('save-btn').disabled = false;

            fetch(`/server/${serverId}/file/${encodeURIComponent(filePath)}`)
                .then(response => response.json())
                .then(data => {
                    if (data.content) {
                        document.getElementById('file-content').value = data.content;
                    } else {
                        document.getElementById('file-content').value = 'Error loading file content';
                    }
                    currentSearchIndex = -1;
                })
                .catch(error => {
                    console.error('Error loading file:', error);
                    document.getElementById('file-content').value = 'Error loading file';
                });
        }

        function saveFile() {
            if (!currentFile) return;

            const content = document.getElementById('file-content').value;
            const formData = new FormData();
            formData.append('content', content);

            fetch(`/server/${serverId}/file/${encodeURIComponent(currentFile)}`, {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showNotification('File saved successfully!', 'success');
                } else {
                    showNotification('Failed to save file', 'error');
                }
            })
            .catch(error => {
                console.error('Error saving file:', error);
                showNotification('Error saving file', 'error');
            });
        }

        function toggleSearchPanel() {
            const panel = document.getElementById('search-replace-panel');
            panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
        }

        function findNext() {
            const searchText = document.getElementById('search-text').value;
            if (!searchText) return;
            
            const content = document.getElementById('file-content');
            const text = content.value;
            const index = text.toLowerCase().indexOf(searchText.toLowerCase(), currentSearchIndex + 1);
            
            if (index !== -1) {
                content.focus();
                content.setSelectionRange(index, index + searchText.length);
                currentSearchIndex = index;
            } else {
                showNotification('No more matches found', 'warning');
                currentSearchIndex = -1;
            }
        }

        function replaceAll() {
            const searchText = document.getElementById('search-text').value;
            const replaceText = document.getElementById('replace-text').value;
            if (!searchText) return;
            
            const content = document.getElementById('file-content');
            const newContent = content.value.replace(new RegExp(searchText, 'gi'), replaceText);
            content.value = newContent;
            showNotification('All occurrences replaced', 'success');
        }

        function replaceAndFind() {
            const searchText = document.getElementById('search-text').value;
            const replaceText = document.getElementById('replace-text').value;
            if (!searchText) return;
            
            const content = document.getElementById('file-content');
            const text = content.value;
            
            if (currentSearchIndex !== -1) {
                const before = text.substring(0, currentSearchIndex);
                const after = text.substring(currentSearchIndex + searchText.length);
                content.value = before + replaceText + after;
                content.setSelectionRange(currentSearchIndex, currentSearchIndex + replaceText.length);
            }
            
            findNext();
        }

        function showNotification(message, type) {
            // Create notification element
            const notification = document.createElement('div');
            notification.className = `alert alert-${type === 'success' ? 'success' : type === 'error' ? 'danger' : 'warning'} alert-dismissible fade show`;
            notification.innerHTML = `
                ${message}
                <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
            `;
            
            // Add to page
            document.body.appendChild(notification);
            
            // Auto remove after 3 seconds
            setTimeout(() => {
                if (notification.parentNode) {
                    notification.parentNode.removeChild(notification);
                }
            }, 3000);
        }

        // Update server stats
        function updateServerStats() {
            fetch('/system_stats')
                .then(response => response.json())
                .then(data => {
                    if (data.cpu_percent !== undefined) {
                        document.getElementById('server-cpu').textContent = data.cpu_percent + '%';
                        document.getElementById('server-ram').textContent = data.ram_usage + '%';
                        
                        document.getElementById('server-cpu-bar').style.width = data.cpu_percent + '%';
                        document.getElementById('server-ram-bar').style.width = data.ram_usage + '%';
                        
                        // Color coding
                        document.getElementById('server-cpu-bar').className = 
                            `progress-bar ${data.cpu_percent > 80 ? 'bg-danger' : data.cpu_percent > 60 ? 'bg-warning' : 'bg-success'}`;
                        document.getElementById('server-ram-bar').className = 
                            `progress-bar ${data.ram_usage > 80 ? 'bg-danger' : data.ram_usage > 60 ? 'bg-warning' : 'bg-success'}`;
                    }
                })
                .catch(error => {
                    console.error('Error updating stats:', error);
                });
        }

        // Initialize
        loadLogs();
        loadFiles();
        updateServerStats();
        setInterval(updateServerStats, 3000);
        
        // Auto-refresh logs every 5 seconds if server is running
        {% if server.status == 'running' %}
        setInterval(loadLogs, 5000);
        {% endif %}

        // Terminal command input handler
        document.getElementById('terminal-command').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') {
                executeTerminalCommand();
            }
        });
    </script>
</body>
</html>
'''

VPS_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>VPS Control - Python Hosting</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-color: #f8f9fa;
            --card-bg: #ffffff;
            --text-color: #212529;
            --border-color: #dee2e6;
            --primary-gradient: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            --secondary-gradient: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
        }

        [data-theme="dark"] {
            --bg-color: #121212;
            --card-bg: #1e1e1e;
            --text-color: #e9ecef;
            --border-color: #343a40;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-color);
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            transition: all 0.3s ease;
        }
        .navbar {
            background: var(--primary-gradient);
        }
        .card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 15px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
            margin-bottom: 20px;
        }
        .btn-gradient {
            background: var(--primary-gradient);
            border: none;
            color: white;
        }
        .btn-gradient:hover {
            background: var(--secondary-gradient);
            color: white;
        }
        .terminal {
            background-color: #1e1e1e;
            color: #00ff00;
            font-family: 'Courier New', monospace;
            padding: 15px;
            border-radius: 5px;
            height: 400px;
            overflow-y: auto;
            white-space: pre-wrap;
        }
        .command-input {
            background-color: #1e1e1e;
            color: #00ff00;
            border: 1px solid #343a40;
            border-radius: 5px;
            font-family: 'Courier New', monospace;
        }
        .theme-toggle {
            background: none;
            border: none;
            color: white;
            font-size: 1.2rem;
            cursor: pointer;
        }
        .progress {
            height: 10px;
            border-radius: 10px;
        }
    </style>
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark">
        <div class="container">
            <a class="navbar-brand" href="/">
                <i class="fas fa-server me-2"></i>
                NURROSUL FREE VPS
            </a>
            <div class="navbar-nav ms-auto">
                <button class="theme-toggle nav-link" id="themeToggle">
                    <i class="fas fa-moon"></i>
                </button>
                <a class="nav-link" href="/">
                    <i class="fas fa-arrow-left me-1"></i>Back to Dashboard
                </a>
            </div>
        </div>
    </nav>

    <div class="container mt-4">
        <div class="row">
            <div class="col-md-8">
                <div class="card">
                    <div class="card-header">
                        <h4 class="mb-0"><i class="fas fa-terminal me-2"></i>VPS Terminal</h4>
                    </div>
                    <div class="card-body">
                        <div class="terminal" id="vps-terminal-output">Welcome to VPS Terminal. Type commands below.</div>
                        <div class="input-group mt-3">
                            <input type="text" class="form-control command-input" id="vps-terminal-command" placeholder="Enter VPS command...">
                            <button class="btn btn-gradient" onclick="executeVpsCommand()">
                                <i class="fas fa-play"></i> Execute
                            </button>
                        </div>
                    </div>
                </div>
            </div>
            <div class="col-md-4">
                <div class="card">
                    <div class="card-header">
                        <h5 class="mb-0"><i class="fas fa-tachometer-alt me-2"></i>VPS Statistics</h5>
                    </div>
                    <div class="card-body">
                        <div class="mb-3">
                            <strong>CPU Usage:</strong>
                            <div class="progress mt-1">
                                <div id="vps-cpu-bar" class="progress-bar" role="progressbar" style="width: 0%"></div>
                            </div>
                            <small id="vps-cpu-text">0%</small>
                        </div>
                        <div class="mb-3">
                            <strong>RAM Usage:</strong>
                            <div class="progress mt-1">
                                <div id="vps-ram-bar" class="progress-bar" role="progressbar" style="width: 0%"></div>
                            </div>
                            <small id="vps-ram-text">0% (0 GB / 0 GB)</small>
                        </div>
                        <div class="mb-3">
                            <strong>Disk Usage:</strong>
                            <div class="progress mt-1">
                                <div id="vps-disk-bar" class="progress-bar" role="progressbar" style="width: 0%"></div>
                            </div>
                            <small id="vps-disk-text">0% (0 GB / 0 GB)</small>
                        </div>
                        <div class="mb-3">
                            <strong>Uptime:</strong>
                            <small id="vps-uptime">Loading...</small>
                        </div>
                    </div>
                </div>

                <div class="card">
                    <div class="card-header">
                        <h5 class="mb-0"><i class="fas fa-cogs me-2"></i>Quick Actions</h5>
                    </div>
                    <div class="card-body">
                        <div class="d-grid gap-2">
                            <button class="btn btn-outline-primary" onclick="executeQuickCommand('systemctl status')">
                                <i class="fas fa-list me-2"></i>System Status
                            </button>
                            <button class="btn btn-outline-success" onclick="executeQuickCommand('df -h')">
                                <i class="fas fa-hdd me-2"></i>Disk Space
                            </button>
                            <button class="btn btn-outline-info" onclick="executeQuickCommand('free -h')">
                                <i class="fas fa-memory me-2"></i>Memory Info
                            </button>
                            <button class="btn btn-outline-warning" onclick="executeQuickCommand('top -bn1 | head -20')">
                                <i class="fas fa-chart-bar me-2"></i>Process List
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        // Theme toggle
        const themeToggle = document.getElementById('themeToggle');
        const currentTheme = localStorage.getItem('theme') || 'light';
        
        document.documentElement.setAttribute('data-theme', currentTheme);
        updateThemeIcon(currentTheme);

        themeToggle.addEventListener('click', () => {
            const newTheme = currentTheme === 'light' ? 'dark' : 'light';
            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
            updateThemeIcon(newTheme);
        });

        function updateThemeIcon(theme) {
            const icon = themeToggle.querySelector('i');
            icon.className = theme === 'light' ? 'fas fa-moon' : 'fas fa-sun';
        }

        function executeVpsCommand() {
            const command = document.getElementById('vps-terminal-command').value;
            if (!command.trim()) return;

            fetch('/NURROSUL/execute', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ command: command })
            })
            .then(response => response.json())
            .then(data => {
                const terminal = document.getElementById('vps-terminal-output');
                terminal.textContent += `\n$ ${command}\n`;
                if (data.success) {
                    terminal.textContent += data.result.stdout || '';
                    if (data.result.stderr) {
                        terminal.textContent += `\nError: ${data.result.stderr}`;
                    }
                } else {
                    terminal.textContent += `Error: ${data.message}`;
                }
                terminal.scrollTop = terminal.scrollHeight;
                document.getElementById('vps-terminal-command').value = '';
            });
        }

        function executeQuickCommand(command) {
            document.getElementById('vps-terminal-command').value = command;
            executeVpsCommand();
        }

        function updateVpsStats() {
            fetch('/system_stats')
                .then(response => response.json())
                .then(data => {
                    if (data.cpu_percent !== undefined) {
                        document.getElementById('vps-cpu-text').textContent = data.cpu_percent + '%';
                        document.getElementById('vps-cpu-bar').style.width = data.cpu_percent + '%';
                        document.getElementById('vps-cpu-bar').className = 
                            `progress-bar ${data.cpu_percent > 80 ? 'bg-danger' : data.cpu_percent > 60 ? 'bg-warning' : 'bg-success'}`;
                        
                        document.getElementById('vps-ram-text').textContent = 
                            `${data.ram_usage}% (${data.ram_used} GB / ${data.ram_total} GB)`;
                        document.getElementById('vps-ram-bar').style.width = data.ram_usage + '%';
                        document.getElementById('vps-ram-bar').className = 
                            `progress-bar ${data.ram_usage > 80 ? 'bg-danger' : data.ram_usage > 60 ? 'bg-warning' : 'bg-success'}`;
                        
                        if (data.disk_usage) {
                            document.getElementById('vps-disk-text').textContent = 
                                `${data.disk_usage}% (${data.disk_used} GB / ${data.disk_total} GB)`;
                            document.getElementById('vps-disk-bar').style.width = data.disk_usage + '%';
                            document.getElementById('vps-disk-bar').className = 
                                `progress-bar ${data.disk_usage > 80 ? 'bg-danger' : data.disk_usage > 60 ? 'bg-warning' : 'bg-success'}`;
                        }
                        
                        if (data.uptime) {
                            document.getElementById('vps-uptime').textContent = data.uptime;
                        }
                    }
                })
                .catch(error => {
                    console.error('Error updating VPS stats:', error);
                });
        }

        // Initialize
        updateVpsStats();
        setInterval(updateVpsStats, 3000);

        // Terminal command input handler
        document.getElementById('vps-terminal-command').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') {
                executeVpsCommand();
            }
        });
    </script>
</body>
</html>
'''

DEPENDENCY_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Dependency Management - {{ server.name }}</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-color: #f8f9fa;
            --card-bg: #ffffff;
            --text-color: #212529;
            --border-color: #dee2e6;
            --primary-gradient: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        }

        [data-theme="dark"] {
            --bg-color: #121212;
            --card-bg: #1e1e1e;
            --text-color: #e9ecef;
            --border-color: #343a40;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-color);
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        }
        .navbar {
            background: var(--primary-gradient);
        }
        .card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 15px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
        }
        .terminal {
            background-color: #1e1e1e;
            color: #00ff00;
            font-family: 'Courier New', monospace;
            padding: 15px;
            border-radius: 5px;
            height: 400px;
            overflow-y: auto;
            white-space: pre-wrap;
            font-size: 12px;
        }
        .btn-gradient {
            background: var(--primary-gradient);
            border: none;
            color: white;
        }
    </style>
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark">
        <div class="container">
            <a class="navbar-brand" href="/">
                <i class="fas fa-server me-2"></i>
                Python Hosting Control Panel
            </a>
            <div class="navbar-nav ms-auto">
                <a class="nav-link" href="/server/{{ server.id }}">
                    <i class="fas fa-arrow-left me-1"></i>Back to Server
                </a>
            </div>
        </div>
    </nav>

    <div class="container mt-4">
        <div class="row">
            <div class="col-md-8">
                <div class="card">
                    <div class="card-header">
                        <h4 class="mb-0"><i class="fas fa-boxes me-2"></i>Dependency Management - {{ server.name }}</h4>
                    </div>
                    <div class="card-body">
                        <div class="alert alert-info">
                            <h6><i class="fas fa-info-circle me-2"></i>Auto Dependency Installer</h6>
                            <p class="mb-0">
                                The system automatically checks for <code>requirements.txt</code> and installs 
                                dependencies when the server is created. You can also manually install dependencies here.
                            </p>
                        </div>

                        <div class="row mb-4">
                            <div class="col-md-6">
                                <div class="card">
                                    <div class="card-header">
                                        <h6 class="mb-0">Installation Status</h6>
                                    </div>
                                    <div class="card-body">
                                        {% if server.install_success %}
                                            <div class="alert alert-success">
                                                <i class="fas fa-check-circle me-2"></i>
                                                <strong>Success:</strong> {{ server.install_message }}
                                            </div>
                                        {% else %}
                                            <div class="alert alert-danger">
                                                <i class="fas fa-exclamation-circle me-2"></i>
                                                <strong>Failed:</strong> {{ server.install_message }}
                                            </div>
                                        {% endif %}
                                        
                                        <div class="d-grid gap-2">
                                            <button class="btn btn-primary" onclick="installDependencies()">
                                                <i class="fas fa-redo me-2"></i>Re-install Dependencies
                                            </button>
                                            <a href="/server/{{ server.id }}/install_logs" class="btn btn-outline-info" target="_blank">
                                                <i class="fas fa-scroll me-2"></i>View Installation Logs
                                            </a>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="col-md-6">
                                <div class="card">
                                    <div class="card-header">
                                        <h6 class="mb-0">Install Specific Package</h6>
                                    </div>
                                    <div class="card-body">
                                        <div class="input-group mb-3">
                                            <input type="text" class="form-control" id="packageName" placeholder="Package name (e.g., flask, django)">
                                            <button class="btn btn-success" onclick="installPackage()">
                                                <i class="fas fa-download me-2"></i>Install
                                            </button>
                                        </div>
                                        <small class="text-muted">
                                            Example: flask, django, requests, numpy, pandas, etc.
                                        </small>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <div class="card">
                            <div class="card-header">
                                <h6 class="mb-0"><i class="fas fa-terminal me-2"></i>Installation Output</h6>
                            </div>
                            <div class="card-body">
                                <div class="terminal" id="install-output">
                                    Click "Re-install Dependencies" or "Install" button to see output here.
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            <div class="col-md-4">
                <div class="card">
                    <div class="card-header">
                        <h6 class="mb-0"><i class="fas fa-lightbulb me-2"></i>Tips & Information</h6>
                    </div>
                    <div class="card-body">
                        <h6>How it works:</h6>
                        <ul>
                            <li>Automatically detects <code>requirements.txt</code></li>
                            <li>Installs packages using <code>pip install -r requirements.txt</code></li>
                            <li>Logs all installation output</li>
                            <li>Supports manual package installation</li>
                        </ul>
                        
                        <h6>Common requirements.txt format:</h6>
                        <pre class="bg-dark text-light p-2 rounded">flask==2.3.3
django==4.2.7
requests>=2.31.0
numpy
pandas</pre>
                        
                        <div class="alert alert-warning mt-3">
                            <i class="fas fa-exclamation-triangle me-2"></i>
                            <strong>Note:</strong> Installation may fail if:
                            <ul class="mb-0 mt-2">
                                <li>Internet connection is unavailable</li>
                                <li>Package name is incorrect</li>
                                <li>Version conflicts exist</li>
                                <li>System permissions are insufficient</li>
                            </ul>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        const serverId = '{{ server.id }}';
        
        function installDependencies() {
            const output = document.getElementById('install-output');
            output.textContent = '📦 Installing dependencies... Please wait...\n';
            
            fetch(`/server/${serverId}/install_dependencies`, {
                method: 'POST'
            })
            .then(response => response.json())
            .then(data => {
                output.textContent += '\n' + (data.log_content || data.message);
                
                if (data.success) {
                    output.textContent += '\n✅ Installation completed successfully!';
                } else {
                    output.textContent += '\n❌ Installation failed!';
                }
                
                // Reload page after 3 seconds to update status
                setTimeout(() => {
                    location.reload();
                }, 3000);
            })
            .catch(error => {
                output.textContent += '\n❌ Error: ' + error.message;
            });
        }
        
        function installPackage() {
            const packageName = document.getElementById('packageName').value.trim();
            if (!packageName) {
                alert('Please enter a package name');
                return;
            }
            
            const output = document.getElementById('install-output');
            output.textContent = `📦 Installing ${packageName}... Please wait...\n`;
            
            fetch(`/server/${serverId}/install_package`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ package: packageName })
            })
            .then(response => response.json())
            .then(data => {
                output.textContent += '\n' + (data.log_content || data.message);
                
                if (data.success) {
                    output.textContent += `\n✅ ${packageName} installed successfully!`;
                } else {
                    output.textContent += `\n❌ Failed to install ${packageName}!`;
                }
                
                document.getElementById('packageName').value = '';
            })
            .catch(error => {
                output.textContent += '\n❌ Error: ' + error.message;
            });
        }
    </script>
</body>
</html>
'''

# Routes
@app.route('/')
def index():
    running_servers = sum(1 for server in server_manager.servers.values() if server['status'] == 'running')
    total_servers = len(server_manager.servers)
    
    return render_template_string(
        INDEX_HTML, 
        servers=server_manager.servers,
        running_servers=running_servers,
        total_servers=total_servers,
        now=datetime.now(),
        datetime=datetime,
        server_manager=server_manager
    )

@app.route('/labib', methods=['GET', 'POST'])
def create_server():
    if request.method == 'POST':
        name = request.form.get('name')
        expiry_date = request.form.get('expiry_date')
        zip_file = request.files.get('zip_file')
        
        if name and expiry_date and zip_file:
            # Save uploaded file
            zip_path = os.path.join(UPLOAD_FOLDER, zip_file.filename)
            zip_file.save(zip_path)
            
            # Create server
            server_id = server_manager.create_server(name, expiry_date, zip_path)
            
            # Clean up uploaded zip
            if os.path.exists(zip_path):
                os.remove(zip_path)
            
            return redirect(url_for('server_details', server_id=server_id))
        else:
            return "Please fill all fields", 400
    
    # Default expiry date is 30 days from now
    default_expiry = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
    return render_template_string(CREATE_HTML, default_expiry=default_expiry)

@app.route('/server/<server_id>')
def server_details(server_id):
    if server_id not in server_manager.servers:
        return redirect(url_for('index'))
    
    server = server_manager.servers[server_id]
    is_expired = server_manager.is_server_expired(server_id)
    
    return render_template_string(
        SERVER_HTML, 
        server=server, 
        is_expired=is_expired,
        now=datetime.now(),
        datetime=datetime
    )

@app.route('/server/<server_id>/start')
def start_server(server_id):
    success, message = server_manager.start_server(server_id)
    return jsonify({'success': success, 'message': message})

@app.route('/server/<server_id>/stop')
def stop_server(server_id):
    success = server_manager.stop_server(server_id)
    return jsonify({'success': success})

@app.route('/server/<server_id>/restart')
def restart_server(server_id):
    success, message = server_manager.restart_server(server_id)
    return jsonify({'success': success, 'message': message})

@app.route('/server/<server_id>/update_expiry', methods=['POST'])
def update_expiry(server_id):
    new_date = request.form.get('new_date')
    success = server_manager.update_expiry_date(server_id, new_date)
    return jsonify({'success': success})

@app.route('/server/<server_id>/logs')
def server_logs(server_id):
    if server_id not in server_manager.servers:
        return jsonify({'error': 'Server not found'})
    
    logs = server_manager.get_server_logs(server_id, lines=100)
    return jsonify({'logs': logs})

@app.route('/server/<server_id>/files')
def server_files(server_id):
    if server_id not in server_manager.servers:
        return jsonify({'error': 'Server not found'})
    
    files = server_manager.get_server_files(server_id)
    return jsonify({'files': files})

@app.route('/server/<server_id>/file/<path:file_path>')
def get_file(server_id, file_path):
    content = server_manager.get_file_content(server_id, file_path)
    if content is not None:
        return jsonify({'content': content})
    else:
        return jsonify({'error': 'File not found'}), 404

@app.route('/server/<server_id>/file/<path:file_path>', methods=['POST'])
def save_file(server_id, file_path):
    content = request.form.get('content')
    success = server_manager.save_file_content(server_id, file_path, content)
    return jsonify({'success': success})

@app.route('/server/<server_id>/delete', methods=['POST'])
def delete_server(server_id):
    success = server_manager.delete_server(server_id)
    return jsonify({'success': success})

@app.route('/server/<server_id>/execute', methods=['POST'])
def execute_server_command(server_id):
    data = request.get_json()
    command = data.get('command')
    
    if not command:
        return jsonify({'success': False, 'message': 'No command provided'})
    
    success, result = server_manager.execute_command(server_id, command)
    return jsonify({'success': success, 'result': result, 'message': result if not success else None})

@app.route('/NURROSUL')
def vps_control():
    return render_template_string(VPS_HTML)

@app.route('/NURROSUL/execute', methods=['POST'])
def execute_vps_command():
    data = request.get_json()
    command = data.get('command')
    
    if not command:
        return jsonify({'success': False, 'message': 'No command provided'})
    
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return jsonify({
            'success': True,
            'result': {
                'stdout': result.stdout,
                'stderr': result.stderr,
                'returncode': result.returncode
            }
        })
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'message': 'Command timed out'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error executing command: {str(e)}'})

@app.route('/system_stats')
def system_stats():
    try:
        cpu_percent = psutil.cpu_percent(interval=1)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        
        ram_usage = memory.percent
        ram_total = round(memory.total / (1024 ** 3), 2)
        ram_used = round(memory.used / (1024 ** 3), 2)
        
        disk_usage = disk.percent
        disk_total = round(disk.total / (1024 ** 3), 2)
        disk_used = round(disk.used / (1024 ** 3), 2)
        
        # Get uptime
        uptime_seconds = time.time() - psutil.boot_time()
        uptime_days = int(uptime_seconds // (24 * 3600))
        uptime_hours = int((uptime_seconds % (24 * 3600)) // 3600)
        uptime_minutes = int((uptime_seconds % 3600) // 60)
        uptime = f"{uptime_days}d {uptime_hours}h {uptime_minutes}m"
        
        return jsonify({
            'cpu_percent': cpu_percent,
            'ram_usage': ram_usage,
            'ram_total': ram_total,
            'ram_used': ram_used,
            'disk_usage': disk_usage,
            'disk_total': disk_total,
            'disk_used': disk_used,
            'uptime': uptime
        })
    except Exception as e:
        return jsonify({
            'cpu_percent': 0,
            'ram_usage': 0,
            'ram_total': 0,
            'ram_used': 0,
            'disk_usage': 0,
            'disk_total': 0,
            'disk_used': 0,
            'uptime': 'Unknown',
            'error': str(e)
        })

# New Dependency Management Routes
@app.route('/server/<server_id>/dependencies')
def dependency_management(server_id):
    if server_id not in server_manager.servers:
        return redirect(url_for('index'))
    
    server = server_manager.servers[server_id]
    return render_template_string(DEPENDENCY_HTML, server=server)

@app.route('/server/<server_id>/install_dependencies', methods=['POST'])
def install_dependencies(server_id):
    success, message, log_content = server_manager.install_dependencies_now(server_id)
    return jsonify({
        'success': success,
        'message': message,
        'log_content': log_content
    })

@app.route('/server/<server_id>/install_package', methods=['POST'])
def install_package(server_id):
    data = request.get_json()
    package_name = data.get('package')
    
    if not package_name:
        return jsonify({'success': False, 'message': 'No package name provided'})
    
    success, message, log_content = server_manager.install_specific_package(server_id, package_name)
    return jsonify({
        'success': success,
        'message': message,
        'log_content': log_content
    })

@app.route('/server/<server_id>/install_logs')
def get_install_logs(server_id):
    logs = server_manager.get_install_logs(server_id)
    return f'<pre>{logs}</pre>'

if __name__ == '__main__':
    print(f"🚀 Starting Python Hosting Control Panel on port {PORT}...")
    print(f"📊 Access the application at: http://localhost:{PORT}")
    print(f"💾 Uploads folder: {UPLOAD_FOLDER}")
    print(f"🖥️  Servers folder: {SERVERS_FOLDER}")
    print(f"📝 Logs folder: {LOGS_FOLDER}")
    print(f"⏰ Expiry checker running every 30 seconds")
    print(f"🐍 Using Python command: {server_manager.get_python_command()}")
    print(f"📦 AUTO PIP INSTALL SYSTEM ENABLED!")
    print(f"   ✓ Automatic dependency installation from requirements.txt")
    print(f"   ✓ Manual package installation support")
    print(f"   ✓ Installation logging and monitoring")
    print(f"🎨 Dark/Light mode enabled")
    print(f"⚡ VPS Control Panel available at: http://localhost:{PORT}/NURROSUL")
    app.run(debug=True, host='0.0.0.0', port=PORT)