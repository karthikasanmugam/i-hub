document.addEventListener('DOMContentLoaded', () => {
    const promptInput = document.getElementById('prompt-input');
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');
    const topStatus = document.getElementById('top-status');
    const topStatusText = document.getElementById('top-status-text');
    const pulseDot = document.querySelector('.pulse-dot');
    const logConsole = document.getElementById('log-console');
    const clockElement = document.getElementById('sys-clock');

    // Update Clock with Milliseconds to look high-tech
    setInterval(() => {
        const now = new Date();
        clockElement.textContent = now.toLocaleTimeString('en-US', { hour12: false }) + '.' + Math.floor(now.getMilliseconds() / 100).toString();
    }, 100);

    function addLog(message, type = 'info') {
        const time = new Date().toLocaleTimeString('en-US', { hour12: false });
        const entry = document.createElement('div');
        entry.className = `log-entry ${type}`;
        entry.textContent = `[${time}] ${message}`;
        logConsole.appendChild(entry);
        logConsole.scrollTop = logConsole.scrollHeight; // Auto-scroll to bottom
    }

    function updateStatus(state, label) {
        pulseDot.className = 'pulse-dot ' + state;
        topStatusText.textContent = label;
        
        if (state === 'active') {
            topStatus.style.borderColor = 'rgba(16, 185, 129, 0.4)';
            topStatus.style.background = 'rgba(16, 185, 129, 0.1)';
            topStatusText.style.color = '#10b981';
        } else if (state === 'error') {
            topStatus.style.borderColor = 'rgba(239, 68, 68, 0.4)';
            topStatus.style.background = 'rgba(239, 68, 68, 0.1)';
            topStatusText.style.color = '#ef4444';
        } else {
            topStatus.style.borderColor = 'rgba(255,255,255,0.05)';
            topStatus.style.background = 'rgba(0,0,0,0.4)';
            topStatusText.style.color = 'inherit';
        }
    }

    startBtn.addEventListener('click', async () => {
        const prompt = promptInput.value.trim();
        if (!prompt) {
            addLog('ERROR: Task instruction cannot be empty.', 'error');
            updateStatus('error', 'INPUT ERROR');
            
            // Input field shake effect for feedback
            promptInput.style.transform = 'translateX(10px)';
            setTimeout(() => promptInput.style.transform = 'translateX(-10px)', 100);
            setTimeout(() => promptInput.style.transform = 'translateX(0)', 200);
            
            promptInput.focus();
            return;
        }

        addLog(`Transmitting policy to GR00T Engine: "${prompt}"`, 'info');
        updateStatus('idle', 'TRANSMITTING...');
        
        try {
            const response = await fetch('/api/instruct', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ prompt })
            });
            
            const data = await response.json();
            
            if (response.ok) {
                addLog('Transmission successful. Inference actively running.', 'success');
                updateStatus('active', 'POLICY EXECUTING');
            } else {
                addLog(`Transmission failed: ${data.message}`, 'error');
                updateStatus('error', 'SYSTEM FAULT');
            }
        } catch (error) {
            addLog(`Connection error: ${error.message}`, 'error');
            updateStatus('error', 'CONNECTION LOST');
        }
    });

    stopBtn.addEventListener('click', async () => {
        addLog('Initiating emergency halt sequence...', 'warning');
        
        try {
            const response = await fetch('/api/stop', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                }
            });
            
            const data = await response.json();
            
            if (response.ok) {
                addLog('System halted successfully. Returned to standby.', 'success');
                updateStatus('idle', 'SYSTEM STANDBY');
                promptInput.value = '';
            } else {
                addLog(`Halt failed: ${data.message}`, 'error');
                updateStatus('error', 'HALT FAILED');
            }
        } catch (error) {
            addLog(`Connection error during halt: ${error.message}`, 'error');
            updateStatus('error', 'CONNECTION ERROR');
        }
    });

    promptInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            startBtn.click();
        }
    });
});
