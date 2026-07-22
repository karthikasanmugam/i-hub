/**
 * Daksha VLA Training and Inference UI - Frontend Logic
 */

// ════════════════════════════════════════════════════════════════════════════════════
// STATE MANAGEMENT
// ════════════════════════════════════════════════════════════════════════════════════

const state = {
    selectedPolicy: null,
    selectedDataset: null,
    policies: {},
    datasets: [],
    checkpoints: [],
    isTraining: false,
    isInference: false,
    trainingStatus: null,
};

// ════════════════════════════════════════════════════════════════════════════════════
// INITIALIZATION
// ════════════════════════════════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
    console.log('🚀 Daksha VLA UI initialized');
    loadPolicies();
    initTheme();
    loadDatasets();
    loadCheckpoints();
    setupAutoRefresh();
});

// Theme handling: family (robotic|professional) + mode (day|night)
function initTheme() {
    const saved = localStorage.getItem('daksha_theme') || 'robotic-day';
    applyTheme(saved);

    // Use only Robotics theme; provide day/night symbol buttons
    const dayBtn = document.getElementById('theme-day-btn');
    const nightBtn = document.getElementById('theme-night-btn');

    function setActiveButtons(mode) {
        if (dayBtn) {
            if (mode === 'day') {
                dayBtn.style.background = '#0ea5e9'; dayBtn.style.color = '#fff';
            } else { dayBtn.style.background = '#fff'; dayBtn.style.color = '#111827'; }
        }
        if (nightBtn) {
            if (mode === 'night') {
                nightBtn.style.background = '#0ea5e9'; nightBtn.style.color = '#fff';
            } else { nightBtn.style.background = '#fff'; nightBtn.style.color = '#111827'; }
        }
    }

    const mode = saved.endsWith('night') ? 'night' : 'day';
    setActiveButtons(mode);

    if (dayBtn) dayBtn.addEventListener('click', () => { setTheme('robotic-day'); setActiveButtons('day'); });
    if (nightBtn) nightBtn.addEventListener('click', () => { setTheme('robotic-night'); setActiveButtons('night'); });
}

function setTheme(name) {
    localStorage.setItem('daksha_theme', name);
    applyTheme(name);
}

function applyTheme(name) {
    document.body.classList.remove('theme-robotic-night', 'theme-professional-day', 'theme-professional-night');
    if (!name) name = 'robotic-day';
    const [family, mode] = name.split('-');
    if (family === 'robotic') {
        if (mode === 'night') document.body.classList.add('theme-robotic-night');
        else document.body.classList.remove('theme-robotic-night');
    } else if (family === 'professional') {
        if (mode === 'night') document.body.classList.add('theme-professional-night');
        else document.body.classList.add('theme-professional-day');
    }
}

function setupAutoRefresh() {
    // Refresh status every 2 seconds
    setInterval(() => {
        updateSystemStatus();
        if (state.isTraining) {
            updateTrainingStatus();
        }
    }, 2000);

    // Stream training logs if active
    setInterval(() => {
        if (state.isTraining) {
            streamLogs('training');
        }
    }, 1000);

    // Stream server logs if active
    setInterval(() => {
        if (state.isInference) {
            streamLogs('server');
        }
    }, 1000);
}

// ════════════════════════════════════════════════════════════════════════════════════
// POLICY MANAGEMENT
// ════════════════════════════════════════════════════════════════════════════════════

async function loadPolicies() {
    try {
        const response = await fetch('/api/policies');
        const policies = await response.json();
        state.policies = policies;
        
        const selector = document.getElementById('model-selector');
        selector.innerHTML = '';
        
        for (const [key, policy] of Object.entries(policies)) {
            const div = document.createElement('div');
            div.className = 'model-option';
            div.onclick = (evt) => selectPolicy(key, policy, evt);
            div.innerHTML = `
                <div class="model-option-name">${policy.name}</div>
                <div class="model-option-desc">${policy.description.substring(0, 30)}...</div>
            `;
            selector.appendChild(div);
        }
        
        console.log('✓ Policies loaded:', Object.keys(policies));
    } catch (error) {
        console.error('Failed to load policies:', error);
        showAlert('error', 'Failed to load policy types');
    }
}

function selectPolicy(policyKey, policyConfig, evt) {
    state.selectedPolicy = policyKey;
    
    // Update selection UI
    document.querySelectorAll('.model-option').forEach(el => {
        el.classList.remove('selected');
    });
    const clicked = evt?.currentTarget || evt?.target;
    if (clicked) {
        const card = clicked.closest('.model-option');
        if (card) card.classList.add('selected');
    }
    
    // Update hyperparameters form
    updateHyperparameters(policyConfig);
    
    console.log('✓ Selected policy:', policyKey);
    showAlert('info', `Selected ${policyConfig.name}`);
}

function updateHyperparameters(policyConfig) {
    const container = document.getElementById('hyperparameters');
    container.innerHTML = '';
    
    for (const [param, config] of Object.entries(policyConfig.hyperparameters)) {
        const group = document.createElement('div');
        group.className = 'form-group';
        
        const label = document.createElement('label');
        label.textContent = param.replace(/_/g, ' ').charAt(0).toUpperCase() + 
                           param.replace(/_/g, ' ').slice(1);
        
        let input;
        if (config.type === 'bool') {
            input = document.createElement('input');
            input.type = 'checkbox';
            input.id = `param-${param}`;
            input.checked = config.default;
        } else {
            input = document.createElement('input');
            input.type = config.type === 'float' ? 'number' : 'number';
            input.id = `param-${param}`;
            input.value = config.default;
            if (config.step) input.step = config.step;
            if (config.min !== undefined) input.min = config.min;
            if (config.max !== undefined) input.max = config.max;
        }
        
        group.appendChild(label);
        group.appendChild(input);
        container.appendChild(group);
    }
}

// ════════════════════════════════════════════════════════════════════════════════════
// DATASET MANAGEMENT
// ════════════════════════════════════════════════════════════════════════════════════

async function loadDatasets() {
    try {
        const response = await fetch('/api/datasets');
        const datasets = await response.json();
        state.datasets = datasets;
        
        // Update dataset select
        const select = document.getElementById('dataset-select');
        const initialValue = select.value;
        select.innerHTML = '<option value="">-- Select Dataset --</option>';
        
        datasets.forEach(dataset => {
            const option = document.createElement('option');
            option.value = dataset.path;
            option.textContent = `${dataset.name} (${dataset.size_gb} GB)`;
            select.appendChild(option);
        });
        
        // Update datasets list
        const list = document.getElementById('datasets-list');
        list.innerHTML = '';
        
        if (datasets.length === 0) {
            list.innerHTML = '<div style="grid-column: 1/-1; text-align: center; color: #94a3b8;">No datasets found</div>';
            return;
        }
        
        datasets.forEach(dataset => {
            const card = document.createElement('div');
            card.className = 'card';
            card.innerHTML = `
                <div class="card-title">${dataset.name}</div>
                <div class="card-description">
                    <strong>Size:</strong> ${dataset.size_gb} GB<br>
                    <strong>Created:</strong> ${new Date(dataset.created).toLocaleDateString()}<br>
                    <strong>Path:</strong> ${dataset.path}
                </div>
                <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                    <button onclick='convertDataset("${dataset.path}")' style="flex: 1; min-width: 120px;">Convert</button>
                    <button onclick='validateDataset("${dataset.path}")' style="flex: 1; min-width: 120px;">Validate</button>
                    <button onclick='selectDatasetFromList("${dataset.path}")' style="flex: 1; min-width: 120px;">Select</button>
                    <button onclick='deleteDataset("${dataset.path}", "${dataset.name}")' style="flex: 1; min-width: 120px;" class="danger">Delete</button>
                </div>
            `;
            list.appendChild(card);
        });
        
        console.log('✓ Datasets loaded:', datasets.length);
    } catch (error) {
        console.error('Failed to load datasets:', error);
        showAlert('error', 'Failed to load datasets');
    }
}

function selectDatasetFromList(path) {
    document.getElementById('dataset-select').value = path;
    const dataset = state.datasets.find(d => d.path === path);
    state.selectedDataset = path;
    
    const info = document.getElementById('dataset-info');
    info.className = 'alert alert-info';
    info.innerHTML = `✓ Selected: <strong>${dataset.name}</strong> (${dataset.size_gb} GB)`;
    
    switchTab('training');
}

async function convertDataset(path) {
    updateImportStatus('Converting dataset...', false);

    try {
        const response = await fetch('/api/datasets/convert', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path }),
        });
        const result = await response.json();

        if (response.ok) {
            updateImportStatus('Convert complete', false);
            const v = result.validation;
            const validationSummary = v
                ? `Validation: ${v.valid_episodes}/${v.total_episodes} valid (${v.corruption_rate}% corrupted)`
                : 'Validation completed';
            showAlert('success', `Convert completed. ${validationSummary}`);
            await loadDatasets();
            selectDatasetFromList(path);
        } else {
            updateImportStatus('Convert failed', true);
            const errorDetails = result.details?.stderr || result.details?.stdout || result.message || 'Unknown error';
            showAlert('error', `Convert failed: ${result.message || 'Unknown error'}`);
            console.error('Convert failed details:', result);
            console.log('Convert stderr:', errorDetails);
        }
    } catch (error) {
        updateImportStatus('Convert error', true);
        showAlert('error', `Convert request failed: ${error.message}`);
        console.error('Convert request error:', error);
    }
}

async function validateDataset(path) {
    try {
        const response = await fetch('/api/validate_dataset', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path }),
        });
        const result = await response.json();

        if (response.ok && result.status === 'success') {
            const name = path.split('/').pop() || path;
            const message = `Validation result for ${name}: ${result.valid_episodes}/${result.total_episodes} valid (${result.corruption_rate}% corrupted)`;
            showAlert('success', message);
            const info = document.getElementById('dataset-info');
            info.className = 'alert alert-info';
            info.innerHTML = `<strong>Validation:</strong> ${result.valid_episodes}/${result.total_episodes} valid, ${result.corruption_rate}% corrupted`;
        } else {
            showAlert('error', `Validation failed: ${result.message || 'Unknown error'}`);
            console.error('Validation failed details:', result);
        }
    } catch (error) {
        showAlert('error', `Validation request failed: ${error.message}`);
        console.error('Validation request error:', error);
    }
}

// ════════════════════════════════════════════════════════════════════════════════════
// IMPORT / CONVERSION UI
// ════════════════════════════════════════════════════════════════════════════════════

function showImportDialog() {
    const source = prompt('Enter absolute source path of the raw Daksha dataset on this server (e.g. /home/user/raw_dataset):');
    if (!source) return;

    const destName = prompt('Optional destination name under dataset root (leave blank to use source basename):') || undefined;

    // Start import and conversion
    importDataset({ source_path: source, dest_name: destName });
}

async function importDataset(payload) {
    updateImportStatus('Starting import...');

    try {
        const response = await fetch('/api/datasets/import', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });

        const result = await response.json();

        if (response.ok) {
            updateImportStatus('Conversion succeeded — validating dataset...', false);
            // Show validation summary if present
            if (result.validation) {
                const v = result.validation;
                const msg = `Validation: ${v.valid_episodes}/${v.total_episodes} valid (${v.corruption_rate}% corrupted)`;
                showAlert('success', `Import complete: ${msg}`);
            } else {
                showAlert('success', 'Import and conversion completed successfully');
            }

            // Refresh datasets list and auto-select the new dataset
            await loadDatasets();
            if (result.dataset_path) {
                selectDatasetFromList(result.dataset_path);
            }
            updateImportStatus('');
        } else {
            const err = result.message || 'Import failed';
            updateImportStatus('Import failed', true);
            showAlert('error', `Import error: ${err}`);
            console.error('Import error details:', result);
        }
    } catch (error) {
        updateImportStatus('Import error', true);
        showAlert('error', `Import request failed: ${error.message}`);
        console.error('Import request failed:', error);
    }
}

function updateImportStatus(text, isError = false) {
    const el = document.getElementById('import-status');
    if (!el) return;
    if (!text) {
        el.innerHTML = '';
        return;
    }
    el.style.color = isError ? '#ef4444' : '#10b981';
    el.innerHTML = `${text}`;
}

// ════════════════════════════════════════════════════════════════════════════════════
// TRAINING MANAGEMENT
// ════════════════════════════════════════════════════════════════════════════════════

async function startTraining() {
    if (!state.selectedPolicy) {
        showAlert('error', 'Please select a model');
        return;
    }
    
    const datasetPath = document.getElementById('dataset-select').value;
    if (!datasetPath) {
        showAlert('error', 'Please select a dataset');
        return;
    }
    
    const jobName = document.getElementById('job-name').value || `daksha_${state.selectedPolicy}`;
    
    // Collect hyperparameters
    const config = {};
    document.querySelectorAll('#hyperparameters input').forEach(input => {
        const param = input.id.replace('param-', '');
        config[param] = input.type === 'checkbox' ? input.checked : 
                       input.type === 'number' ? parseFloat(input.value) : input.value;
    });
    
    try {
        const response = await fetch('/api/train/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                policy_type: state.selectedPolicy,
                dataset_path: datasetPath,
                config: config,
                job_name: jobName,
            }),
        });
        
        const result = await response.json();
        
        if (response.ok) {
            state.isTraining = true;
            updateTrainingUI(true);
            showAlert('success', result.message);
            console.log('✓ Training started:', result.output_dir);
        } else {
            showAlert('error', result.message || 'Failed to start training');
        }
    } catch (error) {
        console.error('Training start error:', error);
        showAlert('error', 'Error starting training');
    }
}

async function stopTraining() {
    try {
        const response = await fetch('/api/train/stop', { method: 'POST' });
        const result = await response.json();
        
        if (response.ok) {
            state.isTraining = false;
            updateTrainingUI(false);
            showAlert('success', result.message);
        } else {
            showAlert('error', result.message);
        }
    } catch (error) {
        console.error('Training stop error:', error);
        showAlert('error', 'Error stopping training');
    }
}

async function updateTrainingStatus() {
    try {
        const response = await fetch('/api/train/status');
        const status = await response.json();
        
        state.trainingStatus = status;
        
        // Update UI
        const indicator = document.getElementById('train-status-indicator');
        const statusText = document.getElementById('train-status');
        const stepText = document.getElementById('train-step');
        const progressText = document.getElementById('train-progress');
        const progressFill = document.getElementById('progress-fill');
        const progressLabel = document.getElementById('progress-text');
        
        if (status.active) {
            indicator.classList.remove('inactive');
            indicator.classList.add('active');
            statusText.textContent = `Training (${status.policy})`;
            stepText.textContent = `${status.current_step} / ${status.total_steps}`;
            progressText.textContent = `${Math.round(status.progress)}%`;
            progressFill.style.width = `${status.progress}%`;
            progressLabel.textContent = `${Math.round(status.progress)}%`;
            
            state.isTraining = true;
        } else {
            indicator.classList.add('inactive');
            indicator.classList.remove('active');
            statusText.textContent = 'Idle';
            state.isTraining = false;
        }
    } catch (error) {
        console.error('Status update error:', error);
    }
}

function updateTrainingUI(isTraining) {
    document.getElementById('train-start-btn').disabled = isTraining;
    document.getElementById('train-stop-btn').disabled = !isTraining;
    document.getElementById('model-selector').style.opacity = isTraining ? '0.5' : '1';
    document.getElementById('dataset-select').disabled = isTraining;
}

async function streamLogs(type) {
    const endpoint = type === 'training' ? '/api/train/logs' : '/api/inference/logs';
    const containerId = type === 'training' ? 'training-logs' : 'server-logs';
    
    try {
        const response = await fetch(endpoint);
        const reader = response.body.getReader();
        const container = document.getElementById(containerId);
        
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            
            const text = new TextDecoder().decode(value);
            const lines = text.split('\n').filter(l => l.startsWith('data: '));
            
            lines.forEach(line => {
                const message = line.replace('data: ', '');
                if (message) {
                    const logLine = document.createElement('div');
                    logLine.className = 'log-line';
                    logLine.innerHTML = `<span class="log-message">${escapeHtml(message)}</span>`;
                    container.appendChild(logLine);
                    container.scrollTop = container.scrollHeight;
                }
            });
        }
    } catch (error) {
        console.error('Log streaming error:', error);
    }
}

// ════════════════════════════════════════════════════════════════════════════════════
// INFERENCE MANAGEMENT
// ════════════════════════════════════════════════════════════════════════════════════

async function loadCheckpoints() {
    try {
        const response = await fetch('/api/checkpoints');
        const checkpoints = await response.json();
        state.checkpoints = checkpoints;

        const select = document.getElementById('checkpoint-select');
        select.innerHTML = '<option value="">-- Select Checkpoint --</option>';

        checkpoints.forEach(checkpoint => {
            const option = document.createElement('option');
            option.value = checkpoint.path;
            option.textContent = `${checkpoint.model} / ${checkpoint.task} / ${checkpoint.name} (${checkpoint.size_text})`;
            select.appendChild(option);
        });

        const list = document.getElementById('checkpoints-list');
        list.innerHTML = '';

        if (checkpoints.length === 0) {
            list.innerHTML = '<div style="grid-column: 1/-1; text-align: center; color: #94a3b8;">No checkpoints found</div>';
            return;
        }

        checkpoints.forEach(checkpoint => {
            const card = document.createElement('div');
            card.className = 'card';
            card.innerHTML = `
                <div class="card-title">${checkpoint.model} → ${checkpoint.task}</div>
                <div class="card-description">
                    <strong>Run:</strong> ${checkpoint.name}<br>
                    <strong>Folder Size:</strong> ${checkpoint.size_text}<br>
                    <strong>Created:</strong> ${new Date(checkpoint.created).toLocaleString()}<br>
                    <strong>Path:</strong> ${checkpoint.path}
                </div>
                <div style="display: flex; gap: 8px;">
                    <button onclick='selectCheckpoint("${checkpoint.path}")' style="flex: 1;">Load</button>
                    <button onclick='deleteCheckpoint("${checkpoint.path}", "${checkpoint.name}")' style="flex: 1;" class="danger">Delete</button>
                </div>
            `;
            list.appendChild(card);
        });

        console.log('✓ Checkpoints loaded:', checkpoints.length);
    } catch (error) {
        console.error('Failed to load checkpoints:', error);
        showAlert('error', 'Failed to load checkpoints');
    }
}

function selectCheckpoint(path) {
    document.getElementById('checkpoint-select').value = path;
    switchTab('inference');
}

async function deleteDataset(path, name) {
    const confirmed = confirm(`⚠️ PERMANENTLY DELETE dataset "${name}"?\n\nThis action cannot be undone. All files will be deleted.`);
    
    if (!confirmed) {
        console.log('Dataset deletion cancelled');
        return;
    }
    
    try {
        const response = await fetch('/api/datasets/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: path })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showAlert('success', data.message);
            loadDatasets();
        } else {
            showAlert('error', `Failed to delete: ${data.message}`);
        }
    } catch (error) {
        console.error('Delete error:', error);
        showAlert('error', `Error deleting dataset: ${error.message}`);
    }
}

async function deleteCheckpoint(path, name) {
    const confirmed = confirm(`⚠️ PERMANENTLY DELETE checkpoint "${name}"?\n\nThis action cannot be undone. All checkpoint files will be deleted.`);
    
    if (!confirmed) {
        console.log('Checkpoint deletion cancelled');
        return;
    }
    
    try {
        const response = await fetch('/api/checkpoints/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: path })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showAlert('success', data.message);
            loadCheckpoints();
        } else {
            showAlert('error', `Failed to delete: ${data.message}`);
        }
    } catch (error) {
        console.error('Delete error:', error);
        showAlert('error', `Error deleting checkpoint: ${error.message}`);
    }
}

async function startServer() {
    const checkpointPath = document.getElementById('checkpoint-select').value;
    const port = document.getElementById('server-port').value;
    
    if (!checkpointPath) {
        showAlert('error', 'Please select a checkpoint');
        return;
    }
    
    try {
        const response = await fetch('/api/inference/start_server', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                policy_type: 'generic',
                checkpoint_path: checkpointPath,
                port: parseInt(port),
            }),
        });
        
        const result = await response.json();
        
        if (response.ok) {
            state.isInference = true;
            updateInferenceUI(true);
            showAlert('success', result.message);
        } else {
            showAlert('error', result.message);
        }
    } catch (error) {
        console.error('Server start error:', error);
        showAlert('error', 'Error starting server');
    }
}

async function stopServer() {
    try {
        const response = await fetch('/api/inference/stop_server', { method: 'POST' });
        const result = await response.json();
        
        if (response.ok) {
            state.isInference = false;
            updateInferenceUI(false);
            showAlert('success', result.message);
        } else {
            showAlert('error', result.message);
        }
    } catch (error) {
        console.error('Server stop error:', error);
        showAlert('error', 'Error stopping server');
    }
}

function updateInferenceUI(isRunning) {
    document.getElementById('server-start-btn').disabled = isRunning;
    document.getElementById('server-stop-btn').disabled = !isRunning;
    
    const indicator = document.getElementById('server-status-indicator');
    const statusText = document.getElementById('server-status');
    
    if (isRunning) {
        indicator.classList.remove('inactive');
        indicator.classList.add('active');
        statusText.textContent = 'Online';
    } else {
        indicator.classList.add('inactive');
        indicator.classList.remove('active');
        statusText.textContent = 'Offline';
    }
}

// ════════════════════════════════════════════════════════════════════════════════════
// SYSTEM STATUS
// ════════════════════════════════════════════════════════════════════════════════════

async function updateSystemStatus() {
    try {
        const response = await fetch('/api/status');
        const status = await response.json();
        
        document.getElementById('cpu-usage').textContent = `${status.system.cpu_percent.toFixed(1)}%`;
        document.getElementById('gpu-memory').textContent = `${status.system.memory_percent.toFixed(1)}%`;
    } catch (error) {
        console.error('Status update error:', error);
    }
}

// ════════════════════════════════════════════════════════════════════════════════════
// UI HELPERS
// ════════════════════════════════════════════════════════════════════════════════════

function switchTab(tabName, evt) {
    // Hide all tabs
    document.querySelectorAll('.tab-content').forEach(tab => {
        tab.classList.remove('active');
    });
    document.querySelectorAll('.tab').forEach(tab => {
        tab.classList.remove('active');
    });
    
    // Show selected tab
    document.getElementById(tabName).classList.add('active');
    const target = evt?.currentTarget || evt?.target;
    if (target && target.classList) {
        target.classList.add('active');
    }
}

function showAlert(type, message) {
    const types = {
        success: 'alert-success',
        error: 'alert-error',
        info: 'alert-info',
    };
    
    const icons = {
        success: '✓',
        error: '✗',
        info: 'ℹ',
    };
    
    // Create alert element
    const alert = document.createElement('div');
    alert.className = `alert ${types[type]}`;
    alert.style.position = 'fixed';
    alert.style.top = '20px';
    alert.style.right = '20px';
    alert.style.zIndex = '9999';
    alert.style.minWidth = '320px';
    alert.style.maxWidth = '560px';
    alert.style.backdropFilter = 'blur(8px)';
    alert.style.textShadow = '0 1px 2px rgba(15, 23, 42, 0.15)';
    alert.innerHTML = `<span>${icons[type]}</span><span>${message}</span>`;
    
    document.body.appendChild(alert);
    
    // Auto-remove after 5 seconds
    setTimeout(() => {
        alert.style.opacity = '0';
        alert.style.transition = 'opacity 0.3s ease';
        setTimeout(() => alert.remove(), 300);
    }, 5000);
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatBytes(bytes) {
    if (!bytes && bytes !== 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let value = Number(bytes);
    let unitIndex = 0;

    while (value >= 1024 && unitIndex < units.length - 1) {
        value /= 1024;
        unitIndex++;
    }

    return `${value.toFixed(value >= 100 ? 0 : 2)} ${units[unitIndex]}`;
}

// ════════════════════════════════════════════════════════════════════════════════════
// TAB SWITCHING (with proper event handling)
// ════════════════════════════════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.tab').forEach(tab => {
        tab.addEventListener('click', function() {
            const tabName = this.textContent.includes('Training') ? 'training' :
                           this.textContent.includes('Inference') ? 'inference' :
                           this.textContent.includes('Datasets') ? 'datasets' :
                           'checkpoints';
            
            switchTab(tabName);
            
            // Refresh data when switching to certain tabs
            if (tabName === 'datasets') loadDatasets();
            if (tabName === 'checkpoints') loadCheckpoints();
        });
    });
});

console.log('✓ Frontend application loaded');
