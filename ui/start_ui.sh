#!/usr/bin/env bash
set -euo pipefail

# ════════════════════════════════════════════════════════════════════════════════════
# Daksha VLA UI - Startup Script
# Complete setup and launch for training and inference UI
# ════════════════════════════════════════════════════════════════════════════════════

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UI_ROOT="${SCRIPT_DIR}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# ════════════════════════════════════════════════════════════════════════════════════
# FUNCTIONS
# ════════════════════════════════════════════════════════════════════════════════════

print_header() {
    echo -e "${BLUE}════════════════════════════════════════════════════════════════════════════════════${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}════════════════════════════════════════════════════════════════════════════════════${NC}"
}

print_success() {
    echo -e "${GREEN}✓ $1${NC}"
}

print_error() {
    echo -e "${RED}✗ $1${NC}"
}

print_info() {
    echo -e "${YELLOW}ℹ $1${NC}"
}

check_command() {
    if command -v "$1" >/dev/null 2>&1; then
        print_success "$1 found"
        return 0
    else
        print_error "$1 not found"
        return 1
    fi
}

check_python_module() {
    if python3 -c "import $1" 2>/dev/null; then
        print_success "Python module: $1"
        return 0
    else
        print_error "Python module: $1 not installed"
        return 1
    fi
}

# ════════════════════════════════════════════════════════════════════════════════════
# MAIN SETUP
# ════════════════════════════════════════════════════════════════════════════════════

print_header "Daksha VLA Training & Inference UI - Setup"

# Check Python installation
print_info "Checking system dependencies..."
check_command python3 || {
    print_error "Python 3 is required"
    exit 1
}

check_command pip3 || {
    print_error "pip3 is required"
    exit 1
}

# Create virtual environment if needed
if [[ ! -d "${UI_ROOT}/venv" ]]; then
    print_info "Creating Python virtual environment..."
    python3 -m venv "${UI_ROOT}/venv"
    print_success "Virtual environment created"
else
    print_success "Virtual environment already exists"
fi

# Activate virtual environment
source "${UI_ROOT}/venv/bin/activate"
print_success "Virtual environment activated"

# Upgrade pip
print_info "Upgrading pip..."
pip3 install --upgrade pip setuptools wheel > /dev/null 2>&1
print_success "pip upgraded"

# Install dependencies
print_info "Installing dependencies..."
if [[ -f "${UI_ROOT}/requirements.txt" ]]; then
    pip3 install -r "${UI_ROOT}/requirements.txt"
    print_success "Dependencies installed"
else
    print_error "requirements.txt not found"
    exit 1
fi

# Verify installations
print_info "Verifying installations..."
check_python_module flask || exit 1
check_python_module zmq || exit 1
check_python_module msgpack || exit 1

# ════════════════════════════════════════════════════════════════════════════════════
# CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════════════

print_header "Configuration Setup"

# Check for configuration file
if [[ ! -f "${UI_ROOT}/model_configs.json" ]]; then
    print_error "model_configs.json not found"
    exit 1
fi
print_success "Configuration file found"

# Create output directories if they don't exist
print_info "Creating output directories..."
mkdir -p /tmp/daksha_logs
mkdir -p /tmp/daksha_uploads
mkdir -p /home/physicalai/Desktop/I/lerobot/outputs/daksha
print_success "Output directories created"

# ════════════════════════════════════════════════════════════════════════════════════
# STARTUP
# ════════════════════════════════════════════════════════════════════════════════════

print_header "Daksha VLA UI - Starting Server"

# Default configuration
PORT="${DAKSHA_PORT:-5000}"
HOST="${DAKSHA_HOST:-0.0.0.0}"
DEBUG="${DAKSHA_DEBUG:-false}"

print_info "Configuration:"
print_info "  Host: $HOST"
print_info "  Port: $PORT"
print_info "  Debug: $DEBUG"

print_info ""
print_info "UI will be available at: http://localhost:$PORT"
print_info "Press Ctrl+C to stop the server"
print_info ""

# Export environment variables
export FLASK_APP="${UI_ROOT}/app.py"
export FLASK_ENV="${DEBUG}"
export PYTHONUNBUFFERED=1

# Start the Flask application
cd "${UI_ROOT}"
python3 app.py --host="$HOST" --port="$PORT"
