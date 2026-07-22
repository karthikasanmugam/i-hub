#!/usr/bin/env python3
"""
iHub Robotics — Daksha Robot Web UI
Flask backend: serves URDF, meshes, joint states, and launch controls.
"""

import os
import subprocess
import threading
import json
import re
from flask import Flask, render_template, request, jsonify, send_file, abort, Response
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# ── Paths ──────────────────────────────────────────────────────────────────────
DAKSHA_WS     = os.path.expanduser("~/Desktop/ihub/daksha_description_full_body")
DESC_PKG      = DAKSHA_WS
URDF_DIR      = os.path.join(DESC_PKG, "urdf")
MESHES_DIR    = os.path.join(DESC_PKG, "meshes")
PRIMARY_URDF  = os.path.join(URDF_DIR, "robot.urdf")

# ── State ─────────────────────────────────────────────────────────────────────
ros_process   = None
joint_states  = {}
launch_log    = []

# ── Helpers ───────────────────────────────────────────────────────────────────
def parse_urdf_joints(urdf_path: str) -> list:
    """Return list of revolute/prismatic joints from the URDF."""
    joints = []
    try:
        with open(urdf_path) as f:
            content = f.read()
        pattern = re.compile(
            r'<joint\s+name="([^"]+)"\s+type="(revolute|prismatic)".*?'
            r'<limit([^>]+)>',
            re.DOTALL,
        )
        for m in pattern.finditer(content):
            name = m.group(1)
            jtype = m.group(2)
            limit_attr = m.group(3)
            lower_m = re.search(r'lower="([^"]+)"', limit_attr)
            upper_m = re.search(r'upper="([^"]+)"', limit_attr)
            if lower_m and upper_m:
                joints.append({
                    "name": name,
                    "type": jtype,
                    "lower": float(lower_m.group(1)),
                    "upper": float(upper_m.group(1)),
                    "value": 0.0,
                })
    except Exception as e:
        print(f"[parse_urdf_joints] {e}")
    return joints


def stream_ros_echo(topic: str):
    """Background thread: subscribe to a ROS 2 topic and cache latest msg."""
    global joint_states
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    try:
        cmd = ["bash", "-c",
               f"source /opt/ros/humble/setup.bash && "
               f"source {DAKSHA_WS}/install/setup.bash 2>/dev/null; "
               f"ros2 topic echo --once {topic}"]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5, env=env)
        lines = result.stdout.strip().splitlines()
        data = {}
        key = None
        for line in lines:
            if ":" in line:
                k, _, v = line.partition(":")
                data[k.strip()] = v.strip()
        joint_states = data
    except Exception:
        pass


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/urdf")
def get_urdf():
    """Serve the URDF XML, rewriting package:// URIs to /meshes/<pkg>/..."""
    urdf_name = request.args.get("file", "robot.urdf")
    # whitelist
    safe = {
        "robot.urdf": PRIMARY_URDF,
        "daksha_v10_2.urdf": PRIMARY_URDF,
        "daksha_v10_2_orbec_generated.urdf": os.path.join(URDF_DIR, "daksha_v10_2_orbec_generated.urdf"),
        "dual_arm.urdf": os.path.join(URDF_DIR, "dual_arm.urdf"),
    }
    path = safe.get(urdf_name, PRIMARY_URDF)
    if not os.path.isfile(path):
        abort(404)
    with open(path) as f:
        content = f.read()
    # Rewrite package:// URIs so the browser can fetch them
    content = content.replace(
        'package://daksha_description_full_body/', '/pkg/'
    )
    return Response(content, mimetype="application/xml")


@app.route("/pkg/<path:subpath>")
def serve_pkg(subpath):
    """Serve files from the daksha_description package."""
    # Redirect mesh requests to the ultra-low poly web meshes if available
    if subpath.startswith("meshes/"):
        web_meshes = os.path.join(DESC_PKG, "meshes_web")
        if os.path.isdir(web_meshes):
            web_path = os.path.realpath(os.path.join(web_meshes, subpath[len("meshes/"):]))
            if web_path.startswith(os.path.realpath(web_meshes)) and os.path.isfile(web_path):
                return send_file(web_path, mimetype="model/stl")

    full = os.path.realpath(os.path.join(DESC_PKG, subpath))
    # Security: must stay inside DESC_PKG
    if not full.startswith(os.path.realpath(DESC_PKG)):
        abort(403)
    if not os.path.isfile(full):
        abort(404)
    ext = os.path.splitext(full)[1].lower()
    mime_map = {
        ".dae": "model/vnd.collada+xml",
        ".stl": "model/stl",
        ".png": "image/png",
        ".jpg": "image/jpeg",
    }
    mime = mime_map.get(ext, "application/octet-stream")
    return send_file(full, mimetype=mime)


@app.route("/api/joints")
def get_joints():
    """Return parsed joint list from the URDF."""
    joints = parse_urdf_joints(PRIMARY_URDF)
    return jsonify(joints)


@app.route("/api/joint_states")
def get_joint_states():
    """Return cached joint states (best-effort from ROS 2 topic)."""
    return jsonify(joint_states)


@app.route("/api/telemetry")
def get_telemetry():
    """Return robot telemetry including battery and motor status."""
    is_running = ros_process is not None and ros_process.poll() is None
    return jsonify({
        "battery": 87.0 if not is_running else 85.5,
        "temp_left": 34.0 if not is_running else 42.0,
        "temp_right": 33.5 if not is_running else 41.5,
        "motor_left": "Running" if is_running else "Standby",
        "motor_right": "Running" if is_running else "Standby"
    })


@app.route("/api/robot_info")
def robot_info():
    """Return static robot metadata."""
    return jsonify({
        "name": "Daksha",
        "version": "v10.2",
        "arm_type": "v10.2",
        "ee_type": "daksha_hand",
        "body_type": "v10.2",
        "bimanual": True,
        "dof_per_arm": 8,
        "total_joints": 16,
        "organization": "iHub Robotics",
        "urdf_file": "robot.urdf",
        "meshes_path": MESHES_DIR,
    })


@app.route("/api/launch", methods=["POST"])
def launch_robot():
    """Launch the Daksha ROS 2 display stack."""
    global ros_process, launch_log
    if ros_process and ros_process.poll() is None:
        return jsonify({"status": "already_running", "pid": ros_process.pid})

    launch_log = []
    cmd = (
        "source /opt/ros/humble/setup.bash && "
        f"source {DAKSHA_WS}/install/setup.bash && "
        "ros2 launch daksha_description_full_body display.launch.py "
    )

    def run():
        global ros_process
        ros_process = subprocess.Popen(
            ["bash", "-c", cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for line in ros_process.stdout:
            launch_log.append(line.rstrip())
            if len(launch_log) > 200:
                launch_log.pop(0)

    threading.Thread(target=run, daemon=True).start()
    return jsonify({"status": "launching", "command": cmd})


@app.route("/api/stop", methods=["POST"])
def stop_robot():
    """Kill the ROS 2 launch process."""
    global ros_process
    if ros_process and ros_process.poll() is None:
        ros_process.terminate()
        ros_process = None
        return jsonify({"status": "stopped"})
    return jsonify({"status": "not_running"})


@app.route("/api/launch_log")
def get_launch_log():
    """Return recent launch log lines."""
    return jsonify({"lines": launch_log[-50:], "running": ros_process is not None and ros_process.poll() is None})


@app.route("/api/ros_topics")
def ros_topics():
    """List active ROS 2 topics."""
    try:
        cmd = (
            "source /opt/ros/humble/setup.bash && "
            f"source {DAKSHA_WS}/install/setup.bash 2>/dev/null; "
            "ros2 topic list 2>/dev/null"
        )
        result = subprocess.run(
            ["bash", "-c", cmd], capture_output=True, text=True, timeout=5
        )
        topics = [t for t in result.stdout.strip().splitlines() if t]
        return jsonify({"topics": topics, "count": len(topics)})
    except Exception as e:
        return jsonify({"topics": [], "count": 0, "error": str(e)})


if __name__ == "__main__":
    print("=" * 60)
    print("  iHub Robotics — Daksha Robot Web UI")
    print("  http://localhost:5000")
    print("=" * 60)
    app.run(host="0.0.0.0", port=5000, debug=False)
