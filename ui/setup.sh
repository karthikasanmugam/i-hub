#!/usr/bin/env bash
# Daksha UI - Quick Setup & Test Script

set -euo pipefail

UI_ROOT="/home/physicalai/Desktop/I/lerobot/examples/daksha/ui"
REPO_ROOT="/home/physicalai/Desktop/I/lerobot"

echo "════════════════════════════════════════════════════════════════"
echo "Daksha VLA UI - Quick Setup"
echo "════════════════════════════════════════════════════════════════"

# Step 1: Create virtual environment
echo ""
echo "1️⃣  Setting up virtual environment..."
cd "${UI_ROOT}"
if [[ ! -d venv ]]; then
    python3 -m venv venv
    echo "✓ Virtual environment created"
else
    echo "✓ Virtual environment already exists"
fi

source venv/bin/activate

# Step 2: Install dependencies
echo ""
echo "2️⃣  Installing dependencies..."
pip3 install -q --upgrade pip
pip3 install -q -r requirements.txt
echo "✓ Dependencies installed"

# Step 3: Make scripts executable
echo ""
echo "3️⃣  Setting up scripts..."
chmod +x start_ui.sh
chmod +x ../smolvla/train_smolvla_local.sh
chmod +x ../act/train_act_local.sh
chmod +x ../diffusion/train_diffusion_local.sh
chmod +x ../pi_0_5/train_pi_0_5_local.sh
chmod +x inference_client.py
echo "✓ Scripts are executable"

# Step 4: Create necessary directories
echo ""
echo "4️⃣  Creating output directories..."
mkdir -p /tmp/daksha_logs
mkdir -p /tmp/daksha_uploads
mkdir -p "${REPO_ROOT}/outputs/daksha"
mkdir -p "${REPO_ROOT}/outputs/act_daksha"
mkdir -p "${REPO_ROOT}/outputs/diffusion_daksha"
mkdir -p "${REPO_ROOT}/outputs/pi_0_5_daksha"
mkdir -p "${REPO_ROOT}/outputs/smolvla_daksha"
echo "✓ Output directories created"

# Step 5: Verify configuration
echo ""
echo "5️⃣  Verifying configuration..."
if [[ ! -f model_configs.json ]]; then
    echo "❌ model_configs.json not found!"
    exit 1
fi

if python3 -c "import json; json.load(open('model_configs.json'))" 2>/dev/null; then
    echo "✓ Configuration file is valid"
else
    echo "❌ Configuration file is invalid JSON"
    exit 1
fi

# Step 6: Summary
echo ""
echo "════════════════════════════════════════════════════════════════"
echo "✓ Setup Complete!"
echo "════════════════════════════════════════════════════════════════"
echo ""
echo "Next steps:"
echo ""
echo "1. Start the UI:"
echo "   cd ${UI_ROOT}"
echo "   bash start_ui.sh"
echo ""
echo "2. Open browser:"
echo "   http://localhost:5000"
echo ""
echo "3. Test inference (in another terminal):"
echo "   cd ${UI_ROOT}"
echo "   source venv/bin/activate"
echo "   python3 inference_client.py --test"
echo ""
echo "════════════════════════════════════════════════════════════════"
