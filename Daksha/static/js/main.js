/**
 * main.js  —  iHub Robotics Daksha Dashboard
 * Handles UI state, API calls, joint controls, launch management.
 */

'use strict';

// ── State ─────────────────────────────────────────────────────
let viewer       = null;
let jointsList   = [];
let rosRunning   = false;
let logInterval  = null;
let activeView   = 'viewer';
let currentURDF  = 'daksha_v10_2.urdf';
let lastNotifiedBatteryThreshold = 100;
let isLightMode  = false;

// ── Boot ─────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  // Load theme preference
  const savedTheme = localStorage.getItem('theme');
  if (savedTheme === 'light') {
    isLightMode = true;
    document.documentElement.classList.add('light-mode');
    const themeIcon = document.getElementById('theme-icon');
    if (themeIcon) themeIcon.textContent = '🌙';
  }

  initViewer();
  await loadURDF(currentURDF);
  fetchRobotInfo();
  fetchTopics();
  fetchJoints();
  updateLaunchPreview();
  startPolling();

  // Config listeners
  ['cfg-arm','cfg-ee','cfg-body','cfg-bimanual'].forEach(id => {
    document.getElementById(id)?.addEventListener('change', updateLaunchPreview);
  });
});

// ── Viewer Init ───────────────────────────────────────────────
function initViewer() {
  viewer = new URDFViewer('robot-canvas', 'urdf-viewer-container');
}

async function loadURDF(filename) {
  currentURDF = filename;
  if (viewer) {
    await viewer.loadFromURL(`/api/urdf?file=${filename}`);
    // Re-populate joint sliders after new URDF loads
    fetchJoints();
  }
}

function switchView(name) {
  activeView = name;
  document.querySelectorAll('.view-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  
  // ALWAYS keep 3D viewer active so we can see it in background of Joints/Log
  document.getElementById('view-viewer').classList.add('active');
  
  if (name !== 'viewer') {
    document.getElementById(`view-${name}`)?.classList.add('active');
  }
  document.getElementById(`nav-${name}`)?.classList.add('active');

  if (name === 'log') fetchLog();
  if (name === 'viewer') {
    // force resize
    setTimeout(() => viewer?._onResize(), 100);
  }
}

// ── Robot Info ────────────────────────────────────────────────
async function fetchRobotInfo() {
  try {
    const res  = await fetch('/api/robot_info');
    const data = await res.json();
    set('ri-name',    data.name);
    set('ri-version', data.version);
    set('ri-arms',    data.bimanual ? 'Bimanual' : 'Single');
    set('ri-dof',     data.dof_per_arm);
    set('ri-ee',      data.ee_type);
    set('ri-body',    data.body_type);
  } catch(e) { console.error('robot_info', e); }
}

// ── ROS Topics ────────────────────────────────────────────────
async function fetchTopics() {
  try {
    const res  = await fetch('/api/ros_topics');
    const data = await res.json();
    const list = document.getElementById('topic-list');
    set('t-topics', data.count);
    if (data.topics.length === 0) {
      list.innerHTML = '<span class="muted">No active topics</span>';
      return;
    }
    list.innerHTML = data.topics
      .map(t => `<div class="topic-item">${escHtml(t)}</div>`)
      .join('');
    // Update ROS status based on topic count
    updateROSStatus(data.count > 0);
  } catch(e) {
    document.getElementById('topic-list').innerHTML = '<span class="muted">ROS not running</span>';
  }
}

// ── Joints ────────────────────────────────────────────────────
async function fetchJoints() {
  try {
    const res    = await fetch('/api/joints');
    jointsList   = await res.json();
    renderJointCards(jointsList);
  } catch(e) { console.error('joints', e); }
}

function renderJointCards(joints) {
  const grid = document.getElementById('joints-grid');
  if (!grid) return;
  grid.innerHTML = '';
  joints.forEach((j, i) => {
    const id    = `joint-slider-${i}`;
    const valId = `joint-val-${i}`;
    const lower = j.lower.toFixed(3);
    const upper = j.upper.toFixed(3);
    const card  = document.createElement('div');
    card.className = 'joint-card';
    card.innerHTML = `
      <div class="joint-top">
        <span class="joint-name">${escHtml(j.name)}</span>
        <span class="joint-type-badge">${escHtml(j.type)}</span>
      </div>
      <input  type="range" class="joint-slider" id="${id}"
              min="${lower}" max="${upper}" step="0.001" value="0"
              oninput="onJointInput(${i}, this.value, '${valId}', '${escHtml(j.name)}')"/>
      <div class="joint-range">
        <span>${lower} rad</span>
        <span>${upper} rad</span>
      </div>
      <div class="joint-value" id="${valId}">0.000 rad</div>
    `;
    grid.appendChild(card);
  });
}

function onJointInput(index, value, valId, jointName) {
  const rad = parseFloat(value);
  document.getElementById(valId).textContent = rad.toFixed(3) + ' rad';
  if (viewer) viewer.setJointValue(jointName, rad);
}

function resetAllJoints() {
  jointsList.forEach((_, i) => {
    const slider = document.getElementById(`joint-slider-${i}`);
    const valEl  = document.getElementById(`joint-val-${i}`);
    if (slider) { slider.value = 0; }
    if (valEl)  { valEl.textContent = '0.000 rad'; }
    if (viewer) viewer.setJointValue(jointsList[i].name, 0);
  });
  showToast('All joints reset to zero', 'success');
}

// ── Launch Control ────────────────────────────────────────────
async function toggleLaunch() {
  if (rosRunning) {
    await stopRobot();
  } else {
    await launchRobot();
  }
}

async function launchRobot() {
  try {
    const res  = await fetch('/api/launch', { method: 'POST' });
    const data = await res.json();
    if (data.status === 'launching' || data.status === 'already_running') {
      rosRunning = true;
      updateLaunchBtn(true);
      updateROSStatus(true);
      showToast('🚀 Daksha launch started!', 'success');
      startLogPolling();
    }
  } catch(e) {
    showToast('Launch failed: ' + e.message, 'error');
  }
}

async function stopRobot() {
  try {
    await fetch('/api/stop', { method: 'POST' });
    rosRunning = false;
    updateLaunchBtn(false);
    updateROSStatus(false);
    stopLogPolling();
    showToast('Robot stopped', '');
  } catch(e) {
    showToast('Stop failed: ' + e.message, 'error');
  }
}

function updateLaunchBtn(running) {
  const btn   = document.getElementById('launch-btn');
  const icon  = document.getElementById('launch-icon');
  const label = document.getElementById('launch-label');
  btn.classList.toggle('running', running);
  icon.textContent  = running ? '⏹' : '▶';
  label.textContent = running ? 'Stop Robot' : 'Launch Robot';
}

// ── Launch Log ────────────────────────────────────────────────
let logPollTimer = null;
function startLogPolling() { logPollTimer = setInterval(fetchLog, 1500); }
function stopLogPolling()  { clearInterval(logPollTimer); logPollTimer = null; }

async function fetchLog() {
  try {
    const res  = await fetch('/api/launch_log');
    const data = await res.json();
    rosRunning = data.running;
    updateLaunchBtn(data.running);
    updateROSStatus(data.running);

    const body = document.getElementById('log-body');
    if (data.lines.length === 0) {
      body.innerHTML = '<span class="muted">No output yet…</span>';
      return;
    }
    body.innerHTML = data.lines.map(line => {
      let cls = '';
      if (/error|ERROR/i.test(line))   cls = 'error';
      else if (/warn|WARN/i.test(line)) cls = 'warn';
      else if (/info|INFO/i.test(line)) cls = 'info';
      return `<div class="log-line ${cls}">${escHtml(line)}</div>`;
    }).join('');
    body.scrollTop = body.scrollHeight;
  } catch(e) { /* ignore */ }
}

function clearLog() {
  document.getElementById('log-body').innerHTML = '<span class="muted">Cleared.</span>';
}

// ── Status Updates ────────────────────────────────────────────
function updateROSStatus(online) {
  const pill = document.getElementById('ros-status-pill');
  const dot  = document.getElementById('ros-dot');
  const txt  = document.getElementById('ros-status-text');
  if (online) {
    pill.classList.remove('offline');
    dot.classList.remove('offline');
    txt.textContent = 'ROS Online';
  } else {
    pill.classList.add('offline');
    dot.classList.add('offline');
    txt.textContent = 'ROS Offline';
  }
}

// ── Launch Preview ────────────────────────────────────────────
function updateLaunchPreview() {
  const arm     = document.getElementById('cfg-arm')?.value     || 'v10.2';
  const ee      = document.getElementById('cfg-ee')?.value      || 'daksha_hand';
  const body    = document.getElementById('cfg-body')?.value    || 'v10.2';
  const biman   = document.getElementById('cfg-bimanual')?.checked ? 'true' : 'false';
  const el = document.getElementById('launch-cmd-preview');
  if (el) {
    el.textContent =
      `ros2 launch daksha_description display_daksha.launch.py ` +
      `arm_type:=${arm} ee_type:=${ee} body_type:=${body} bimanual:=${biman}`;
  }
}

// ── Device Buttons ─────────────────────────────────────────────
function openDevice(name) {
  const urls = {
    camera:  'http://localhost:8080',
    vla:     'http://localhost:5001',
    gripper: 'http://localhost:8082',
    nav:     'http://localhost:8083',
  };
  const url = urls[name];
  if (url) {
    showToast(`Opening ${name} interface…`, '');
    window.open(url, '_blank');
  }
}

// ── Polling ───────────────────────────────────────────────────
function startPolling() {
  // Poll topics every 5s
  setInterval(fetchTopics, 5000);
  // Poll log if running
  setInterval(() => {
    if (rosRunning) fetchLog();
  }, 2000);
  // Fake telemetry (replace with real ROS2 bridge when available)
  setInterval(updateTelemetry, 3000);
}

async function updateTelemetry() {
  try {
    const res = await fetch('/api/telemetry');
    const data = await res.json();
    const battery = data.battery;
    set('t-battery', battery.toFixed(1));
    set('t-temp-l', data.temp_left.toFixed(1));
    set('t-temp-r', data.temp_right.toFixed(1));

    // Battery Warning UI & Notification Logic
    const batEl = document.getElementById('t-battery');
    if (batEl) {
      if (battery <= 45) {
        batEl.style.color = '#ff4d4d';
        batEl.classList.add('battery-alert-anim');
      } else {
        batEl.style.color = '';
        batEl.classList.remove('battery-alert-anim');
      }
    }

    if (battery <= 45) {
      const threshold = Math.ceil(battery / 5) * 5;
      if (lastNotifiedBatteryThreshold > 45) {
        showToast(`Warning: Battery low (${battery.toFixed(1)}%)`, 'error');
        lastNotifiedBatteryThreshold = threshold;
      } else if (threshold < lastNotifiedBatteryThreshold) {
        showToast(`Warning: Battery critical (${battery.toFixed(1)}%)`, 'error');
        lastNotifiedBatteryThreshold = threshold;
      }
    } else {
      lastNotifiedBatteryThreshold = 100;
    }

    // Motor status with animation
    const lBadge = document.getElementById('left-motor-status');
    const rBadge = document.getElementById('right-motor-status');
    if (lBadge && rBadge) {
      lBadge.textContent = data.motor_left;
      rBadge.textContent = data.motor_right;
      if (data.motor_left === 'Running') {
        lBadge.classList.add('pulse-anim');
        rBadge.classList.add('pulse-anim');
      } else {
        lBadge.classList.remove('pulse-anim');
        rBadge.classList.remove('pulse-anim');
      }
    }
  } catch (e) {
    console.error('Telemetry fetch failed', e);
  }
}

// ── Toast ─────────────────────────────────────────────────────
let toastTimer = null;
function showToast(msg, type = '') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className   = `toast show ${type}`.trim();
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.classList.remove('show'); }, 3000);
}

// ── Helpers ───────────────────────────────────────────────────
function set(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val ?? '--';
}
function escHtml(str) {
  return String(str)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;')
    .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function toggleTheme() {
  isLightMode = !isLightMode;
  const themeIcon = document.getElementById('theme-icon');
  if (isLightMode) {
    document.documentElement.classList.add('light-mode');
    if (themeIcon) themeIcon.textContent = '🌙';
    localStorage.setItem('theme', 'light');
    showToast('Switched to Day Mode', 'success');
  } else {
    document.documentElement.classList.remove('light-mode');
    if (themeIcon) themeIcon.textContent = '☀';
    localStorage.setItem('theme', 'dark');
    showToast('Switched to Night Shield', '');
  }
}
