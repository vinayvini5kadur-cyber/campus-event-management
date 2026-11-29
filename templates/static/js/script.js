/**
 * Campus Event Management System - Modern JavaScript
 * Handles Lucide icons, client-side interactivity, live search filters,
 * modal management, and QR Code camera scanning & API attendance submission.
 */

document.addEventListener('DOMContentLoaded', function () {
    // 1. Initialize Lucide Icons if available
    initIcons();

    // 2. Initialize Bootstrap Tooltips & Popovers
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function (tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });

    // 3. Client-side Event Filter & Search (Instant Filtering)
    const liveSearchInput = document.getElementById('liveEventSearch');
    if (liveSearchInput) {
        liveSearchInput.addEventListener('input', function (e) {
            const query = e.target.value.toLowerCase().trim();
            const eventCards = document.querySelectorAll('.event-search-item');

            eventCards.forEach(card => {
                const title = card.getAttribute('data-title') || '';
                const venue = card.getAttribute('data-venue') || '';
                const category = card.getAttribute('data-category') || '';

                if (title.includes(query) || venue.includes(query) || category.includes(query)) {
                    card.style.display = '';
                } else {
                    card.style.display = 'none';
                }
            });
        });
    }

    // 4. Auto-dismiss Alert messages after 6 seconds
    const alerts = document.querySelectorAll('.alert:not(.alert-permanent)');
    alerts.forEach(alert => {
        setTimeout(() => {
            try {
                const bsAlert = new bootstrap.Alert(alert);
                bsAlert.close();
            } catch (err) {}
        }, 6000);
    });

    // 5. Setup QR Code Scanner for Attendance Page if reader element exists
    initQrScanner();
});

/**
 * Helper to safely call lucide.createIcons()
 */
function initIcons() {
    if (typeof lucide !== 'undefined' && lucide.createIcons) {
        lucide.createIcons();
    }
}

/**
 * Initializes HTML5 Camera QR Scanner on Attendance Marking Page
 */
function initQrScanner() {
    const readerElement = document.getElementById('qr-reader');
    if (!readerElement) return;

    const eventId = readerElement.getAttribute('data-event-id');
    const resultBox = document.getElementById('scan-result-alert');
    const manualTokenInput = document.getElementById('manual_qr_token');
    const manualSubmitBtn = document.getElementById('manual-submit-btn');

    let isProcessing = false;

    // Beep sound generator using Web Audio API (no external audio files needed)
    function playBeep(success = true) {
        try {
            const ctx = new (window.AudioContext || window.webkitAudioContext)();
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.connect(gain);
            gain.connect(ctx.destination);

            if (success) {
                osc.frequency.setValueAtTime(800, ctx.currentTime);
                osc.frequency.setValueAtTime(1200, ctx.currentTime + 0.1);
            } else {
                osc.frequency.setValueAtTime(400, ctx.currentTime);
                osc.frequency.setValueAtTime(250, ctx.currentTime + 0.15);
            }
            gain.gain.setValueAtTime(0.3, ctx.currentTime);
            osc.start();
            osc.stop(ctx.currentTime + 0.3);
        } catch (e) {
            // Audio context blocked or unsupported
        }
    }

    function showStatus(message, isSuccess, studentData = null) {
        if (!resultBox) return;
        resultBox.className = `alert alert-${isSuccess ? 'success' : 'danger'} alert-modern alert-dismissible fade show shadow-sm`;
        
        let detailsHtml = '';
        if (studentData) {
            detailsHtml = `
                <div class="mt-2 pt-2 border-top border-2" style="border-color: rgba(0,0,0,0.08) !important;">
                    <div><strong>Student:</strong> ${studentData.student_name}</div>
                    <div><strong>Email:</strong> ${studentData.email}</div>
                    <div><strong>Department:</strong> ${studentData.department || 'N/A'}</div>
                    <div><strong>Timestamp:</strong> ${studentData.marked_at}</div>
                </div>
            `;
        }

        resultBox.innerHTML = `
            <div class="d-flex align-items-start gap-2 flex-grow-1">
                <i data-lucide="${isSuccess ? 'check-circle-2' : 'alert-circle'}" class="fs-4 flex-shrink-0 mt-1"></i>
                <div class="flex-grow-1">
                    <div class="fw-bold">${message}</div>
                    ${detailsHtml}
                </div>
            </div>
            <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
        `;
        resultBox.style.display = 'block';
        initIcons();
    }

    // Process scanned or manually submitted token
    async function submitAttendanceToken(token) {
        if (!token || isProcessing) return;
        isProcessing = true;

        if (manualSubmitBtn) {
            manualSubmitBtn.disabled = true;
            manualSubmitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Verifying...';
        }

        try {
            const response = await fetch('/api/attendance/mark', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify({
                    qr_token: token.trim(),
                    event_id: eventId
                })
            });

            const data = await response.json();

            if (response.ok && data.success) {
                playBeep(true);
                showStatus(data.message, true, data);
                updateAttendanceTable(data);
                incrementCounters();
                if (manualTokenInput) manualTokenInput.value = '';
            } else {
                playBeep(false);
                showStatus(data.message || 'Verification failed.', false, data.already_marked ? data : null);
            }
        } catch (err) {
            playBeep(false);
            showStatus('Network error while verifying QR token. Please try again.', false);
        } finally {
            if (manualSubmitBtn) {
                manualSubmitBtn.disabled = false;
                manualSubmitBtn.innerHTML = '<i data-lucide="check-circle" class="me-1"></i>Mark Attendance';
                initIcons();
            }
            // Allow next scan after 2 seconds cooldown
            setTimeout(() => {
                isProcessing = false;
            }, 2000);
        }
    }

    // Manual Form Submission
    const manualForm = document.getElementById('manual-attendance-form');
    if (manualForm) {
        manualForm.addEventListener('submit', function (e) {
            e.preventDefault();
            const token = manualTokenInput.value;
            submitAttendanceToken(token);
        });
    }

    // Dynamically update recent scans table without full reload
    function updateAttendanceTable(data) {
        const tableBody = document.getElementById('recent-scans-tbody');
        if (!tableBody) return;

        // Remove empty placeholder row if exists
        const emptyRow = document.getElementById('no-scans-placeholder');
        if (emptyRow) emptyRow.remove();

        const newRow = document.createElement('tr');
        newRow.className = 'table-success animate__animated animate__fadeIn';
        newRow.innerHTML = `
            <td><strong>${data.student_name}</strong></td>
            <td>${data.email}</td>
            <td><span class="badge bg-light text-dark border">${data.department || 'General'}</span></td>
            <td><span class="status-chip present"><i data-lucide="check" style="width:12px;height:12px;"></i>Present</span></td>
            <td><small class="text-muted">${data.marked_at}</small></td>
        `;
        tableBody.insertBefore(newRow, tableBody.firstChild);
        initIcons();
    }

    function incrementCounters() {
        const presentCounter = document.getElementById('counter-present');
        if (presentCounter) {
            const current = parseInt(presentCounter.textContent) || 0;
            presentCounter.textContent = current + 1;
        }
    }

    // Check if Html5Qrcode is available
    if (typeof Html5Qrcode !== 'undefined') {
        const html5QrCode = new Html5Qrcode("qr-reader");
        const qrConfig = { fps: 10, qrbox: { width: 250, height: 250 } };

        const startScanning = () => {
            Html5Qrcode.getCameras().then(devices => {
                if (devices && devices.length) {
                    html5QrCode.start(
                        { facingMode: "environment" },
                        qrConfig,
                        (decodedText) => {
                            if (!isProcessing) {
                                submitAttendanceToken(decodedText);
                            }
                        },
                        (errorMessage) => {
                            // parse error, ignore
                        }
                    ).catch(err => {
                        console.warn("Camera start failed, fallback to manual token entry:", err);
                        const fallbackNotice = document.getElementById('camera-fallback-msg');
                        if (fallbackNotice) fallbackNotice.style.display = 'block';
                    });
                }
            }).catch(err => {
                console.warn("Unable to get cameras:", err);
                const fallbackNotice = document.getElementById('camera-fallback-msg');
                if (fallbackNotice) fallbackNotice.style.display = 'block';
            });
        };

        // Start scanning automatically
        startScanning();
    }
}
