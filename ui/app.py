"""
Daksha VLA Training and Inference UI
Lightweight interface exposing only ACT and Diffusion policies (UI-limited)
"""

import os
import json
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from datetime import datetime
from flask import Flask, request, jsonify, render_template, Response
from flask_cors import CORS
import psutil
import signal

try:
    import rclpy
    from std_msgs.msg import String
    ROS2_AVAILABLE = True
except ImportError:
    ROS2_AVAILABLE = False

# ── DAKSHA ARM CONFIG REFERENCE ───────────────────────────────────────────────
# Referenced from: /home/physicalai/Desktop/I/grootn1.7/Isaac-GR00T/examples/daksha_b1
# Do not modify the reference folder; use these constants for UI defaults.
DAKSHA_ARM_CONFIG = {
    "video": {
        "modality_keys": ["zed_right", "zed_left", "wrist_right", "wrist_left"],
        "camera_aliases": {
            "zed_right": "zed_right",
            "zed_left": "zed_left",
            "wrist_right": "right_wrist",
            "wrist_left": "left_wrist",
        },
    },
    "state": {
        "modality_keys": ["right_arm", "right_gripper", "left_arm", "left_gripper"],
        "state_dim": 16,
        "state_obs_keys_csv": "daksha_right_joint1,daksha_right_joint2,daksha_right_joint3,daksha_right_joint4,daksha_right_joint5,daksha_right_joint6,daksha_right_joint7,daksha_right_finger_joint1,daksha_left_joint1,daksha_left_joint2,daksha_left_joint3,daksha_left_joint4,daksha_left_joint5,daksha_left_joint6,daksha_left_joint7,daksha_left_finger_joint1",
    },
    "action": {
        "modality_keys": ["right_arm", "right_gripper", "left_arm", "left_gripper"],
        "action_keys_csv": "daksha_right_joint1,daksha_right_joint2,daksha_right_joint3,daksha_right_joint4,daksha_right_joint5,daksha_right_joint6,daksha_right_joint7,daksha_right_finger_joint1,daksha_left_joint1,daksha_left_joint2,daksha_left_joint3,daksha_left_joint4,daksha_left_joint5,daksha_left_joint6,daksha_left_joint7,daksha_left_finger_joint1",
    },
    "language": {
        "task_description_key": "annotation.human.task_description",
    },
}

DEFAULT_CAMERA_KEYS = ["zed_right", "zed_left", "right_wrist", "left_wrist"]

# ════════════════════════════════════════════════════════════════════════════════════
# APP CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════════════

app = Flask(__name__)
CORS(app)

# Base paths
REPO_ROOT = "/home/physicalai/Desktop/I/lerobot"
DAKSHA_ROOT = f"{REPO_ROOT}/examples/daksha"
UI_ROOT = f"{DAKSHA_ROOT}/ui"
OUTPUT_ROOT = f"{REPO_ROOT}/outputs/daksha"

# Dataset and model paths
DATASET_ROOT = "/home/physicalai/Desktop/I/Muliti_dataset_storage"
MODELS_ROOT = "/home/physicalai/Desktop/I/cosmo_vlm"

# Log paths
LOGS_ROOT = "/tmp/daksha_logs"
TRAIN_LOG = f"{LOGS_ROOT}/training.log"
SERVER_LOG = f"{LOGS_ROOT}/server.log"
CLIENT_LOG = f"{LOGS_ROOT}/client.log"
INFERENCE_LOG = f"{LOGS_ROOT}/inference.log"

# Create necessary directories
os.makedirs(LOGS_ROOT, exist_ok=True)
os.makedirs(OUTPUT_ROOT, exist_ok=True)

app.config['UPLOAD_FOLDER'] = '/tmp/daksha_uploads'
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024 * 1024  # 10 GB
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ════════════════════════════════════════════════════════════════════════════════════
# POLICY TYPE CONFIGURATIONS
# ════════════════════════════════════════════════════════════════════════════════════

POLICY_CONFIGS = {
    "act": {
        "name": "Action Chunking Transformer (ACT)",
        "description": "Transformer-based action chunking for discrete steps",
        "script": f"{DAKSHA_ROOT}/act/train_act_local.sh",
        "pretrained": "facebook/dinov2-base",
        "features": ["action_chunking", "multi_camera", "efficient"],
        "hyperparameters": {
            "batch_size": {"default": 8, "min": 1, "max": 128, "type": "int"},
            "steps": {"default": 50000, "min": 1000, "max": 500000, "type": "int"},
            "lr": {"default": 1e-4, "min": 1e-6, "max": 1e-2, "type": "float"},
            "chunk_size": {"default": 32, "min": 1, "max": 64, "type": "int"},
            "gradient_accumulation": {"default": 1, "min": 1, "max": 16, "type": "int"},
        }
    },
    "diffusion": {
        "name": "Diffusion Policy",
        "description": "Latent diffusion model for continuous action prediction",
        "script": f"{DAKSHA_ROOT}/diffusion/train_diffusion_local.sh",
        "pretrained": "stabilityai/stable-diffusion-v1-5",
        "features": ["diffusion_model", "continuous_actions", "smooth_trajectories"],
        "hyperparameters": {
            "batch_size": {"default": 4, "min": 1, "max": 64, "type": "int"},
            "steps": {"default": 50000, "min": 1000, "max": 500000, "type": "int"},
            "lr": {"default": 1e-4, "min": 1e-6, "max": 1e-2, "type": "float"},
            "num_diffusion_steps": {"default": 100, "min": 10, "max": 1000, "type": "int"},
            "guidance_scale": {"default": 1.0, "min": 0.0, "max": 10.0, "type": "float"},
        }
    },
    # Only expose ACT and Diffusion in the Daksha UI per user request.
}

# ════════════════════════════════════════════════════════════════════════════════════
# GLOBAL STATE
# ════════════════════════════════════════════════════════════════════════════════════

global_state = {
    "training_process": None,
    "training_active": False,
    "training_policy": None,
    "server_process": None,
    "inference_active": False,
    "ros_node": None,
    "current_step": 0,
    "total_steps": 0,
}

# ════════════════════════════════════════════════════════════════════════════════════
# ROS2 INTEGRATION
# ════════════════════════════════════════════════════════════════════════════════════

class InstructionPublisher:
    def __init__(self):
        if ROS2_AVAILABLE:
            self.node = rclpy.create_node('daksha_vla_ui_pub')
            self.pub = self.node.create_publisher(String, '/daksha_instruction', 10)
        else:
            self.node = None

    def publish(self, text):
        if ROS2_AVAILABLE and self.node:
            msg = String()
            msg.data = text
            self.pub.publish(msg)
        else:
            print(f'[MOCK ROS2] Published: {text}')

def init_ros2():
    if ROS2_AVAILABLE:
        threading.Thread(target=_ros2_spin, daemon=True).start()

def _ros2_spin():
    try:
        rclpy.init(args=None)
        global_state["ros_node"] = InstructionPublisher()
        rclpy.spin(global_state["ros_node"].node)
    except Exception as e:
        print(f"ROS2 Error: {e}")

# ════════════════════════════════════════════════════════════════════════════════════
# LOG AND PROCESS HELPERS
# ════════════════════════════════════════════════════════════════════════════════════

def log_message(log_path, message):
    """Write message to log file."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    full_message = f"[{timestamp}] {message}"
    try:
        with open(log_path, 'a') as f:
            f.write(full_message + '\n')
    except Exception as e:
        print(f"Log write error: {e}")

def clear_log(log_path):
    """Clear log file."""
    try:
        open(log_path, 'w').close()
    except Exception as e:
        print(f"Log clear error: {e}")

def stream_log(log_path):
    """SSE generator for real-time log streaming."""
    open(log_path, 'a').close()
    with open(log_path, 'r') as f:
        for line in f:
            yield f"data: {line.rstrip()}\n\n"
        while True:
            line = f.readline()
            if line:
                yield f"data: {line.rstrip()}\n\n"
            else:
                time.sleep(0.5)

def get_process_stats(process):
    """Get CPU and memory stats for process."""
    try:
        if process and process.poll() is None:
            p = psutil.Process(process.pid)
            return {
                "cpu_percent": p.cpu_percent(interval=0.1),
                "memory_mb": p.memory_info().rss / 1024 / 1024,
                "status": "running"
            }
    except Exception as e:
        print(f"Process stats error: {e}")
    return {"status": "stopped"}

def find_available_port(start_port=5555):
    """Find an available port."""
    import socket
    port = start_port
    while port < start_port + 1000:
        try:
            s = socket.socket()
            s.bind(('', port))
            s.close()
            return port
        except OSError:
            port += 1
    raise RuntimeError("No available ports found")


def format_bytes(num_bytes):
    """Convert bytes to a human-readable string."""
    units = ['B', 'KB', 'MB', 'GB', 'TB']
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == 'B':
                return f"{int(value)} {unit}"
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{num_bytes} B"


def get_dir_size(path):
    """Recursively sum file sizes for a directory."""
    total = 0
    for root, _, files in os.walk(path):
        for file_name in files:
            file_path = os.path.join(root, file_name)
            try:
                total += os.path.getsize(file_path)
            except OSError:
                pass
    return total


def validate_dataset_with_lerobot(dataset_path, repo_id=None):
    """Validate a local dataset using the real LeRobot validation module."""
    dataset_path = os.path.abspath(dataset_path)
    dataset_name = Path(dataset_path).name
    repo_id = repo_id or f"local/{dataset_name}"

    sys.path.insert(0, str(Path(REPO_ROOT) / "src"))

    from lerobot.datasets.dataset_validation import validate_episode_integrity

    results = validate_episode_integrity(
        root=dataset_path,
        repo_id=repo_id,
        remove_corrupted=False,
        verbose=False,
    )

    total_episodes = int(results.get("total_episodes", 0))
    valid_episodes = int(results.get("valid_episodes", 0))
    corrupted = results.get("corrupted_episodes", []) or []
    corruption_rate = round((len(corrupted) / total_episodes * 100.0), 2) if total_episodes else 0.0

    issues = []
    for episode_idx in corrupted[:20]:
        issues.append({
            "episode": int(episode_idx),
            "reason": results.get("corruption_reasons", {}).get(episode_idx, "Unknown issue"),
        })

    return {
        "status": "success",
        "validation_status": "warning" if corrupted else "ok",
        "message": (
            f"Validation complete: {valid_episodes}/{total_episodes} episodes valid"
            if total_episodes
            else "Validation complete: no episodes found"
        ),
        "path": dataset_path,
        "repo_id": repo_id,
        "total_episodes": total_episodes,
        "valid_episodes": valid_episodes,
        "corrupted_episodes": [int(ep) for ep in corrupted],
        "corruption_rate": corruption_rate,
        "issues": issues,
        "size_gb": round(get_dir_size(dataset_path) / (1024**3), 2),
    }


# Path to Daksha B1 conversion script (adjust if repository layout changes)
DAKSHA_B1_CONVERTER = "/home/physicalai/Desktop/I/grootn1.7/Isaac-GR00T/examples/daksha_b1/convert_daksha_b1_dataset.py"


def run_daksha_b1_conversion(
    target_path: str,
    modality_template: str | None = None,
    chunks_size: int | None = None,
    skip_stats: bool = True,
) -> dict:
    """Run the external Daksha B1 conversion script on `target_path`.

    Returns a dict with keys: status, stdout, stderr.
    """
    cmd = [sys.executable, DAKSHA_B1_CONVERTER, "--dataset-root", str(target_path)]
    if modality_template:
        cmd += ["--modality-template", str(modality_template)]
    if chunks_size:
        cmd += ["--chunks-size", str(int(chunks_size))]
    if skip_stats:
        cmd += ["--skip-stats"]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=os.path.dirname(DAKSHA_B1_CONVERTER))
    out, err = proc.communicate()
    status = "success" if proc.returncode == 0 else "error"
    return {"status": status, "returncode": proc.returncode, "stdout": out, "stderr": err}


@app.route('/api/datasets/import', methods=['POST'])
def import_dataset():
    """Import a raw Daksha dataset from a server path into DATASET_ROOT, convert it, and validate it.

    JSON body:
      - source_path: absolute path to raw dataset folder on the server
      - dest_name: optional name to use under DATASET_ROOT (defaults to basename of source)
      - modality_template: optional path to modality.json template
      - chunks_size: optional int
    """
    data = request.json or {}
    source = data.get('source_path')
    if not source:
        return jsonify({"status": "error", "message": "source_path is required"}), 400

    source_path = Path(source).expanduser().resolve()
    if not source_path.exists() or not source_path.is_dir():
        return jsonify({"status": "error", "message": f"Source path not found: {source_path}"}), 404

    dest_name = data.get('dest_name') or source_path.name
    dest_path = Path(DATASET_ROOT) / dest_name
    if dest_path.exists():
        dest_path = Path(str(dest_path) + '_' + datetime.now().strftime('%Y%m%d_%H%M%S'))

    try:
        log_message(TRAIN_LOG, f"Importing dataset from {source_path} to {dest_path}")
        shutil.copytree(str(source_path), str(dest_path))
    except Exception as e:
        return jsonify({"status": "error", "message": f"Failed to copy dataset: {e}"}), 500

    # Run conversion
    modality_template = data.get('modality_template')
    chunks_size = data.get('chunks_size')
    conv_result = run_daksha_b1_conversion(
        str(dest_path),
        modality_template=modality_template,
        chunks_size=chunks_size,
        skip_stats=True,
    )
    log_message(TRAIN_LOG, f"Conversion result: {conv_result.get('status')} returncode={conv_result.get('returncode')}")
    if conv_result.get('status') != 'success':
        return jsonify({"status": "error", "message": "Conversion failed", "details": conv_result}), 500

    # Validate converted dataset
    try:
        validation = validate_dataset_with_lerobot(str(dest_path), repo_id=f"local/{dest_path.name}")
    except Exception as e:
        return jsonify({"status": "error", "message": f"Validation error: {e}"}), 500

    return jsonify({"status": "success", "dataset_path": str(dest_path), "validation": validation})

# ════════════════════════════════════════════════════════════════════════════════════
# API ROUTES - Dashboard
# ════════════════════════════════════════════════════════════════════════════════════

@app.route('/')
def index():
    """Serve main UI."""
    return render_template('index.html')

@app.route('/api/status', methods=['GET'])
def get_status():
    """Get system and training status."""
    return jsonify({
        "training": {
            "active": global_state["training_active"],
            "policy": global_state["training_policy"],
            "current_step": global_state["current_step"],
            "total_steps": global_state["total_steps"],
        },
        "inference": {
            "active": global_state["inference_active"],
            "server_running": global_state["server_process"] is not None and global_state["server_process"].poll() is None,
        },
        "system": {
            "cpu_percent": psutil.cpu_percent(interval=0.1),
            "memory_percent": psutil.virtual_memory().percent,
            "disk_percent": psutil.disk_usage('/').percent,
        }
    })

@app.route('/api/policies', methods=['GET'])
def get_policies():
    """Get available policy types."""
    policies = {}
    for key, config in POLICY_CONFIGS.items():
        policies[key] = {
            "name": config["name"],
            "description": config["description"],
            "features": config["features"],
            "hyperparameters": {k: {k2: v2 for k2, v2 in v.items() if k2 != 'type'}
                               for k, v in config["hyperparameters"].items()},
            "modality_contract": {
                "state_dim": DAKSHA_ARM_CONFIG["state"]["state_dim"],
                "action_dim": DAKSHA_ARM_CONFIG["state"]["state_dim"],
                "state_modality_keys": DAKSHA_ARM_CONFIG["state"]["modality_keys"],
                "action_modality_keys": DAKSHA_ARM_CONFIG["action"]["modality_keys"],
                "camera_keys": DEFAULT_CAMERA_KEYS,
                "language_key": DAKSHA_ARM_CONFIG["language"]["task_description_key"],
            },
        }
    return jsonify(policies)

# ════════════════════════════════════════════════════════════════════════════════════
# API ROUTES - Dataset Management
# ════════════════════════════════════════════════════════════════════════════════════

@app.route('/api/datasets', methods=['GET'])
def list_datasets():
    """List available datasets."""
    datasets = []
    if os.path.exists(DATASET_ROOT):
        for item in os.listdir(DATASET_ROOT):
            item_path = os.path.join(DATASET_ROOT, item)
            if os.path.isdir(item_path):
                try:
                    total_size = sum(os.path.getsize(os.path.join(dirpath, f)) 
                                   for dirpath, dirnames, filenames in os.walk(item_path) 
                                   for f in filenames)
                    datasets.append({
                        "name": item,
                        "path": item_path,
                        "size_gb": round(total_size / (1024**3), 2),
                        "created": datetime.fromtimestamp(os.path.getctime(item_path)).isoformat(),
                    })
                except Exception as e:
                    print(f"Error analyzing dataset {item}: {e}")
    return jsonify(datasets)

@app.route('/api/validate_dataset', methods=['POST'])
def validate_dataset():
    """Validate dataset path and structure using the real LeRobot dataset validator."""
    data = request.json or {}
    path = data.get('path', '').strip()
    repo_id = data.get('repo_id', '').strip()

    if not path:
        return jsonify({"status": "error", "message": "No path provided."}), 400
    if not os.path.exists(path):
        return jsonify({"status": "error", "message": f"Path does not exist: {path}"}), 404
    if not os.path.isdir(path):
        return jsonify({"status": "error", "message": f"Path is not a directory: {path}"}), 400

    try:
        result = validate_dataset_with_lerobot(path, repo_id=repo_id or None)
        return jsonify(result)
    except Exception as e:
        return jsonify({"status": "error", "message": f"Validation error: {str(e)}"}), 500

@app.route('/api/datasets/convert', methods=['POST'])
def convert_dataset():
    """Convert a raw Daksha dataset in place into the LeRobot/GR00T metadata layout."""
    data = request.json or {}
    path = data.get('path', '').strip()
    modality_template = data.get('modality_template')
    chunks_size = data.get('chunks_size')

    if not path:
        return jsonify({"status": "error", "message": "No path provided."}), 400
    dataset_path = Path(path).expanduser().resolve()
    if not dataset_path.exists() or not dataset_path.is_dir():
        return jsonify({"status": "error", "message": f"Path does not exist or is not a directory: {dataset_path}"}), 404

    try:
        log_message(TRAIN_LOG, f"Converting dataset in place: {dataset_path}")
        conv_result = run_daksha_b1_conversion(
            str(dataset_path),
            modality_template=modality_template,
            chunks_size=chunks_size,
            skip_stats=True,
        )
        log_message(TRAIN_LOG, f"Conversion result: {conv_result.get('status')} returncode={conv_result.get('returncode')}")
        if conv_result.get('status') != 'success':
            return jsonify({"status": "error", "message": "Conversion failed", "details": conv_result}), 500

        validation = validate_dataset_with_lerobot(str(dataset_path), repo_id=f"local/{dataset_path.name}")
        return jsonify({"status": "success", "dataset_path": str(dataset_path), "conversion": conv_result, "validation": validation})
    except Exception as e:
        return jsonify({"status": "error", "message": f"Conversion error: {str(e)}"}), 500

@app.route('/api/datasets/delete', methods=['POST'])
def delete_dataset():
    """Permanently delete a dataset."""
    data = request.json
    path = data.get('path', '').strip()
    
    if not path:
        return jsonify({"status": "error", "message": "No path provided."}), 400
    
    if not path.startswith(DATASET_ROOT):
        return jsonify({"status": "error", "message": "Invalid dataset path (security check failed)."}), 403
    
    if not os.path.exists(path):
        return jsonify({"status": "error", "message": f"Dataset not found: {path}"}), 404
    
    if not os.path.isdir(path):
        return jsonify({"status": "error", "message": f"Path is not a directory: {path}"}), 400
    
    try:
        dataset_name = os.path.basename(path)
        total_size = get_dir_size(path)
        size_gb = total_size / (1024**3)
        
        shutil.rmtree(path)
        log_message(TRAIN_LOG, f"Dataset deleted: {dataset_name} ({size_gb:.2f} GB)")
        
        return jsonify({
            "status": "success",
            "message": f"Dataset '{dataset_name}' permanently deleted ({size_gb:.2f} GB freed)",
        })
    except Exception as e:
        log_message(TRAIN_LOG, f"Error deleting dataset {path}: {str(e)}")
        return jsonify({"status": "error", "message": f"Deletion failed: {str(e)}"}), 500

# ════════════════════════════════════════════════════════════════════════════════════
# API ROUTES - Training
# ════════════════════════════════════════════════════════════════════════════════════

@app.route('/api/train/start', methods=['POST'])
def start_training():
    """Start training with selected configuration."""
    global global_state
    
    if global_state["training_active"]:
        return jsonify({"status": "error", "message": "Training already running."}), 400

    try:
        data = request.json
        policy_type = data.get('policy_type')
        dataset_path = data.get('dataset_path')
        config = data.get('config', {})
        job_name = data.get('job_name', f"{policy_type}_daksha")

        # Validate policy type
        if policy_type not in POLICY_CONFIGS:
            return jsonify({"status": "error", "message": f"Invalid policy type: {policy_type}"}), 400

        # Validate dataset
        if not dataset_path or not os.path.exists(dataset_path):
            return jsonify({"status": "error", "message": f"Invalid dataset path: {dataset_path}"}), 400

        policy_cfg = POLICY_CONFIGS[policy_type]
        dataset_name = Path(dataset_path).name
        safe_job_name = ''.join(ch if ch.isalnum() or ch in ['_', '-', '.'] else '_' for ch in job_name)
        safe_job_name = safe_job_name.strip('._') or f"{policy_type}_run"
        output_dir = f"{OUTPUT_ROOT}/{policy_type}/{dataset_name}/{safe_job_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # If dataset looks raw (missing meta/info.json), try conversion first
        info_json = Path(dataset_path) / "meta" / "info.json"
        if not info_json.exists():
            log_message(TRAIN_LOG, f"Dataset {dataset_path} missing meta/info.json — attempting Daksha B1 conversion")
            try:
                conv = run_daksha_b1_conversion(dataset_path)
                log_message(TRAIN_LOG, f"Conversion stdout:\n{conv.get('stdout', '')}")
                log_message(TRAIN_LOG, f"Conversion stderr:\n{conv.get('stderr', '')}")
                if conv.get('status') != 'success':
                    return jsonify({"status": "error", "message": "Dataset conversion failed", "details": conv}), 500
            except Exception as conv_e:
                return jsonify({"status": "error", "message": f"Conversion exception: {conv_e}"}), 500

        # Validate dataset through the real LeRobot validator before launching training
        try:
            validation_result = validate_dataset_with_lerobot(dataset_path, repo_id=f"local/{dataset_name}")
            if validation_result.get("validation_status") == "warning":
                log_message(
                    TRAIN_LOG,
                    f"Dataset validation found {len(validation_result.get('corrupted_episodes', []))} corrupted episodes in {dataset_path}",
                )
                if validation_result.get("issues"):
                    for issue in validation_result["issues"][:5]:
                        log_message(TRAIN_LOG, f"  episode {issue['episode']}: {issue['reason']}")
            else:
                log_message(TRAIN_LOG, f"Dataset validation passed for {dataset_path}")
        except Exception as validation_error:
            log_message(TRAIN_LOG, f"Dataset validation warning: {validation_error}")

        # Build environment variables
        env = os.environ.copy()
        env.update({
            'REPO_ID': f'local/{dataset_name}',
            'DATASET_ROOT': dataset_path,
            'OUTPUT_DIR': output_dir,
            'JOB_NAME': safe_job_name,
            'BATCH_SIZE': str(config.get('batch_size', policy_cfg['hyperparameters']['batch_size']['default'])),
            'STEPS': str(config.get('steps', policy_cfg['hyperparameters']['steps']['default'])),
            'DEVICE': 'cuda',
            'RUN_DATASET_CHECK': 'true',
        })

        for key in ['chunk_size', 'gradient_accumulation', 'lr', 'num_diffusion_steps', 'guidance_scale', 'hidden_dim', 'save_freq', 'log_freq']:
            if key in config:
                env[key.upper()] = str(config[key])

        # Clear log
        clear_log(TRAIN_LOG)
        log_message(TRAIN_LOG, f"Starting {policy_type} training with {job_name}")
        log_message(TRAIN_LOG, f"Dataset: {dataset_path}")
        log_message(TRAIN_LOG, f"Output: {output_dir}")
        log_message(TRAIN_LOG, f"Config: {json.dumps(config, indent=2)}")

        # Start training process
        script_path = policy_cfg['script']
        if not os.path.exists(script_path):
            return jsonify({"status": "error", "message": f"Training script not found: {script_path}"}), 404

        os.makedirs(output_dir, exist_ok=True)
        
        # Start the training script as a new session so child processes
        # are placed in the same process group. This allows us to reliably
        # terminate the whole tree later with os.killpg.
        process = subprocess.Popen(
            ['bash', script_path],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=REPO_ROOT,
            start_new_session=True,
        )

        global_state["training_process"] = process
        global_state["training_active"] = True
        global_state["training_policy"] = policy_type
        global_state["total_steps"] = int(config.get('steps', policy_cfg['hyperparameters']['steps']['default']))

        # Start log monitoring thread
        threading.Thread(target=_monitor_training_logs, args=(process,), daemon=True).start()

        return jsonify({
            "status": "success",
            "message": f"Training started for {policy_type}",
            "output_dir": output_dir,
            "job_name": job_name,
        })

    except Exception as e:
        return jsonify({"status": "error", "message": f"Training start error: {str(e)}"}), 500

def _monitor_training_logs(process):
    """Monitor and log training process output."""
    try:
        while True:
            line = process.stdout.readline()
            if not line or line == '':
                if process.poll() is not None:
                    break
            else:
                log_message(TRAIN_LOG, line.rstrip())
                # Try to parse step count from output
                if 'step' in line.lower():
                    try:
                        parts = line.split()
                        for i, part in enumerate(parts):
                            if part.lower() == 'step' and i + 1 < len(parts):
                                try:
                                    global_state["current_step"] = int(parts[i + 1].rstrip('/:'))
                                except:
                                    pass
                    except:
                        pass
    except Exception as e:
        log_message(TRAIN_LOG, f"Log monitoring error: {e}")
    finally:
        global_state["training_active"] = False
        log_message(TRAIN_LOG, "Training completed")

@app.route('/api/train/stop', methods=['POST'])
def stop_training():
    """Stop the training process."""
    global global_state
    
    if not global_state["training_active"]:
        return jsonify({"status": "error", "message": "No training running."}), 400

    try:
        if global_state["training_process"]:
            proc = global_state["training_process"]
            # If the process is still running, kill the entire process group
            try:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                # Fallback to the process methods if group kill fails
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        
        global_state["training_active"] = False
        log_message(TRAIN_LOG, "Training stopped by user")
        
        return jsonify({"status": "success", "message": "Training stopped."})
    except Exception as e:
        return jsonify({"status": "error", "message": f"Stop error: {str(e)}"}), 500

@app.route('/api/train/status', methods=['GET'])
def get_training_status():
    """Get training status and progress."""
    stats = get_process_stats(global_state["training_process"])
    progress = 0
    if global_state["total_steps"] > 0:
        progress = min(100, (global_state["current_step"] / global_state["total_steps"]) * 100)
    
    return jsonify({
        "active": global_state["training_active"],
        "policy": global_state["training_policy"],
        "current_step": global_state["current_step"],
        "total_steps": global_state["total_steps"],
        "progress": progress,
        "stats": stats,
    })

@app.route('/api/train/logs', methods=['GET'])
def get_training_logs():
    """Stream training logs in real-time."""
    return Response(stream_log(TRAIN_LOG), mimetype='text/event-stream')

# ════════════════════════════════════════════════════════════════════════════════════
# API ROUTES - Inference
# ════════════════════════════════════════════════════════════════════════════════════

@app.route('/api/inference/start_server', methods=['POST'])
def start_inference_server():
    """Start policy inference server."""
    global global_state
    
    if global_state["server_process"] and global_state["server_process"].poll() is None:
        return jsonify({"status": "error", "message": "Server already running."}), 400

    try:
        data = request.json
        policy_type = data.get('policy_type')
        checkpoint_path = data.get('checkpoint_path')
        port = data.get('port', find_available_port())

        if not checkpoint_path or not os.path.exists(checkpoint_path):
            return jsonify({"status": "error", "message": f"Invalid checkpoint path: {checkpoint_path}"}), 400

        clear_log(SERVER_LOG)
        log_message(SERVER_LOG, f"Starting {policy_type} inference server")
        log_message(SERVER_LOG, f"Checkpoint: {checkpoint_path}")
        log_message(SERVER_LOG, f"Port: {port}")

        # Build server startup command based on policy type
        script_dir = f"{DAKSHA_ROOT}/{policy_type}"
        serve_script = f"{script_dir}/serve_{policy_type}_zmq.py"

        if not os.path.exists(serve_script):
            return jsonify({"status": "error", "message": f"Serve script not found: {serve_script}"}), 404

        env = os.environ.copy()
        env['CHECKPOINT_PATH'] = checkpoint_path
        env['SERVER_PORT'] = str(port)

        process = subprocess.Popen(
            ['python', serve_script, f'--checkpoint={checkpoint_path}', f'--port={port}'],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=script_dir,
        )

        global_state["server_process"] = process
        global_state["inference_active"] = True

        threading.Thread(target=_monitor_server_logs, args=(process,), daemon=True).start()

        return jsonify({
            "status": "success",
            "message": f"Inference server started on port {port}",
            "port": port,
        })

    except Exception as e:
        return jsonify({"status": "error", "message": f"Server start error: {str(e)}"}), 500

def _monitor_server_logs(process):
    """Monitor server logs."""
    try:
        while True:
            line = process.stdout.readline()
            if not line or line == '':
                if process.poll() is not None:
                    break
            else:
                log_message(SERVER_LOG, line.rstrip())
    except Exception as e:
        log_message(SERVER_LOG, f"Log monitoring error: {e}")

@app.route('/api/inference/stop_server', methods=['POST'])
def stop_inference_server():
    """Stop the inference server."""
    global global_state
    
    try:
        if global_state["server_process"]:
            global_state["server_process"].terminate()
            try:
                global_state["server_process"].wait(timeout=5)
            except subprocess.TimeoutExpired:
                global_state["server_process"].kill()
        
        global_state["inference_active"] = False
        log_message(SERVER_LOG, "Server stopped by user")
        
        return jsonify({"status": "success", "message": "Server stopped."})
    except Exception as e:
        return jsonify({"status": "error", "message": f"Stop error: {str(e)}"}), 500

@app.route('/api/inference/logs', methods=['GET'])
def get_server_logs():
    """Stream server logs."""
    return Response(stream_log(SERVER_LOG), mimetype='text/event-stream')

@app.route('/api/checkpoints', methods=['GET'])
def list_checkpoints():
    """List available checkpoints grouped by policy and task with size details."""
    checkpoints = []
    if os.path.exists(OUTPUT_ROOT):
        for policy_dir in sorted(os.listdir(OUTPUT_ROOT)):
            policy_path = os.path.join(OUTPUT_ROOT, policy_dir)
            if not os.path.isdir(policy_path):
                continue

            for task_dir in sorted(os.listdir(policy_path)):
                task_path = os.path.join(policy_path, task_dir)
                if not os.path.isdir(task_path):
                    continue

                for run_dir in sorted(os.listdir(task_path)):
                    run_path = os.path.join(task_path, run_dir)
                    if not os.path.isdir(run_path):
                        continue

                    size_bytes = get_dir_size(run_path)
                    checkpoints.append({
                        "name": run_dir,
                        "path": run_path,
                        "model": policy_dir,
                        "task": task_dir,
                        "size_bytes": size_bytes,
                        "size_text": format_bytes(size_bytes),
                        "created": datetime.fromtimestamp(os.path.getctime(run_path)).isoformat(),
                    })

    return jsonify(sorted(checkpoints, key=lambda x: x['created'], reverse=True))

@app.route('/api/checkpoints/delete', methods=['POST'])
def delete_checkpoint():
    """Permanently delete a checkpoint."""
    data = request.json
    path = data.get('path', '').strip()
    
    if not path:
        return jsonify({"status": "error", "message": "No path provided."}), 400
    
    if not path.startswith(OUTPUT_ROOT):
        return jsonify({"status": "error", "message": "Invalid checkpoint path (security check failed)."}), 403
    
    if not os.path.exists(path):
        return jsonify({"status": "error", "message": f"Checkpoint not found: {path}"}), 404
    
    if not os.path.isdir(path):
        return jsonify({"status": "error", "message": f"Path is not a directory: {path}"}), 400
    
    try:
        checkpoint_name = os.path.basename(path)
        total_size = get_dir_size(path)
        size_gb = total_size / (1024**3)
        
        shutil.rmtree(path)
        log_message(TRAIN_LOG, f"Checkpoint deleted: {checkpoint_name} ({size_gb:.2f} GB)")
        
        return jsonify({
            "status": "success",
            "message": f"Checkpoint '{checkpoint_name}' permanently deleted ({size_gb:.2f} GB freed)",
        })
    except Exception as e:
        log_message(TRAIN_LOG, f"Error deleting checkpoint {path}: {str(e)}")
        return jsonify({"status": "error", "message": f"Deletion failed: {str(e)}"}), 500

# ════════════════════════════════════════════════════════════════════════════════════
# ERROR HANDLERS
# ════════════════════════════════════════════════════════════════════════════════════

@app.errorhandler(404)
def not_found(e):
    return jsonify({"status": "error", "message": "Endpoint not found"}), 404

@app.errorhandler(500)
def internal_error(e):
    return jsonify({"status": "error", "message": "Internal server error"}), 500

if __name__ == '__main__':
    init_ros2()
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
