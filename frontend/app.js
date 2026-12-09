/* ============================================================
   MediCodeAI — Frontend Application Logic
   Handles: Upload, Realtime Analysis, Progress UI, Report
   ============================================================ */

'use strict';

/* ── Global State ─────────────────────────────────────────── */
let _analysisResult = null;   // last /api/v1/analyze response
let _currentClaimId = null;   // claim ID for human review
let _selectedFile   = null;   // File object
let _extractedMetadata = {
  documentId: null,
  caseId: null,
  patientId: null,
  providerId: null,
  isManualPatientId: false,
  isManualProviderId: false,
};

/* ── Utility ───────────────────────────────────────────────── */
function escapeHtml(str) {
  if (str == null) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}



function setMetaHint(elId, type, text) {
  const container = document.getElementById(elId);
  if (!container) return;
  if (!text) {
    container.innerHTML = '';
    return;
  }
  let icon = '';
  let cls = 'meta-hint-muted';
  if (type === 'success') {
    cls = 'meta-hint-success';
    icon = '<i data-lucide="check-circle" style="width:12px;height:12px;"></i>';
  } else if (type === 'amber') {
    cls = 'meta-hint-amber';
    icon = '<i data-lucide="alert-circle" style="width:12px;height:12px;"></i>';
  } else if (type === 'scanning') {
    cls = 'meta-hint-muted';
    icon = '<i data-lucide="loader-2" class="spin" style="width:12px;height:12px;"></i>';
  }
  container.innerHTML = `<span class="${cls}">${icon} ${escapeHtml(text)}</span>`;
  if (window.lucide) window.lucide.createIcons();
}

/* ── DOM Ready ─────────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', () => {

  /* Initialise Lucide icons */
  if (window.lucide) window.lucide.createIcons();

  /* ── Navigation ────────────────────────────────────────── */
  const navItems  = document.querySelectorAll('.nav-item');
  const tabViews  = document.querySelectorAll('.tab-view');
  const resTabs   = document.querySelectorAll('.res-tab');
  const resViews  = document.querySelectorAll('.res-subview');

  window.switchTab = function(tabName) {
    navItems.forEach(n => n.classList.remove('active'));
    tabViews.forEach(v => v.classList.remove('active'));

    const nav  = document.querySelector(`.nav-item[data-tab="${tabName}"]`);
    const view = document.getElementById(`view-${tabName}`);

    if (nav)  nav.classList.add('active');
    if (view) view.classList.add('active');

    // Special behavior when moving out of new-claim, maybe reset it.
  };

  navItems.forEach(item => {
    item.addEventListener('click', () => {
      if(!item.disabled) switchTab(item.dataset.tab);
    });
  });

  // Result Tabs logic
  resTabs.forEach(item => {
    item.addEventListener('click', () => {
      resTabs.forEach(n => n.classList.remove('active'));
      resViews.forEach(v => v.classList.remove('active'));
      item.classList.add('active');
      const subview = document.getElementById(`res-view-${item.dataset.resTab}`);
      if(subview) subview.classList.add('active');
    });
  });

  /* Default: show "dashboard" tab on load */
  switchTab('dashboard');

  /* Auto-refresh claims register when user clicks Claims tab */
  navItems.forEach(item => {
    item.addEventListener('click', () => {
      if (item.dataset.tab === 'claims') loadClaimsRegister();
    });
  });

  window.closeEvidenceDrawer = function() {
    el('evidence-drawer-overlay')?.classList?.remove('open');
    el('evidence-drawer')?.classList?.remove('open');
  };

  el('evidence-drawer-overlay')?.addEventListener('click', closeEvidenceDrawer);

  /* Demo hook for the recent claims table */
  window.mockRunDemo = function() {
    switchTab('result');
  };

  /* ── Initialize All Sections ────────────────────────────── */
  initUploadSection();
  initDemoWorkflow();
  loadStartupStatus();
  fetchAuditLogs();
  loadDashboard();   // ← Live dashboard data

  // Initialize HR queue counts from static HTML
  setTimeout(() => {
    if (typeof updateHRCounts === 'function') updateHRCounts();
    if (window.lucide) window.lucide.createIcons();
  }, 200);
});

/* ════════════════════════════════════════════════════════════
   LIVE DASHBOARD DATA
════════════════════════════════════════════════════════════ */

/** Master loader: stats + recent claims + reports */
window.loadDashboard = async function() {
  await Promise.all([loadDashboardStats(), loadRecentClaims()]);
};

async function loadDashboardStats() {
  try {
    const res = await fetch('/api/v1/dashboard-stats');
    if (!res.ok) return;
    const d = await res.json();

    // Dashboard stat cards
    const totalEl = el('dash-total-claims');
    if (totalEl) totalEl.textContent = d.total_claims.toLocaleString();
    const aprRateEl = el('dash-approval-rate');
    if (aprRateEl) aprRateEl.textContent = d.total_claims === 0 ? '—' : `${d.approval_rate}%`;
    const revEl = el('dash-review-count');
    if (revEl) revEl.textContent = d.review_count.toLocaleString();
    const aprEl = el('dash-approved-count');
    if (aprEl) aprEl.textContent = d.approved_count.toLocaleString();

    // Last updated timestamp
    const updEl = el('dash-stats-updated');
    if (updEl && d.timestamp) {
      const ts = new Date(d.timestamp + 'Z').toLocaleString();
      updEl.textContent = `Live data · Last updated: ${ts}`;
    }

    // Reports tab stat cards (same data)
    const setText_ = (id, v) => { const e = el(id); if (e) e.textContent = v; };
    setText_('rpt-approval-rate',   d.total_claims === 0 ? '—' : `${d.approval_rate}%`);
    setText_('rpt-total-claims',    d.total_claims.toLocaleString());
    setText_('rpt-approved-count',  d.approved_count.toLocaleString());
    setText_('rpt-avg-denial',      d.total_claims === 0 ? '—' : `${d.avg_denial_risk}%`);
    setText_('rpt-review-count',    d.review_count.toLocaleString());
    setText_('rpt-audit-count',     d.total_audit_events.toLocaleString());
    setText_('rpt-human-reviewed',  d.total_reviewed.toLocaleString());
    if (el('rpt-stats-updated') && d.timestamp) {
      el('rpt-stats-updated').textContent = `Live data · Last updated: ${new Date(d.timestamp + 'Z').toLocaleString()}`;
    }

  } catch (e) {
    console.warn('Dashboard stats fetch failed:', e);
  }
}

async function loadRecentClaims() {
  const tbody = document.getElementById('dash-recent-claims-body');
  if (!tbody) return;
  try {
    const res = await fetch('/api/v1/claims/recent?limit=8');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const d = await res.json();

    if (!d.claims || d.claims.length === 0) {
      tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:16px;">No claims yet — upload a document to analyze your first claim.</td></tr>';
      return;
    }

    tbody.innerHTML = d.claims.map(c => `
      <tr>
        <td style="font-family:monospace;font-size:0.82rem;">${c.claim_id}</td>
        <td>${c.patient_id}</td>
        <td>${c.icd10_code !== '—' ? `<span class="code-chip">${c.icd10_code}</span>` : '—'}</td>
        <td><span style="font-size:0.78rem;color:${c.risk_level === 'HIGH' ? 'var(--rose)' : c.risk_level === 'MEDIUM' ? 'var(--amber)' : 'var(--emerald)'}">${c.risk_level}</span></td>
        <td><span class="badge ${c.badge_class}">${c.status.replace(/_/g,' ')}</span></td>
        <td style="font-size:0.8rem;color:var(--text-muted);">${c.created_at}</td>
      </tr>
    `).join('');
  } catch (e) {
    if (tbody) tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:12px;">Could not load claims data.</td></tr>';
    console.warn('Recent claims fetch failed:', e);
  }
}

window.loadClaimsRegister = async function() {
  const tbody = document.getElementById('claims-register-body');
  if (!tbody) return;
  try {
    const res = await fetch('/api/v1/claims/recent?limit=50');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const d = await res.json();

    if (!d.claims || d.claims.length === 0) {
      tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:16px;">No claims in the database yet. Analyze a document to create the first claim.</td></tr>';
      return;
    }

    tbody.innerHTML = d.claims.map(c => `
      <tr>
        <td style="font-family:monospace;font-size:0.82rem;">${c.claim_id}</td>
        <td>${c.patient_id}</td>
        <td>${c.provider_id}</td>
        <td>${c.icd10_code !== '—' ? `<span class="code-chip">${c.icd10_code}</span>` : '—'}</td>
        <td><span style="font-size:0.78rem;font-weight:600;color:${c.risk_level === 'HIGH' ? 'var(--rose)' : c.risk_level === 'MEDIUM' ? 'var(--amber)' : 'var(--emerald)'}">${c.risk_level}</span></td>
        <td><span class="badge ${c.badge_class}">${c.status.replace(/_/g,' ')}</span></td>
        <td style="font-size:0.8rem;color:var(--text-muted);">${c.created_at}</td>
        <td><button class="btn btn-outline btn-sm" onclick="switchTab('human-review')">Review</button></td>
      </tr>
    `).join('');
  } catch (e) {
    if (tbody) tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-muted);">Could not load claims register.</td></tr>';
    console.warn('Claims register fetch failed:', e);
  }
};

/* ════════════════════════════════════════════════════════════
   STARTUP STATUS
════════════════════════════════════════════════════════════ */
async function loadStartupStatus() {
  try {
    const res = await fetch('/api/v1/startup-status');
    if (!res.ok) return;
    const data = await res.json();

    // KB status dot
    const allOk = Object.values(data).every(v => v === true || typeof v === 'string');
    const dot   = document.getElementById('kb-dot');
    const label = document.getElementById('kb-label');

    if (dot && label) {
      if (data.icd10_kb && data.cpt_hcpcs_parquet) {
        dot.className   = 'kb-dot active';
        label.textContent = 'ICD-10 + CPT/HCPCS Loaded';
      } else {
        dot.className   = 'kb-dot warning';
        label.textContent = 'Some datasets unavailable';
      }
    }

    // Dashboard status panel
    const panel = document.getElementById('startup-status-body');
    if (panel) {
      const rows = Object.entries(data)
        .filter(([k]) => k !== 'timestamp')
        .map(([k, v]) => {
          const ok   = v === true;
          const icon = ok ? '✓' : (v === false ? '✗' : 'ℹ');
          const cls  = ok ? 'text-emerald' : (v === false ? 'text-rose' : 'text-amber');
          return `<div class="check-row"><span>${k.replace(/_/g,' ')}</span><strong class="${cls}">${icon} ${typeof v === 'boolean' ? (ok ? 'Available' : 'Unavailable') : v}</strong></div>`;
        })
        .join('');

      panel.innerHTML = `
        <p style="font-size:0.78rem;color:var(--text-muted);margin-bottom:12px;">
          Startup validation run at: ${data.timestamp || '—'}
        </p>
        <div class="review-checklist">${rows}</div>
      `;
    }
  } catch(e) {
    const dot = document.getElementById('kb-dot');
    if (dot) dot.className = 'kb-dot error';
  }
}

/* ════════════════════════════════════════════════════════════
   UPLOAD & ANALYZE SECTION
════════════════════════════════════════════════════════════ */
function initUploadSection() {
  const dropzone     = document.getElementById('dropzone');
  const fileInput    = document.getElementById('file-input');
  const btnAnalyze   = document.getElementById('btn-analyze');
  const btnClear     = document.getElementById('btn-clear-file');
  const btnNewUpload = document.getElementById('btn-new-upload');
  const btnDlJson    = document.getElementById('btn-dl-json');
  const inpPat       = el('inp-patient-id');
  const inpProv      = el('inp-provider-id');

  // Initial state: empty fields with descriptive placeholder
  if (inpPat) {
    inpPat.value = '';
    inpPat.placeholder = 'Auto-detected from document / Enter patient ID';
    inpPat.addEventListener('input', () => {
      _extractedMetadata.isManualPatientId = true;
      const v = inpPat.value.trim();
      if (v) {
        setMetaHint('patient-id-hint', 'success', `User entered: ${v}`);
      } else {
        setMetaHint('patient-id-hint', 'muted', 'Auto-detected from document / Enter patient ID');
      }
    });
  }

  if (inpProv) {
    inpProv.value = '';
    inpProv.placeholder = 'Auto-detected from document / Enter provider ID';
    inpProv.addEventListener('input', () => {
      _extractedMetadata.isManualProviderId = true;
      const v = inpProv.value.trim();
      if (v) {
        setMetaHint('provider-id-hint', 'success', `User entered: ${v}`);
      } else {
        setMetaHint('provider-id-hint', 'muted', 'Auto-detected from document / Enter provider ID');
      }
    });
  }

  if (dropzone && fileInput) {
    /* Drag events */
    ['dragenter','dragover'].forEach(ev =>
      dropzone.addEventListener(ev, e => { e.preventDefault(); dropzone.classList.add('drag-over'); })
    );
    ['dragleave','drop'].forEach(ev =>
      dropzone.addEventListener(ev, e => {
        e.preventDefault();
        dropzone.classList.remove('drag-over');
        if (ev === 'drop' && e.dataTransfer?.files?.[0]) handleFileSelected(e.dataTransfer.files[0]);
      })
    );

    dropzone.addEventListener('click', (e) => {
      if (e.target.id === 'file-input') return;
      if (e.target.id === 'btn-clear-file' || e.target.closest('#btn-clear-file')) return;
      // Always look up the current file-input in case the dropzone was re-rendered
      const currentInput = document.getElementById('file-input');
      if (currentInput) currentInput.click();
    });
  }

  document.getElementById('dropzone-click')?.addEventListener('click', e => {
    e.stopPropagation();
    if (fileInput) fileInput.click();
  });

  fileInput?.addEventListener('change', () => {
    if (fileInput.files?.[0]) handleFileSelected(fileInput.files[0]);
  });

  /* Clear file */
  btnClear?.addEventListener('click', e => {
    e.stopPropagation();
    clearFile();
  });

  /* Analyze button */
  btnAnalyze?.addEventListener('click', runAnalysis);

  /* New upload / JSON download */
  btnNewUpload?.addEventListener('click', () => {
    document.getElementById('report-card')?.classList.add('hidden');
    document.getElementById('upload-section')?.classList.remove('hidden');
    clearFile();
    _analysisResult = null;
    _currentClaimId = null;
  });

  btnDlJson?.addEventListener('click', downloadJson);

  /* Human review buttons in report */
  document.getElementById('btn-hr-approve')?.addEventListener('click', () => submitHumanReview('APPROVE'));
  document.getElementById('btn-hr-modify')?.addEventListener('click',  () => submitHumanReview('EDIT'));
  document.getElementById('btn-hr-reject')?.addEventListener('click',  () => submitHumanReview('REJECT'));
}

/* ── File selected ────────────────────────────────────────── */
function handleFileSelected(file) {
  if (!file) return;
  _selectedFile = file;

  const ext      = file.name.split('.').pop().toLowerCase();
  const allowed  = ['pdf','png','jpg','jpeg','webp','json','txt'];

  if (!allowed.includes(ext)) {
    showError(`Unsupported file format: .${ext}. Please upload PDF, PNG, JPG, JPEG, WEBP, JSON, or TXT.`);
    clearFile();
    return;
  }

  // 13. When a new document is selected, reset previous claim's extracted metadata
  _extractedMetadata = {
    documentId: null,
    caseId: null,
    patientId: null,
    providerId: null,
    isManualPatientId: false,
    isManualProviderId: false,
  };

  const inpPat  = el('inp-patient-id');
  const inpProv = el('inp-provider-id');
  if (inpPat) {
    inpPat.value = '';
    inpPat.placeholder = 'Scanning document for Patient ID…';
  }
  if (inpProv) {
    inpProv.value = '';
    inpProv.placeholder = 'Scanning document for Provider ID…';
  }
  setMetaHint('patient-id-hint', 'scanning', 'Scanning document for Patient ID…');
  setMetaHint('provider-id-hint', 'scanning', 'Scanning document for Provider ID…');

  const dropzone = el('dropzone');
  if (dropzone) {
    const icons = { pdf:'file-text', png:'image', jpg:'image', jpeg:'image', webp:'image', json:'braces', txt:'file' };
    const iconName = icons[ext] || 'file';
    
    dropzone.innerHTML = `
      <input type="file" id="file-input" hidden>
      <div class="file-selected-box">
        <i data-lucide="${iconName}" class="file-selected-icon"></i>
        <div class="file-selected-info">
          <span class="file-selected-name" title="${escapeHtml(file.name)}">${escapeHtml(file.name)}</span>
          <span class="file-selected-meta">${formatBytes(file.size)} • ${ext.toUpperCase()}</span>
        </div>
        <button type="button" class="btn-clear-file" id="btn-clear-file" title="Remove file">
          <i data-lucide="x"></i>
        </button>
      </div>
    `;

    const fileInput = el('file-input');
    fileInput?.addEventListener('change', () => {
      if (fileInput.files?.[0]) handleFileSelected(fileInput.files[0]);
    });

    el('btn-clear-file')?.addEventListener('click', (e) => {
      e.stopPropagation();
      clearFile();
    });
  }

  const btnAnalyze = el('btn-analyze');
  if (btnAnalyze) {
    btnAnalyze.disabled = false;
    btnAnalyze.textContent = `Analyze ${ext.toUpperCase()}`;
  }

  if (window.lucide) window.lucide.createIcons();

  // Run async document extraction to extract actual patient/provider IDs
  extractDocumentMetadata(file);
}

async function extractDocumentMetadata(file) {
  try {
    const fd = new FormData();
    fd.append('file', file);

    const res = await fetch('/api/v1/extract-metadata', { method: 'POST', body: fd });
    if (!res.ok) {
      console.warn('Metadata extraction call returned HTTP', res.status);
      const inpPat  = el('inp-patient-id');
      const inpProv = el('inp-provider-id');
      if (inpPat && !_extractedMetadata.isManualPatientId) {
        inpPat.value = '';
        inpPat.placeholder = 'Not found in document';
        setMetaHint('patient-id-hint', 'amber', 'Not found in document');
      }
      if (inpProv && !_extractedMetadata.isManualProviderId) {
        inpProv.value = '';
        inpProv.placeholder = 'Not found in document';
        setMetaHint('provider-id-hint', 'amber', 'Not found in document');
      }
      return;
    }

    const data = await res.json();
    _extractedMetadata.documentId = data.document_id;
    _extractedMetadata.caseId     = data.case_id;
    _extractedMetadata.patientId  = data.patient_id;
    _extractedMetadata.providerId = data.provider_id;

    // Patient ID
    const inpPat = el('inp-patient-id');
    if (inpPat && !_extractedMetadata.isManualPatientId) {
      if (data.patient_id) {
        inpPat.value = data.patient_id;
        inpPat.placeholder = 'Auto-detected from document / Enter patient ID';
        setMetaHint('patient-id-hint', 'success', `Auto-detected: ${data.patient_id}`);
      } else {
        inpPat.value = '';
        inpPat.placeholder = 'Not found in document';
        setMetaHint('patient-id-hint', 'amber', 'Not found in document');
      }
    }

    // Provider ID
    const inpProv = el('inp-provider-id');
    if (inpProv && !_extractedMetadata.isManualProviderId) {
      if (data.provider_id) {
        inpProv.value = data.provider_id;
        inpProv.placeholder = 'Auto-detected from document / Enter provider ID';
        setMetaHint('provider-id-hint', 'success', `Auto-detected: ${data.provider_id}`);
      } else {
        inpProv.value = '';
        inpProv.placeholder = 'Not found in document';
        setMetaHint('provider-id-hint', 'amber', 'Not found in document');
      }
    }
  } catch (err) {
    console.warn('Metadata extraction error:', err);
    const inpPat  = el('inp-patient-id');
    const inpProv = el('inp-provider-id');
    if (inpPat && !_extractedMetadata.isManualPatientId) {
      inpPat.value = '';
      inpPat.placeholder = 'Not found in document';
      setMetaHint('patient-id-hint', 'amber', 'Not found in document');
    }
    if (inpProv && !_extractedMetadata.isManualProviderId) {
      inpProv.value = '';
      inpProv.placeholder = 'Not found in document';
      setMetaHint('provider-id-hint', 'amber', 'Not found in document');
    }
  }
}

function clearFile() {
  _selectedFile = null;
  _extractedMetadata = {
    documentId: null,
    caseId: null,
    patientId: null,
    providerId: null,
    isManualPatientId: false,
    isManualProviderId: false,
  };

  const inpPat  = el('inp-patient-id');
  const inpProv = el('inp-provider-id');
  if (inpPat) {
    inpPat.value = '';
    inpPat.placeholder = 'Auto-detected from document / Enter patient ID';
  }
  if (inpProv) {
    inpProv.value = '';
    inpProv.placeholder = 'Auto-detected from document / Enter provider ID';
  }
  setMetaHint('patient-id-hint', 'muted', '');
  setMetaHint('provider-id-hint', 'muted', '');

  const dropzone = el('dropzone');
  if (dropzone) {
    dropzone.innerHTML = `
      <input type="file" id="file-input" hidden>
      <i data-lucide="upload-cloud" class="upload-icon"></i>
      <p>Drop medical report here</p>
      <span class="file-types">PDF • PNG • JPG • JSON • TXT</span>
    `;

    const fileInput = el('file-input');
    fileInput?.addEventListener('change', () => {
      if (fileInput.files?.[0]) handleFileSelected(fileInput.files[0]);
    });
  }

  const btnAnalyze = el('btn-analyze');
  if (btnAnalyze) {
    btnAnalyze.disabled = true;
    btnAnalyze.textContent = 'Analyze Claim';
  }

  if (window.lucide) window.lucide.createIcons();
}

/* ── Run Analysis ─────────────────────────────────────────── */
async function runAnalysis() {
  if (!_selectedFile) {
    showError('Please select a file first.');
    return;
  }

  const btnAnalyze = el('btn-analyze');
  if (btnAnalyze) {
    btnAnalyze.disabled = true;
    btnAnalyze.innerHTML = `<i data-lucide="loader-2" class="spin"></i> Analyzing Document…`;
    if (window.lucide) window.lucide.createIcons();
  }

  try {
    const patientInputVal  = el('inp-patient-id')?.value?.trim();
    const providerInputVal = el('inp-provider-id')?.value?.trim();

    // 14. Validate that displayed patient_id/provider_id belong to CURRENT uploaded document or were explicitly entered
    const finalPatientId  = patientInputVal || _extractedMetadata.patientId || 'NOT_FOUND';
    const finalProviderId = providerInputVal || _extractedMetadata.providerId || 'NOT_FOUND';

    const form = new FormData();
    form.append('file', _selectedFile);
    form.append('patient_id', finalPatientId);
    form.append('provider_id', finalProviderId);
    if (_extractedMetadata.documentId) {
      form.append('document_id', _extractedMetadata.documentId);
    }
    if (_extractedMetadata.caseId) {
      form.append('case_id', _extractedMetadata.caseId);
    }

    const res = await fetch('/api/v1/analyze', { method: 'POST', body: form });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      const msg = errData.detail?.message || errData.detail || `HTTP ${res.status}`;
      showError(msg);
      return;
    }

    const data = await res.json();
    _analysisResult = data;
    _currentClaimId = data.claim_data?.claim_id || data.case_id;

    // Render report, stay on new-claim tab, reveal report-card
    renderReport(data);
    populateClinicalTab(data.clinical_extraction || data.clinical_information || {});
    fetchAuditLogs();

    // Stay on new-claim tab — just toggle visibility
    if (window.switchTab) switchTab('new-claim');
    document.getElementById('upload-section')?.classList.add('hidden');
    document.getElementById('report-card')?.classList.remove('hidden');

    // Activate first result sub-tab (Overview) so it's visible
    document.querySelectorAll('.res-tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.res-subview').forEach(v => v.classList.remove('active'));
    const firstTab = document.querySelector('.res-tab[data-res-tab="overview"]');
    const firstView = document.getElementById('res-view-overview');
    if (firstTab)  firstTab.classList.add('active');
    if (firstView) firstView.classList.add('active');

    showToast(`✓ Analysis complete for ${data.case_id || 'Claim'}`);

    // Refresh dashboard stats + recent claims to reflect the new claim
    loadDashboard();

  } catch (err) {
    showError('Analysis failed: ' + err.message);
  } finally {
    if (btnAnalyze) {
      btnAnalyze.disabled = false;
      const ext = _selectedFile ? _selectedFile.name.split('.').pop().toUpperCase() : 'CLAIM';
      btnAnalyze.textContent = `Analyze ${ext}`;
      if (window.lucide) window.lucide.createIcons();
    }
  }
}

/* ── Progress Helpers ─────────────────────────────────────── */
function resetProgress() {
  document.querySelectorAll('.prog-step').forEach(el => {
    el.dataset.state = 'pending';
    const detail = el.querySelector('.ps-detail');
    if (detail) detail.textContent = '—';
  });
}

function setStageState(id, state, detail) {
  const el = document.getElementById(id);
  if (!el) return;
  el.dataset.state = state;
  if (detail) {
    const d = el.querySelector('.ps-detail');
    if (d) d.textContent = detail;
  }
}

function setStageDetail(id, detail) {
  const el = document.getElementById(id);
  if (!el) return;
  const d = el.querySelector('.ps-detail');
  if (d) d.textContent = detail;
}

/* ════════════════════════════════════════════════════════════
   RENDER FULL REPORT
════════════════════════════════════════════════════════════ */
function setText(id, text) {
  const e = el(id);
  if (e) e.textContent = text;
}

function renderReport(data) {
  // Map data to the new UI structure instead of the old one

  // Sticky header
  setText('res-case-id', data.case_id || '—');
  const overallSt = data.overall_status || data.final_status || 'NEEDS_REVIEW';
  setText('res-status-badge', overallSt.replace(/_/g, ' '));

  // Resolved patient, provider, and document identifiers
  const patVal  = data.patient_id || data.claim_data?.patient_id || (data.input?.patient_id && data.input.patient_id !== 'NOT_FOUND' ? data.input.patient_id : null) || 'Not found in document';
  const provVal = data.provider_id || data.claim_data?.provider_id || (data.input?.provider_id && data.input.provider_id !== 'NOT_FOUND' ? data.input.provider_id : null) || 'Not found in document';
  const docVal  = data.document_id || data.claim_data?.document_id || data.case_id || '—';

  setText('res-patient-id', patVal);
  setText('res-provider-id', provVal);
  setText('res-document-id', docVal);

  setText('rpt-case-id-val', data.case_id || '—');
  setText('rpt-doc-id-val', docVal);
  setText('rpt-patient-id-val', patVal);
  setText('rpt-provider-id-val', provVal);
  
  // Insurance Validation Sub-tab
  const ins = data.insurance_review || {};
  const pol = ins.policy_validation || {};
  const auth = ins.authorization_validation || {};
  
  setText('ins-provider-plan', pol.provider_plan || data.claim_data?.insurance_provider || '—');
  const resolvedInsPolId = pol.policy_id || data.claim_data?.policy_id;
  setText('ins-policy-id', (resolvedInsPolId && resolvedInsPolId !== 'NOT_EXTRACTED' && resolvedInsPolId !== 'NOT_FOUND') ? resolvedInsPolId : '—');
  const covStart = pol.coverage_start || (data.claim_data?.policy_start !== 'NOT_EXTRACTED' ? data.claim_data?.policy_start : null);
  const covEnd = pol.coverage_end || (data.claim_data?.policy_end !== 'NOT_EXTRACTED' ? data.claim_data?.policy_end : null);
  setText('ins-coverage', (covStart && covEnd) ? `${covStart} — ${covEnd}` : '—');
  setText('ins-service-date', pol.service_date || data.claim_data?.service_date || '—');
  setText('ins-auth-status', auth.status === 'OBTAINED' ? '✓ OBTAINED' : auth.status || '—');
  setText('ins-auth-reference', auth.authorization_reference || data.claim_data?.authorization_reference || '—');
  
  // Header
  setText('rpt-case-id', data.case_id || '—');
  setText('rpt-filename-line', `${data.input?.filename || '—'} · ${data.input?.format?.toUpperCase() || '—'} · ${data.input?.service_date || '—'}`);

  // Summary Cards
  const ocrConfVal = data.ocr?.confidence ?? (data.documentation_quality?.score ? data.documentation_quality.score / 100 : 0.95);
  setText('res-sc-doc-val', `${(ocrConfVal * 100).toFixed(0)}%`);

  const hasCodes = (data.coding?.icd10_recommendations?.length || data.coding?.cpt_codes?.length);
  setText('res-sc-coding-val', hasCodes ? 'VALIDATED' : 'NEEDS_REVIEW');

  const isPolPass = (pol.active && pol.coverage_valid) || (data.insurance?.policy?.active && data.insurance?.policy?.coverage_valid);
  if (isPolPass) {
    setText('res-sc-ins-val', 'PASS');
    setText('res-sc-ins-sub', 'ELIGIBILITY PASS');
    const insValEl = el('res-sc-ins-val');
    if (insValEl) insValEl.className = 'sc-val text-emerald';
  } else {
    setText('res-sc-ins-val', 'FAIL');
    setText('res-sc-ins-sub', 'ELIGIBILITY FAIL');
    const insValEl = el('res-sc-ins-val');
    if (insValEl) insValEl.className = 'sc-val text-rose';
  }

  // Financial summary header cards
  const finVal = data.financial_validation || data.insurance_review?.financial_validation || {};
  const finCurrency = finVal.currency || (data.claim_data?.currency) || 'USD';
  const finClaimAmt = finVal.claim_amount;
  const finStatus   = finVal.financial_coverage_status || 'UNCERTAIN';

  const claimAmtEl = el('res-sc-claim-amount');
  if (claimAmtEl) {
    if (finClaimAmt != null) {
      claimAmtEl.textContent = `${finCurrency} ${Number(finClaimAmt).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2})}`;
    } else {
      claimAmtEl.textContent = '—';
    }
  }
  setText('res-sc-claim-currency', finCurrency);

  const finStatusEl = el('res-sc-fin-status');
  if (finStatusEl) {
    finStatusEl.textContent = finStatus;
    finStatusEl.className = 'sc-val ' + (
      finStatus === 'SUPPORTED'    ? 'text-emerald' :
      finStatus === 'NOT_COVERED'  ? 'text-rose'    :
      finStatus === 'UNCERTAIN'    ? 'text-amber'   : 'text-amber'
    );
  }
  const finSubEl = el('res-sc-fin-sub');
  if (finSubEl) {
    finSubEl.textContent = finStatus === 'SUPPORTED' ? 'POLICY SUPPORTED' :
                           finStatus === 'NOT_COVERED' ? 'NOT COVERED' :
                           'COVERAGE STATUS';
  }

  // Final status pill
  const pill = el('rpt-final-status');
  if (pill) {
    pill.textContent = (data.final_status || 'PENDING').replace(/_/g, ' ');
    if (data.final_status === 'APPROVED') pill.classList.add('approved');
    else pill.classList.remove('approved');
  }

  // Processing checklist
  const pList = el('rpt-processing-list');
  if (pList && data.processing) {
    pList.innerHTML = Object.entries(data.processing).map(([k, v]) => `
      <div class="proc-check ${v ? 'ok' : 'fail'}">
        ${v ? '✓' : '✗'} ${k.replace(/_/g, ' ')}
      </div>
    `).join('');
  }

  // OCR
  const ocrConf = data.ocr?.confidence ?? 1;
  if (el('rpt-ocr-conf')) el('rpt-ocr-conf').textContent = `Confidence: ${(ocrConf * 100).toFixed(0)}%`;
  if (el('rpt-ocr-text')) el('rpt-ocr-text').textContent = data.ocr?.text || '—';

  // Clinical — evidence-grounded from DAO / backend
  const ci = data.clinical_information || data.clinical_extraction || data.document_analysis || {};
  const dao = data.document_analysis || {};

  // Confirmed diagnoses
  const confirmedDx = ci.confirmed_diagnoses || dao.diagnoses || [];
  const confirmedDxNames = (confirmedDx || []).map(d => typeof d === 'string' ? d : (d.entity || d.name || d));
  const legacyDx = ci.diagnoses || [];
  renderTagCloud('rpt-diagnoses',  confirmedDxNames.length ? confirmedDxNames : legacyDx, 'tag-red');
  renderTagCloud('rpt-symptoms',   ci.symptoms || (dao.symptoms || []).map(s => typeof s === 'string' ? s : (s.entity || s)), 'tag-amber');
  renderTagCloud('rpt-procedures', ci.procedures || (dao.procedures || []).map(p => typeof p === 'string' ? p : (p.entity || p.name || p)), 'tag-purple');
  renderTagCloud('rpt-medications',ci.medications || (dao.medications || []).map(m => typeof m === 'string' ? m : (m.name || m.entity || m)), 'tag-emerald');
  renderTagCloud('rpt-labs',       ci.lab_findings || (dao.lab_findings || []).map(l => typeof l === 'string' ? l : (l.test_name || l.entity || l)), 'tag-cyan');
  renderTagCloud('rpt-vitals',     ci.vital_signs  || dao.vital_signs || [], 'tag-blue');

  // Negated conditions — evidence-grounded
  const negated = ci.negated_conditions || dao.negated_conditions || [];
  renderAssertionList('rpt-negated-conditions', negated, 'negated');

  // Historical (PMH) conditions
  const historical = ci.historical_conditions || dao.historical_conditions || [];
  renderAssertionList('rpt-historical-conditions', historical, 'historical');

  // Confirmed diagnoses with evidence provenance
  renderConfirmedDiagnoses('rpt-confirmed-diagnoses-detail', confirmedDx.length ? confirmedDx : (ci.diagnoses || []));

  // Structured medications (with route)
  const medsStruct = ci.medications_structured || dao.medications || [];
  renderStructuredMedications('rpt-medications-structured', medsStruct);

  // ICD-10
  const icd10s = data.coding?.icd10_recommendations || data.coding?.icd10 || [];
  if (el('rpt-icd10-codes')) {
    el('rpt-icd10-codes').innerHTML = icd10s.length
      ? icd10s.map(c => codeCard(c, 'ICD-10', c.source || 'CDC FY2027')).join('')
      : '<p style="color:var(--text-muted);font-size:0.85rem;">No ICD-10 codes assigned.</p>';
  }

  // Set recommended code for HR
  if (icd10s[0] && el('rpt-hr-code')) el('rpt-hr-code').value = icd10s[0].code;

  // CPT
  const cpts = data.coding?.cpt_codes || data.coding?.cpt || [];
  if (el('rpt-cpt-codes')) {
    el('rpt-cpt-codes').innerHTML = cpts.length
      ? cpts.map(c => codeCard(c, 'CPT', c.source || 'AMA CPT')).join('')
      : '<p style="color:var(--text-muted);font-size:0.85rem;">No CPT codes assigned.</p>';
  }

  // HCPCS
  const hcpcs = data.coding?.hcpcs_codes || data.coding?.hcpcs || [];
  if (el('rpt-hcpcs-codes')) {
    el('rpt-hcpcs-codes').innerHTML = hcpcs.length
      ? hcpcs.map(c => codeCard(c, 'HCPCS', c.source || 'CMS HCPCS Level II')).join('')
      : '<p style="color:var(--text-muted);font-size:0.85rem;">No HCPCS codes found for extracted medications/services.</p>';
  }

  // Documentation Quality
  renderDocQuality(data.documentation_quality || {});

  // Billing
  renderBilling(data.billing || {}, data.claim_data || {});

  // Denial
  renderDenial(data.denial_risk || data.denial_prediction || {});

  // Insurance Review
  renderInsurance(data.insurance_review || {});
  renderBenefitValidation(
    data.insurance_review?.benefit_validation || {},
    data.insurance_review?.billing_validation || {},
    data.claim_data || {}
  );

  // Financial Coverage
  renderFinancialCoverage(
    data.financial_validation || data.insurance_review?.financial_validation || {},
    data.billing_validation || data.insurance_review?.billing_validation || {}
  );
  const hrDecision = el('rpt-final-decision');
  if (hrDecision) {
    hrDecision.textContent = (data.final_status || 'PENDING HUMAN REVIEW').replace(/_/g, ' ');
    hrDecision.className   = data.final_status === 'APPROVED' ? 'final-decision-badge approved' : 'final-decision-badge';
  }

  // Errors
  if (data.errors && data.errors.length > 0) {
    el('rpt-errors-section')?.classList.remove('hidden');
    if (el('rpt-errors-list')) {
      el('rpt-errors-list').innerHTML = data.errors.map(e => `
        <div class="error-item">
          <span class="error-item-comp">${e.component}</span>
          <span>${e.message}</span>
        </div>
      `).join('');
    }
  } else {
    el('rpt-errors-section')?.classList.add('hidden');
  }

  // Negation audit from coding section
  const negAudit = data.coding?.negation_audit || {};
  renderNegationAudit('rpt-negation-audit', negAudit);

  if (window.lucide) window.lucide.createIcons();
}

/* ── Code Card ────────────────────────────────────────────── */
function codeCard(c, prefix, source) {
  const conf     = c.confidence != null ? `${(c.confidence * 100).toFixed(0)}%` : '—';
  const evid     = Array.isArray(c.evidence) ? c.evidence.join('; ') : (c.evidence || '—');
  const title    = c.title || c.description || '—';
  const status   = c.validation_status || c.status || '';
  const section  = c.source_section || '';

  // Status badge color
  const statusColors = {
    'validated':        'var(--emerald)',
    'VALIDATED':        'var(--emerald)',
    'needs_review':     'var(--amber)',
    'NEEDS_REVIEW':     'var(--amber)',
    'rejected':         'var(--rose)',
    'REJECTED':         'var(--rose)',
    'not_enough_evidence': 'var(--text-muted)',
    'NOT_ENOUGH_EVIDENCE': 'var(--text-muted)',
    'non_codeable':     '#64748b',
    'NON_CODEABLE':     '#64748b',
  };
  const statusColor = statusColors[status] || 'var(--text-muted)';
  const statusBadge = status
    ? `<span style="font-size:0.7rem;font-weight:700;color:${statusColor};background:${statusColor}18;padding:2px 7px;border-radius:10px;border:1px solid ${statusColor}40;">${status.replace(/_/g,' ')}</span>`
    : '';

  // Validation checks (CPT/HCPCS only)
  const checks = c.validation_checks || {};
  let checksHtml = '';
  const checkKeys = Object.keys(checks);
  if (checkKeys.length > 0) {
    const uid = Math.random().toString(36).substr(2, 9);
    checksHtml = `
      <button onclick="toggleChecks('checks-${uid}')" style="font-size:0.72rem;color:var(--accent);background:none;border:none;cursor:pointer;padding:3px 0;display:flex;align-items:center;gap:4px;">
        <i data-lucide="list-checks" style="width:12px;height:12px;"></i> Validation Checks
      </button>
      <div id="checks-${uid}" style="display:none;margin-top:4px;border-top:1px solid var(--border);padding-top:6px;">
        ${checkKeys.map(k => `
          <div style="display:flex;justify-content:space-between;font-size:0.72rem;padding:1px 0;color:var(--text-muted);">
            <span>${k.replace(/_/g,' ')}</span>
            <span style="color:${checks[k] ? 'var(--emerald)' : 'var(--rose)'}">${checks[k] ? '✓' : '✗'}</span>
          </div>
        `).join('')}
      </div>
    `;
  }

  const confColor = parseFloat(conf) >= 90 ? 'var(--emerald)' : parseFloat(conf) >= 70 ? 'var(--amber)' : 'var(--rose)';

  return `
    <div class="code-entry fade-in" style="border-left:3px solid ${statusColor || 'var(--border)'}">
      <div class="code-entry-header">
        <div style="flex:1;">
          <div style="display:flex;align-items:center;gap:6px;">
            <div class="code-entry-code">${prefix}: ${c.code}</div>
            ${statusBadge}
          </div>
          <div class="code-entry-desc">${title}</div>
          ${section ? `<div style="font-size:0.7rem;color:var(--text-muted);margin-top:2px;">Section: ${section}</div>` : ''}
        </div>
        <span class="code-entry-conf" style="color:${confColor}">${conf}</span>
      </div>
      <div class="code-entry-evidence">
        <strong>Evidence:</strong> ${evid}
      </div>
      ${c.reason ? `<div class="code-entry-source" style="color:var(--text-secondary);margin-top:3px;"><strong>Reason:</strong> ${c.reason}</div>` : ''}
      ${source ? `<div class="code-entry-source">Source: ${source}</div>` : ''}
      ${checksHtml}
    </div>
  `;
}

function toggleChecks(id) {
  const el = document.getElementById(id);
  if (el) el.style.display = el.style.display === 'none' ? 'block' : 'none';
  if (window.lucide) window.lucide.createIcons();
}

/* ── Assertion Helpers (Negated / Historical / Confirmed) ─── */
function renderAssertionList(containerId, items, type) {
  const container = el(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = `<span style="color:var(--text-muted);font-size:0.8rem;">None detected</span>`;
    return;
  }
  const colorMap = { negated: 'var(--rose)', historical: 'var(--amber)', confirmed: 'var(--emerald)' };
  const labelMap = { negated: '⊘ NOT PRESENT:', historical: '📋 PMH:', confirmed: '✓' };
  const color = colorMap[type] || 'var(--text-secondary)';
  const label = labelMap[type] || '';
  container.innerHTML = items.map(item => {
    const entity   = typeof item === 'string' ? item : (item.entity || '');
    const evidence = typeof item === 'object' ? (item.evidence || '') : '';
    return `
      <div style="display:flex;flex-direction:column;gap:2px;padding:5px 0;border-bottom:1px solid var(--border);">
        <div style="font-weight:600;color:${color};font-size:0.82rem;">${label} ${entity}</div>
        ${evidence ? `<div style="font-size:0.74rem;color:var(--text-muted);font-style:italic;">&ldquo;${evidence}&rdquo;</div>` : ''}
      </div>
    `;
  }).join('');
}

function renderConfirmedDiagnoses(containerId, items) {
  const container = el(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = `<span style="color:var(--rose);font-size:0.82rem;">⚠ No confirmed diagnoses extracted from document.</span>`;
    return;
  }
  container.innerHTML = items.map(d => {
    const entity   = typeof d === 'string' ? d : (d.entity || d);
    const evidence = typeof d === 'object' ? (d.evidence || '') : '';
    const section  = typeof d === 'object' ? (d.section || '') : '';
    return `
      <div style="padding:6px 0;border-bottom:1px solid var(--border);">
        <div style="font-weight:600;color:var(--emerald);font-size:0.84rem;">✓ ${entity}</div>
        ${section ? `<div style="font-size:0.72rem;color:var(--text-muted);margin-top:1px;">Section: ${section}</div>` : ''}
        ${evidence ? `<div style="font-size:0.75rem;color:var(--text-secondary);font-style:italic;margin-top:2px;">&ldquo;${evidence}&rdquo;</div>` : ''}
      </div>
    `;
  }).join('');
}

function renderStructuredMedications(containerId, items) {
  const container = el(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = `<span style="color:var(--text-muted);font-size:0.8rem;">No structured medication details extracted.</span>`;
    return;
  }
  container.innerHTML = items.map(m => {
    const name  = m.name  || '—';
    const dose  = m.dose  || '';
    const route = m.route || '';
    const freq  = m.frequency || '';
    const status = m.status || 'DOCUMENTED';
    const ev    = m.evidence || '';
    const routeColor = route === 'IV' ? 'var(--rose)' : route === 'ORAL' ? 'var(--emerald)' : 'var(--text-secondary)';
    return `
      <div style="padding:5px 0;border-bottom:1px solid var(--border);">
        <div style="display:flex;align-items:center;gap:6px;">
          <span style="font-weight:600;font-size:0.83rem;">${name}</span>
          ${dose  ? `<span style="font-size:0.74rem;background:var(--bg-card);padding:1px 5px;border-radius:4px;">${dose}</span>` : ''}
          ${route ? `<span style="font-size:0.74rem;color:${routeColor};font-weight:600;">${route}</span>` : ''}
          ${freq  ? `<span style="font-size:0.73rem;color:var(--text-muted);">${freq}</span>` : ''}
          <span style="margin-left:auto;font-size:0.7rem;color:var(--text-muted);">${status}</span>
        </div>
        ${ev ? `<div style="font-size:0.74rem;color:var(--text-muted);font-style:italic;margin-top:2px;">&ldquo;${ev}&rdquo;</div>` : ''}
      </div>
    `;
  }).join('');
}

function renderNegationAudit(containerId, audit) {
  const container = el(containerId);
  if (!container) return;
  const negated  = audit.negated_conditions  || [];
  const historical = audit.historical_conditions || [];
  const note     = audit.note || '';
  if (negated.length === 0 && historical.length === 0) {
    container.innerHTML = `<span style="color:var(--text-muted);font-size:0.78rem;">No negated or historical conditions excluded from coding.</span>`;
    return;
  }
  container.innerHTML = `
    ${negated.length > 0 ? `
      <div style="margin-bottom:8px;">
        <div style="font-weight:600;font-size:0.8rem;color:var(--rose);margin-bottom:4px;">EXCLUDED (NEGATED) — Not coded:</div>
        ${negated.map(n => `
          <div style="font-size:0.78rem;padding:2px 0;color:var(--text-secondary);">
            ⊘ ${n.entity || n} ${n.evidence ? `— &ldquo;${n.evidence}&rdquo;` : ''}
          </div>
        `).join('')}
      </div>
    ` : ''}
    ${historical.length > 0 ? `
      <div>
        <div style="font-weight:600;font-size:0.8rem;color:var(--amber);margin-bottom:4px;">EXCLUDED (HISTORICAL / PMH) — Not coded as current diagnosis:</div>
        ${historical.map(h => `
          <div style="font-size:0.78rem;padding:2px 0;color:var(--text-secondary);">
            📋 ${h.entity || h} ${h.evidence ? `— &ldquo;${h.evidence}&rdquo;` : ''}
          </div>
        `).join('')}
      </div>
    ` : ''}
    ${note ? `<div style="font-size:0.72rem;color:var(--text-muted);margin-top:6px;font-style:italic;">${note}</div>` : ''}
  `;
}

/* ── Doc Quality ──────────────────────────────────────────── */
function renderDocQuality(q) {
  const container = el('rpt-doc-quality');
  if (!container) return;

  const score  = q.score  ?? '—';
  const status = q.status || '—';
  const missing = q.missing_information || q.missing_elements || [];
  const warnings = q.warnings || [];
  const contradictions = q.contradictions || [];
  const checks = q.checks || {};

  const scoreColor = score >= 85 ? 'var(--emerald)' : score >= 60 ? 'var(--amber)' : 'var(--rose)';

  container.innerHTML = `
    <div class="quality-score-row">
      <div class="score-circle" style="border-color:${scoreColor};">
        <span class="score-num" style="color:${scoreColor};">${score}</span>
        <span class="score-label">Score</span>
      </div>
      <div>
        <div style="font-weight:700;font-size:0.95rem;color:${scoreColor};">${status}</div>
        <div style="font-size:0.8rem;color:var(--text-muted);margin-top:2px;">
          ${score >= 85 ? 'Documentation complete — ready for coding' :
            score >= 60 ? 'Documentation incomplete — may need clarification' :
            'Documentation deficient — additional records required'}
        </div>
        ${checks.confirmed_diagnosis_count != null ? `
          <div style="font-size:0.75rem;color:var(--text-muted);margin-top:4px;">
            ✓ Confirmed: ${checks.confirmed_diagnosis_count}
            ${checks.negated_count ? ` · ⊘ Negated: ${checks.negated_count}` : ''}
            ${checks.historical_count ? ` · 📋 PMH: ${checks.historical_count}` : ''}
          </div>
        ` : ''}
      </div>
    </div>
    ${missing.length > 0 ? `
      <div style="margin-top:10px;">
        <div style="font-size:0.77rem;font-weight:600;color:var(--rose);margin-bottom:4px;">Missing Information:</div>
        ${missing.map(i => `<div style="font-size:0.78rem;color:var(--rose);padding:2px 0;">✗ ${i}</div>`).join('')}
      </div>
    ` : `<div style="color:var(--emerald);font-size:0.82rem;margin-top:8px;">✓ All required clinical information present</div>`}
    ${warnings.length > 0 ? `
      <div style="margin-top:8px;">
        ${warnings.map(w => `<div style="font-size:0.78rem;color:var(--amber);padding:2px 0;">⚠ ${w}</div>`).join('')}
      </div>
    ` : ''}
    ${contradictions.length > 0 ? `
      <div style="margin-top:8px;">
        <div style="font-size:0.77rem;font-weight:600;color:var(--rose);margin-bottom:4px;">Contradictions:</div>
        ${contradictions.map(c => `<div style="font-size:0.78rem;color:var(--rose);padding:2px 0;">⚡ ${c}</div>`).join('')}
      </div>
    ` : ''}
  `;
}

/* ── Billing ──────────────────────────────────────────────── */
function renderBilling(billing, claim) {
  const container = el('rpt-billing');
  if (!container) return;

  const status   = billing.status || '—';
  const isValid  = status === 'VALID';
  const errors   = billing.errors   || [];
  const warnings = billing.warnings || [];
  const riskFactors = billing.risk_factors || [];

  // Source-document extracted values vs synthetic/unknown
  const policyId  = claim.policy_id || 'NOT_EXTRACTED';
  const policyUnknown = policyId === 'NOT_EXTRACTED' || policyId === 'NOT_FOUND';
  const billedAmt  = claim.total_billed_amount;
  const amtUnknown = billedAmt == null;
  const currency   = claim.currency || 'USD';

  container.innerHTML = `
    <div class="status-banner" style="${isValid ? '' : 'background:var(--rose-dim);border-color:rgba(239,68,68,0.2);'}">
      <h4 style="color:${isValid ? 'var(--emerald)' : 'var(--rose)'}">
        ${isValid ? '✓' : '✗'} ${status.replace(/_/g, ' ')}
      </h4>
      <p>Claim: ${claim.claim_id || '—'}</p>
    </div>
    <div class="review-checklist mt-2">
      <div class="check-row">
        <span>Policy ID</span>
        <strong class="${policyUnknown ? 'text-amber' : 'text-emerald'}">
          ${policyUnknown ? '⚠ ' : '✓ '}${policyId}
          ${policyUnknown ? '<small style="color:var(--text-muted)"> (not found in document)</small>' : ''}
        </strong>
      </div>
      <div class="check-row">
        <span>Policy Active</span>
        <strong class="${claim.policy_active ? 'text-emerald' : (policyUnknown ? 'text-amber' : 'text-rose')}">
          ${claim.policy_active ? '✓ Yes' : (policyUnknown ? '⚠ Unknown' : '✗ No')}
        </strong>
      </div>
      <div class="check-row">
        <span>Coverage Valid</span>
        <strong class="${claim.coverage_valid ? 'text-emerald' : (policyUnknown ? 'text-amber' : 'text-rose')}">
          ${claim.coverage_valid ? '✓ Yes' : (policyUnknown ? '⚠ Unknown' : '✗ No')}
        </strong>
      </div>
      <div class="check-row">
        <span>Billed Amount</span>
        <strong class="${amtUnknown ? 'text-amber' : 'text-emerald'}">
          ${amtUnknown ? '⚠ Not extracted from document' : `${currency} ${Number(billedAmt).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})}`}
        </strong>
      </div>
    </div>
    ${errors.length > 0 ? `
      <div style="margin-top:8px;">
        <div style="font-size:0.77rem;font-weight:600;color:var(--rose);margin-bottom:3px;">Billing Errors:</div>
        ${errors.map(e => `<div style="font-size:0.78rem;color:var(--rose);padding:2px 0;">✗ ${e}</div>`).join('')}
      </div>
    ` : ''}
    ${warnings.length > 0 ? `
      <div style="margin-top:6px;">
        ${warnings.map(w => `<div style="font-size:0.78rem;color:var(--amber);padding:2px 0;">⚠ ${w}</div>`).join('')}
      </div>
    ` : ''}
    ${riskFactors.length > 0 ? `
      <div style="margin-top:6px;">
        <div style="font-size:0.77rem;font-weight:600;color:var(--amber);margin-bottom:3px;">Risk Factors:</div>
        ${riskFactors.map(r => `<div style="font-size:0.78rem;color:var(--amber);padding:2px 0;">• ${r}</div>`).join('')}
      </div>
    ` : ''}
  `;
}

/* ── Denial ─────────────────────────────────────────────────── */
function renderDenial(denial) {
  const container = el('rpt-denial');
  if (!container) return;

  const level          = (denial.risk_level || 'HIGH').toLowerCase();
  const rawRisk        = denial.denial_risk != null ? denial.denial_risk : (denial.denial_score != null ? denial.denial_score / 100 : 0.68);
  const scoreVal       = Math.round(rawRisk > 1 ? rawRisk : rawRisk * 100);
  const scoreText      = `${scoreVal}/100`;
  const riskLevelText  = (denial.risk_level || 'HIGH').toUpperCase();
  const factors        = denial.risk_factors || [
    'Policy eligibility/expired insurance coverage',
    'Coverage validity failure'
  ];
  const engineName     = denial.engine_name || 'ML Denial Risk Engine';
  const modelType      = denial.model_type || denial.engine_type || 'Random Forest Classifier';
  const trainingData   = denial.training_data || (denial.model_metadata?.training_data) || '600 synthetic samples';
  const disclaimer     = denial.model_disclaimer || 'AI-assisted risk indicator based on the configured model and available claim features. This score does not constitute a final claim denial probability or insurance decision.\n\nModel trained using synthetic data. Performance on real-world insurance claims has not been independently validated.';
  
  const rawDecision    = _analysisResult?.final_status || _analysisResult?.insurance_review?.recommendation || 'NEEDS_HUMAN_REVIEW';
  const finalDecision  = rawDecision.replace(/_/g, ' ');

  const levelColor     = level === 'high' ? 'var(--rose)' : level === 'medium' ? 'var(--amber)' : 'var(--emerald)';
  const badgeClass     = level === 'high' ? 'badge-amber' : level === 'medium' ? 'badge-amber' : 'badge-emerald';

  container.innerHTML = `
    <div style="background:var(--bg-card); border:1px solid var(--border); border-radius:8px; padding:16px;">
      <div style="font-size:1.05rem; font-weight:700; color:var(--text-primary); margin-bottom:12px; display:flex; justify-content:space-between; align-items:center;">
        <span>Denial Risk Assessment</span>
        <span class="badge ${badgeClass}" style="font-size:0.78rem; font-weight:700; color:${levelColor};">
          ${riskLevelText} RISK
        </span>
      </div>

      <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:14px;">
        <div style="background:var(--bg-input); padding:10px 12px; border-radius:6px; border:1px solid var(--border);">
          <div style="font-size:0.72rem; color:var(--text-muted); text-transform:uppercase; letter-spacing:0.5px;">Denial Risk Score</div>
          <div style="font-size:1.5rem; font-weight:800; color:${levelColor}; margin-top:2px;">
            ${scoreText}
          </div>
        </div>
        <div style="background:var(--bg-input); padding:10px 12px; border-radius:6px; border:1px solid var(--border);">
          <div style="font-size:0.72rem; color:var(--text-muted); text-transform:uppercase; letter-spacing:0.5px;">Risk Level</div>
          <div style="font-size:1.5rem; font-weight:800; color:${levelColor}; margin-top:2px;">
            ${riskLevelText}
          </div>
        </div>
      </div>

      <div style="font-size:0.8rem; line-height:1.6; color:var(--text-secondary); background:var(--bg-input); padding:10px 12px; border-radius:6px; margin-bottom:14px; border:1px solid var(--border);">
        <div><strong style="color:var(--accent);">Engine:</strong> ${engineName}</div>
        <div><strong style="color:var(--accent);">Model:</strong> ${modelType}</div>
        <div><strong style="color:var(--accent);">Training Data:</strong> ${trainingData}</div>
      </div>

      <div style="margin-bottom:14px;">
        <div style="font-size:0.85rem; font-weight:700; color:var(--text-primary); margin-bottom:6px;">Risk Factors:</div>
        ${factors.length > 0
          ? factors.map(f => `<div style="font-size:0.82rem; color:var(--amber); padding:3px 0; display:flex; align-items:flex-start; gap:6px;"><span>•</span><span>${f}</span></div>`).join('')
          : '<div style="font-size:0.82rem; color:var(--emerald);">✓ No high-risk denial indicators identified.</div>'
        }
      </div>

      <div style="font-size:0.75rem; color:var(--text-muted); background:var(--bg-input); padding:10px 12px; border-radius:6px; border-left:3px solid var(--amber); margin-bottom:14px; line-height:1.5;">
        <strong style="color:var(--amber);">Model Disclaimer:</strong><br>
        ${disclaimer.replace(/\n\n/g, '<br><br>')}
      </div>

      <div style="padding-top:10px; border-top:1px solid var(--border); display:flex; align-items:center; justify-content:space-between;">
        <span style="font-size:0.82rem; font-weight:700; color:var(--text-primary);">Final Decision:</span>
        <span class="badge badge-amber" style="font-size:0.82rem; font-weight:700;">${finalDecision}</span>
      </div>
    </div>
  `;
}

/* ── Insurance Review ─────────────────────────────────────── */
function renderInsurance(review) {
  const container = el('rpt-insurance');
  if (!container) return;

  const insObj = _analysisResult?.insurance || review.insurance || {};
  const polVal = insObj.policy || review.policy_validation || {};
  const authVal = insObj.authorization || review.authorization_validation || {};
  const benVal = insObj.benefits || review.benefit_validation || {};
  const billVal = insObj.billing || review.billing_validation || {};
  const finVal = insObj.financial || review.financial_validation || review.financial_coverage || {};

  const finalReviewStatus = _analysisResult?.final_status || insObj.final_status || review.final_review_status || review.decision || 'NEEDS_HUMAN_REVIEW';
  const decisionReason    = finVal.reason || review.decision_reason || review.reason || '';
  const riskFlags  = review.risk_flags || review.issues || review.flags || [];

  const statusColorMap = {
    'VALIDATION_COMPLETE':      'var(--emerald)',
    'NEEDS_HUMAN_REVIEW':       'var(--amber)',
    'PENDING_HUMAN_REVIEW':     'var(--amber)',
    'COVERED':                  'var(--emerald)',
    'NOT_COVERED':              'var(--rose)',
    'PENDING_DOCUMENTATION':    'var(--amber)',
    'PENDING_AUTHORIZATION':    'var(--amber)',
    'HUMAN_REVIEW_REQUIRED':    'var(--amber)',
    'INSUFFICIENT_INFORMATION': 'var(--text-muted)',
    'APPROVE':                  'var(--emerald)',
    'APPROVE_FOR_SUBMISSION':   'var(--emerald)',
    'FLAG_RISK':                'var(--rose)',
    'REQUEST_INFORMATION':      'var(--amber)',
  };

  const decisionColor = statusColorMap[finalReviewStatus] || 'var(--amber)';

  const authStatus = authVal.status || review.authorization_status || 'UNKNOWN';
  const authColor  = (authStatus === 'OBTAINED' || authStatus === 'APPROVED' || authStatus === 'NOT_REQUIRED') ? 'var(--emerald)' :
                     authStatus === 'REQUIRED_NOT_OBTAINED' || authStatus === 'MISSING' ? 'var(--rose)' : 'var(--amber)';
  const authIcon   = (authStatus === 'OBTAINED' || authStatus === 'APPROVED') ? '✓' :
                     authStatus === 'NOT_REQUIRED' ? '—' : '✗';

  container.innerHTML = `
    <div class="agent-rec-box" style="margin-bottom:12px;border-color:${decisionColor};">
      <span>Review Decision:</span>
      <strong style="color:${decisionColor};font-size:0.88rem;">${finalReviewStatus.replace(/_/g,' ')}</strong>
    </div>
    ${decisionReason ? `
      <div style="font-size:0.79rem;color:var(--text-secondary);background:var(--bg-input);padding:8px 10px;border-radius:8px;margin-bottom:10px;line-height:1.4;">
        ${decisionReason}
      </div>
    ` : ''}
    <div class="review-checklist">
      <div class="check-row">
        <span>Policy Status</span>
        <strong class="${(polVal.active || review.policy_status === 'ACTIVE') ? 'text-emerald' : 'text-rose'}">
          ${(polVal.active || review.policy_status === 'ACTIVE') ? '✓ ACTIVE' : '✗ INACTIVE'}
        </strong>
      </div>
      <div class="check-row">
        <span>Coverage</span>
        <strong class="${(polVal.coverage_valid || review.coverage_status === 'VALID' || review.coverage_status === 'POTENTIALLY_COVERED') ? 'text-emerald' : 'text-rose'}">
          ${(polVal.coverage_valid || review.coverage_status === 'VALID' || review.coverage_status === 'POTENTIALLY_COVERED') ? '✓ VALID' : '✗ INVALID'}
        </strong>
      </div>
      <div class="check-row">
        <span>Authorization</span>
        <strong style="color:${authColor};">${authIcon} ${authStatus.replace(/_/g,' ')}</strong>
      </div>
      <div class="check-row">
        <span>Benefits</span>
        <strong class="${benVal.status === 'SUPPORTED' ? 'text-emerald' : 'text-rose'}">
          ${benVal.status === 'SUPPORTED' ? '✓ SUPPORTED' : '✗ NOT SUPPORTED'}
        </strong>
      </div>
      <div class="check-row">
        <span>Billing</span>
        <strong class="${billVal.status === 'CONSISTENT' ? 'text-emerald' : 'text-rose'}">
          ${billVal.status === 'CONSISTENT' ? '✓ CONSISTENT' : '✗ INCONSISTENT'}
        </strong>
      </div>
      <div class="check-row">
        <span>Financial</span>
        <strong class="${finVal.status === 'SUPPORTED' ? 'text-emerald' : 'text-amber'}">
          ${finVal.status === 'SUPPORTED' ? '✓ DETERMINED' : '⚠ UNCERTAIN'}
        </strong>
      </div>
    </div>
    ${riskFlags.length > 0 ? `
      <div style="margin-top:10px;">
        <div style="font-size:0.77rem;font-weight:600;color:var(--rose);margin-bottom:4px;">Risk Flags:</div>
        ${riskFlags.map(f => `<div style="font-size:0.78rem;color:var(--rose);padding:2px 0;">• ${f}</div>`).join('')}
      </div>
    ` : `<div style="color:var(--emerald);font-size:0.8rem;margin-top:8px;">✓ No significant risk flags identified.</div>`}
    ${review.disclaimer ? `
      <div style="font-size:0.7rem;color:var(--text-muted);margin-top:10px;font-style:italic;border-top:1px solid var(--border);padding-top:8px;">${review.disclaimer}</div>
    ` : ''}
  `;

  // Populate the per-dimension checklist in the Insurance tab
  const finStatus = finVal.status || finVal.financial_coverage_status || 'UNCERTAIN';

  function setDimBadge(id, passText, passClass, failText, failClass, condition, warnText, warnClass, warnCondition) {
    const badge = el(id);
    if (!badge) return;
    if (warnCondition !== undefined && warnCondition) {
      badge.textContent = warnText;
      badge.className = `ins-dim-badge ${warnClass}`;
    } else if (condition) {
      badge.textContent = passText;
      badge.className = `ins-dim-badge ${passClass}`;
    } else {
      badge.textContent = failText;
      badge.className = `ins-dim-badge ${failClass}`;
    }
  }

  const isPolActive = polVal.active ?? (review.policy_status === 'ACTIVE' || _analysisResult?.claim_data?.policy_active);
  const isCovValid = polVal.coverage_valid ?? (review.coverage_status === 'VALID' || review.coverage_status === 'POTENTIALLY_COVERED' || _analysisResult?.claim_data?.coverage_valid);
  const isAuthPass = authStatus === 'OBTAINED' || authStatus === 'APPROVED' || authStatus === 'NOT_REQUIRED';
  const isBenPass = benVal.status === 'SUPPORTED' || (!benVal.exclusion_match && benVal.status !== 'NOT_SUPPORTED');
  const isBillPass = billVal.status === 'CONSISTENT';
  const isFinDetermined = finStatus === 'SUPPORTED' || finStatus === 'DETERMINED';

  setDimBadge('ins-dim-policy-badge',
    '✓ PASS', 'ins-dim-pass', '✗ FAIL', 'ins-dim-fail',
    isPolActive);
  setDimBadge('ins-dim-coverage-badge',
    '✓ PASS', 'ins-dim-pass', '✗ FAIL', 'ins-dim-fail',
    isCovValid);
  setDimBadge('ins-dim-auth-badge',
    '✓ PASS', 'ins-dim-pass', '✗ FAIL', 'ins-dim-fail',
    isAuthPass);
  setDimBadge('ins-dim-benefits-badge',
    '✓ SUPPORTED', 'ins-dim-pass', '✗ NOT SUPPORTED', 'ins-dim-fail',
    isBenPass);
  setDimBadge('ins-dim-billing-badge',
    '✓ CONSISTENT', 'ins-dim-pass', '✗ INCONSISTENT', 'ins-dim-fail',
    isBillPass);
  setDimBadge('ins-dim-financial-badge',
    '✓ DETERMINED', 'ins-dim-pass', '⚠ UNCERTAIN', 'ins-dim-warn',
    isFinDetermined,
    '⚠ UNCERTAIN', 'ins-dim-warn', finStatus === 'UNCERTAIN');

  // Update final recommendation reason if human review reasons exist
  const hrReasons = review.human_review_reasons || [];
  const finReason = hrReasons.find(r => r && r.toLowerCase().includes('financial')) ||
    (finStatus === 'UNCERTAIN' ? 'Financial benefit parameters are not available in the policy record, so insurer and patient financial responsibility cannot be determined.' : '');
  if (finReason) {
    setText('final-rec-reason', finReason);
  }
}

/* ── Benefit Validation ───────────────────────────────────── */
function renderBenefitValidation(benefit, billing, claim) {
  const coveredList = el('benefit-covered-list');
  const exclBox = el('exclusion-status-box');
  
  if (coveredList) {
    const isCov = benefit.covered_services_status === 'COVERED';
    coveredList.innerHTML = `
      <div style="display:flex;align-items:center;gap:6px;font-size:0.85rem;">
        <i data-lucide="${isCov ? 'check-circle' : 'help-circle'}" class="${isCov ? 'text-emerald' : 'text-amber'}" style="width:16px;height:16px;"></i>
        <strong class="${isCov ? 'text-emerald' : 'text-amber'}">${isCov ? 'SUPPORTED FOR DOCUMENTED SERVICES' : 'UNCERTAIN — POLICY UNKNOWN'}</strong>
      </div>
    `;
  }
  
  if (exclBox) {
    const exclStatus = benefit.exclusion_evaluation?.status || benefit.excluded_services_status;
    const isMatch = exclStatus === 'EXCLUSION_MATCHED';
    const isNoMatch = exclStatus === 'NO_EXCLUSION_MATCH';
    
    let boxClass = 'bg-input text-secondary';
    let icon = 'info';
    let title = 'Exclusion Check';
    let evidence = benefit.exclusion_evaluation?.evidence || 'Exclusion evaluation not performed';
    
    if (isMatch) {
      boxClass = 'bg-rose text-rose';
      icon = 'alert-triangle';
      title = 'EXCLUSION MATCHED';
    } else if (isNoMatch) {
      boxClass = 'bg-emerald text-emerald';
      icon = 'check';
      title = 'NO EXCLUSION MATCH';
    }
    
    exclBox.innerHTML = `
      <div style="padding:8px;border-radius:6px;font-size:0.8rem;background:var(--${boxClass.split(' ')[0]});border:1px solid var(--border);">
        <div style="display:flex;align-items:center;gap:6px;margin-bottom:4px;font-weight:600;color:var(--${boxClass.split(' ')[1]});">
          <i data-lucide="${icon}" style="width:14px;height:14px;"></i> ${title}
        </div>
        <div style="font-size:0.75rem;color:var(--text-muted);line-height:1.4;">
          ${evidence}
        </div>
      </div>
    `;
  }
}

/* ── Financial Coverage ───────────────────────────────────── */
function renderFinancialCoverage(fin, bill = {}) {
  const NOT_DET  = 'NOT DETERMINABLE';
  const NOT_PROV = 'NOT PROVIDED';
  const currency = fin.currency || 'USD';

  function fmtMoney(val, fallback = NOT_DET) {
    if (val === null || val === undefined) return fallback;
    return `${currency} ${Number(val).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function fmtPct(val, fallback = NOT_PROV) {
    if (val === null || val === undefined) return fallback;
    return `${Number(val).toFixed(1)}%`;
  }

  const status = fin.financial_coverage_status || 'UNCERTAIN';
  const statusColors = {
    'SUPPORTED':   { bg: 'rgba(16,185,129,0.12)', border: 'var(--emerald)', text: 'var(--emerald)', pill: 'fin-pill-supported' },
    'NOT_COVERED': { bg: 'rgba(239,68,68,0.12)',   border: 'var(--rose)',    text: 'var(--rose)',    pill: 'fin-pill-not-covered' },
    'UNCERTAIN':   { bg: 'rgba(245,158,11,0.10)',  border: 'var(--amber)',   text: 'var(--amber)',   pill: 'fin-pill-uncertain' },
  };
  const sc = statusColors[status] || statusColors['UNCERTAIN'];

  // Status banner
  const banner = el('fin-status-banner');
  if (banner) {
    banner.className = 'financial-status-banner';
    banner.style.background = sc.bg;
    banner.style.borderColor = sc.border;
  }
  const pill = el('fin-status-pill');
  if (pill) {
    pill.textContent = status.replace(/_/g, ' ');
    pill.style.color = sc.text;
    pill.style.borderColor = sc.border;
    pill.style.background = sc.bg;
  }
  const noteEl = el('fin-status-note');
  if (noteEl) {
    noteEl.textContent = status === 'SUPPORTED'
      ? 'Financial values supported by policy documentation'
      : status === 'NOT_COVERED'
      ? 'Policy was not active at time of service'
      : (fin.reason || 'Policy does not provide sufficient financial information');
  }

  // Monetary value cards
  const claimAmt = fin.claim_amount;
  const isDet    = status === 'SUPPORTED' || status === 'NOT_COVERED';

  setText('fin-claim-amount',   fmtMoney(claimAmt, NOT_DET));
  setText('fin-covered-amount', isDet ? fmtMoney(fin.covered_amount, NOT_DET) : NOT_DET);
  setText('fin-non-covered',    isDet ? fmtMoney(fin.non_covered_amount, NOT_DET) : NOT_DET);
  setText('fin-insurer-resp',   isDet ? fmtMoney(fin.estimated_insurer_responsibility, NOT_DET) : NOT_DET);
  setText('fin-patient-resp',   isDet ? fmtMoney(fin.patient_responsibility, NOT_DET) : NOT_DET);
  setText('fin-coverage-pct',   isDet ? fmtPct(fin.coverage_percentage, NOT_PROV) : NOT_PROV);

  // Colour coding for cards
  const covCard = el('finc-covered');
  if (covCard) covCard.style.setProperty('--fin-accent', isDet ? sc.border : 'var(--text-muted)');
  const pctCard = el('finc-pct');
  if (pctCard) pctCard.style.setProperty('--fin-accent', isDet ? sc.border : 'var(--text-muted)');

  // Mark undetermined values with a subtle style
  ['fin-covered-amount','fin-non-covered','fin-insurer-resp','fin-patient-resp','fin-coverage-pct'].forEach(id => {
    const e = el(id);
    if (!e) return;
    if (e.textContent === NOT_DET || e.textContent === NOT_PROV) {
      e.style.fontSize = '0.75rem';
      e.style.color = 'var(--text-muted)';
      e.style.fontWeight = '500';
      e.style.letterSpacing = '0';
    } else {
      e.style.fontSize = '';
      e.style.color = sc.text;
      e.style.fontWeight = '700';
    }
  });

  // Coverage bar — only show when determinable
  const barWrap = el('fin-bar-wrap');
  if (barWrap) {
    if (isDet && fin.coverage_percentage != null) {
      barWrap.classList.remove('hidden');
      const pct = Math.min(100, Math.max(0, Number(fin.coverage_percentage)));
      const fill = el('fin-bar-fill');
      if (fill) {
        fill.style.width = `${pct}%`;
        fill.style.background = pct >= 80 ? 'var(--emerald)' : pct >= 50 ? 'var(--amber)' : 'var(--rose)';
      }
      setText('fin-bar-label-patient', `Patient: ${fmtMoney(fin.patient_responsibility)}`);
      setText('fin-bar-label-insurer', `Insurer: ${fmtMoney(fin.estimated_insurer_responsibility)}`);
    } else {
      barWrap.classList.add('hidden');
    }
  }

  // Billing reconciliation badge
  const recBadge = el('fin-rec-val');
  const recStatus = bill.status || '—';
  if (recBadge) {
    recBadge.textContent = recStatus;
    recBadge.className = 'fin-rec-badge ' + (
      recStatus === 'CONSISTENT' ? 'fin-rec-ok' :
      recStatus === 'MISMATCH'   ? 'fin-rec-err' : ''
    );
  }

  // Populate new detailed billing reconciliation fields
  const repTotalEl = el('fin-rec-reported');
  const calcTotalEl = el('fin-rec-calculated');
  const diffEl = el('fin-rec-difference');
  
  if (repTotalEl && calcTotalEl && diffEl) {
    const bc = bill.currency || currency;
    repTotalEl.textContent = fmtMoney(bill.reported_total, '—').replace(currency, bc);
    calcTotalEl.textContent = fmtMoney(bill.calculated_total, '—').replace(currency, bc);
    diffEl.textContent = fmtMoney(bill.difference, '—').replace(currency, bc);
  }

  // Policy financial transparency row
  const policyRow = el('fin-policy-row');
  if (policyRow) {
    const params = [];
    if (fin.policy_deductible  != null) params.push({ label: 'Deductible',         val: fmtMoney(fin.policy_deductible) });
    if (fin.policy_coverage_limit != null) params.push({ label: 'Coverage Limit',   val: fmtMoney(fin.policy_coverage_limit) });
    if (fin.policy_remaining_coverage != null) params.push({ label: 'Remaining Coverage', val: fmtMoney(fin.policy_remaining_coverage) });

    if (params.length > 0) {
      policyRow.innerHTML = `
        <div class="fin-policy-params-title">Policy Financial Parameters</div>
        <div class="fin-params-grid">
          ${params.map(p => `
            <div class="fin-param-item">
              <span class="fin-param-label">${p.label}</span>
              <span class="fin-param-val">${p.val}</span>
            </div>
          `).join('')}
        </div>
      `;
      policyRow.style.display = 'block';
    } else {
      policyRow.innerHTML = `<div class="fin-no-params">⚠ No explicit financial parameters found in policy record</div>`;
      policyRow.style.display = 'block';
    }
  }

  // Reason / evidence box
  const reasonBox = el('fin-reason-box');
  const reasonEl  = el('fin-reason');
  if (reasonBox && reasonEl) {
    const reasonText = fin.reason || '';
    const evidence   = Array.isArray(fin.evidence) ? fin.evidence : [];
    const fullText   = [reasonText, ...evidence.map(e => `• ${e}`)].filter(Boolean).join(' ');
    if (fullText) {
      reasonEl.textContent = fullText;
      reasonBox.classList.remove('hidden');
    } else {
      reasonBox.classList.add('hidden');
    }
  }

  if (window.lucide) window.lucide.createIcons();
}

/* ── JSON Download ─────────────────────────────────────────── */
function downloadJson() {
  if (!_analysisResult) { showError('No analysis result to download.'); return; }
  const blob = new Blob([JSON.stringify(_analysisResult, null, 2)], { type: 'application/json' });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href     = url;
  a.download = `MediCodeAI_${_analysisResult.case_id || 'report'}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

window.openHumanReviewWorkspace = function() {
  if (_analysisResult) {
    const caseId    = _analysisResult.case_id || 'CLAIM_CURRENT';
    const patientId = _analysisResult.patient_id || _analysisResult.claim_data?.patient_id || 'Not found in document';
    const providerId = _analysisResult.provider_id || _analysisResult.claim_data?.provider_id || 'Not found in document';
    const rec       = _analysisResult.insurance_review?.recommendation || _analysisResult.final_status || 'NEEDS_REVIEW';
    const icd10s    = _analysisResult.coding?.icd10_recommendations || _analysisResult.coding?.icd10 || [];
    const cpts      = _analysisResult.coding?.cpt_codes || [];
    const hcpcs     = _analysisResult.coding?.hcpcs_codes || [];
    const denial    = _analysisResult.denial_risk || {};
    const billing   = _analysisResult.billing || {};
    const ci        = _analysisResult.clinical_information || _analysisResult.clinical_extraction || {};
    const ins       = _analysisResult.insurance_review || {};
    const ocrConf   = _analysisResult.ocr?.confidence ?? 0.95;

    // Header
    if (el('hr-rpt-case-id'))   el('hr-rpt-case-id').textContent = caseId;
    if (el('hr-rpt-patient'))   el('hr-rpt-patient').textContent = `Patient: ${patientId}`;
    if (el('hr-rpt-date'))      el('hr-rpt-date').textContent    = `Date: ${_analysisResult.input?.service_date || new Date().toLocaleDateString()}`;
    if (el('hr-rpt-provider'))  el('hr-rpt-provider').textContent= `Provider: ${providerId}`;

    const statusBadge = el('hr-rpt-status-badge');
    if (statusBadge) {
      statusBadge.textContent = rec.replace(/_/g,' ');
      statusBadge.className   = 'hr-rpt-status-badge';
      if (rec === 'APPROVE' || rec === 'APPROVED') statusBadge.classList.add('status-approved');
      else if (rec === 'REJECT' || rec === 'REJECTED') statusBadge.classList.add('status-rejected');
    }

    // AI Recommendation
    if (el('hr-ai-decision')) el('hr-ai-decision').textContent = rec.replace(/_/g,' ');
    if (el('hr-ai-reason'))   el('hr-ai-reason').textContent   = ins.decision_reason || 'Reviewer verification required.';
    if (el('hr-ai-conf'))     el('hr-ai-conf').textContent     = `${(ocrConf * 100).toFixed(0)}%`;
    if (el('hr-ai-risk'))     el('hr-ai-risk').textContent     = denial.risk_level   || 'LOW';
    if (el('hr-ai-score'))    el('hr-ai-score').textContent    = billing.claim_score ?? '—';

    // Coding
    const topIcd  = icd10s[0] || {};
    const topCpt  = cpts[0]   || {};
    const topHcpc = hcpcs[0]  || {};
    if (el('hr-icd10-code'))  el('hr-icd10-code').textContent  = topIcd.code  || '—';
    if (el('hr-icd10-desc'))  el('hr-icd10-desc').textContent  = topIcd.description || topIcd.title || '—';
    if (el('hr-icd10-conf'))  el('hr-icd10-conf').textContent  = topIcd.confidence ? `Confidence: ${(topIcd.confidence*100).toFixed(0)}%` : '—';
    if (el('hr-cpt-code'))    el('hr-cpt-code').textContent    = topCpt.code  || '—';
    if (el('hr-cpt-desc'))    el('hr-cpt-desc').textContent    = topCpt.title || topCpt.description || '—';
    if (el('hr-cpt-conf'))    el('hr-cpt-conf').textContent    = topCpt.confidence ? `Confidence: ${(topCpt.confidence*100).toFixed(0)}%` : '—';
    if (el('hr-hcpcs-code'))  el('hr-hcpcs-code').textContent  = topHcpc.code || '—';
    if (el('hr-hcpcs-desc'))  el('hr-hcpcs-desc').textContent  = topHcpc.title || topHcpc.description || '—';
    if (el('hr-hcpcs-conf'))  el('hr-hcpcs-conf').textContent  = topHcpc.confidence ? `Confidence: ${(topHcpc.confidence*100).toFixed(0)}%` : '—';

    // Pre-fill adjudication code
    if (el('rpt-hr-code')) el('rpt-hr-code').value = topIcd.code || '';

    // Clinical tags
    const tagHtml = (items, cls) =>
      (items||[]).map(i => `<span class="tag ${cls}">${typeof i==='string'?i:(i.entity||i.name||i)}</span>`).join('') || '<span class="tag tag-muted">None</span>';
    if (el('hr-cl-diagnoses'))  el('hr-cl-diagnoses').innerHTML  = tagHtml(ci.diagnoses  || ci.confirmed_diagnoses  || [], 'tag-red');
    if (el('hr-cl-symptoms'))   el('hr-cl-symptoms').innerHTML   = tagHtml(ci.symptoms   || [], 'tag-amber');
    if (el('hr-cl-procedures')) el('hr-cl-procedures').innerHTML = tagHtml(ci.procedures || [], 'tag-purple');

    // Insurance checks
    const setCheck = (id, ok, label) => {
      const item = document.getElementById(id);
      if (!item) return;
      item.textContent = label;
      const icon = item.parentElement?.querySelector('.hr-chk-icon');
      if (icon) {
        icon.className = `hr-chk-icon ${ok ? 'emerald' : 'rose'}`;
        icon.textContent = ok ? '✓' : '✗';
      }
    };
    setCheck('hr-chk-policy',  ins.policy_status === 'ACTIVE',                       `Policy: ${ins.policy_status || '—'}`);
    setCheck('hr-chk-coverage',ins.coverage_status === 'POTENTIALLY_COVERED',        `Coverage: ${ins.coverage_status?.replace(/_/g,' ') || '—'}`);
    setCheck('hr-chk-auth',    ins.authorization_status !== 'MISSING',               `Auth: ${ins.authorization_status?.replace(/_/g,' ') || '—'}`);
    setCheck('hr-chk-doc',     ins.documentation_status === 'COMPLETE',              `Docs: ${ins.documentation_status || '—'}`);
    setCheck('hr-chk-coding',  ins.coding_status === 'CONSISTENT',                   `Coding: ${ins.coding_status || '—'}`);
    setCheck('hr-chk-med-nec', ins.medical_necessity_status === 'SUPPORTED',          `Med Necessity: ${ins.medical_necessity_status || '—'}`);

    // Status counters (count from current result as single + demo)
    updateHRCounts();

    // Inject into queue list
    injectCurrentClaimToQueue(caseId, patientId, ci.diagnoses?.[0] || 'Claim', topIcd.code || '—', 'pending');
  }

  if (window.switchTab) switchTab('human-review');
  if (window.lucide) window.lucide.createIcons();
};

function updateHRCounts() {
  const cards = document.querySelectorAll('.hr-claim-card');
  let approved = 0, pending = 0, rejected = 0, edited = 0;
  cards.forEach(c => {
    const s = c.dataset.status || '';
    if (s === 'approved') approved++;
    else if (s === 'pending') pending++;
    else if (s === 'rejected') rejected++;
    else if (s === 'edited') edited++;
  });
  if (el('hr-count-approved')) el('hr-count-approved').textContent = approved;
  if (el('hr-count-pending'))  el('hr-count-pending').textContent  = pending;
  if (el('hr-count-rejected')) el('hr-count-rejected').textContent = rejected;
  if (el('hr-count-edited'))   el('hr-count-edited').textContent   = edited;
}

function injectCurrentClaimToQueue(caseId, patientId, dx, icd, status) {
  const list = document.getElementById('hr-claims-list');
  if (!list) return;
  const existingId = list.querySelector(`[data-case-id="${caseId}"]`);
  if (existingId) return; // already exists

  const card = document.createElement('div');
  card.className = 'hr-claim-card active-card';
  card.dataset.status = status;
  card.dataset.caseId = caseId;
  card.innerHTML = `
    <div class="hrc-top">
      <span class="hrc-id">${caseId.replace(/_/g,'-')}</span>
      <span class="hrc-badge badge-pending">PENDING</span>
    </div>
    <div class="hrc-patient">${patientId}</div>
    <div class="hrc-dx">${dx}</div>
    <div class="hrc-code">ICD-10: ${icd}</div>
  `;
  card.onclick = () => selectHRClaim(card, caseId, patientId, dx, icd, status);
  list.insertBefore(card, list.firstChild);

  // Remove active from all others
  list.querySelectorAll('.hr-claim-card').forEach(c => {
    if (c !== card) c.classList.remove('active-card');
  });
  updateHRCounts();
}

window.selectHRClaim = function(cardEl, caseId, patientId, dx, icdCode, status) {
  // Highlight selected card
  document.querySelectorAll('.hr-claim-card').forEach(c => c.classList.remove('active-card'));
  cardEl.classList.add('active-card');

  // Update report header
  if (el('hr-rpt-case-id'))  el('hr-rpt-case-id').textContent  = caseId.replace(/_/g,'-');
  if (el('hr-rpt-patient'))  el('hr-rpt-patient').textContent  = `Patient: ${patientId}`;

  // Update status badge
  const statusBadge = el('hr-rpt-status-badge');
  if (statusBadge) {
    const statusMap = { approved:'APPROVED', rejected:'REJECTED', edited:'EDITED APPROVED', pending:'PENDING REVIEW' };
    statusBadge.textContent = statusMap[status] || status.toUpperCase();
    statusBadge.className = 'hr-rpt-status-badge' + (status !== 'pending' ? ` status-${status}` : '');
  }

  // Pre-fill adjudication form
  if (el('rpt-hr-code')) el('rpt-hr-code').value = icdCode;
  if (el('rpt-hr-comments')) el('rpt-hr-comments').value = '';

  // Update decision badge
  const decBadge = el('rpt-final-decision');
  if (decBadge) {
    const decMap = {
      approved: ['APPROVED', 'badge-approved-dec'],
      rejected: ['REJECTED', 'badge-rejected-dec'],
      edited:   ['EDITED APPROVED', 'badge-edited-dec'],
      pending:  ['PENDING HUMAN REVIEW', 'badge-pending-review'],
    };
    const [txt, cls] = decMap[status] || ['PENDING HUMAN REVIEW', 'badge-pending-review'];
    decBadge.textContent = txt;
    decBadge.className   = `hr-final-badge ${cls}`;
  }

  // Update ICD-10 block
  if (el('hr-icd10-code')) el('hr-icd10-code').textContent = icdCode;

  if (window.lucide) window.lucide.createIcons();
};

window.filterQueue = function(btnEl, filter) {
  document.querySelectorAll('.hr-filter-btn').forEach(b => b.classList.remove('active'));
  btnEl.classList.add('active');
  document.querySelectorAll('.hr-claim-card').forEach(card => {
    const s = card.dataset.status || '';
    card.style.display = (filter === 'all' || s === filter) ? '' : 'none';
  });
};

window.loadHRQueue = async function() {
  // Refresh counts based on DOM
  updateHRCounts();
  showToast('Queue refreshed');
};

window.printHRReport = function() {
  const caseId = el('hr-rpt-case-id')?.textContent || 'CLAIM';
  const icd    = el('hr-icd10-code')?.textContent || '—';
  const cpt    = el('hr-cpt-code')?.textContent   || '—';
  const hcpcs  = el('hr-hcpcs-code')?.textContent || '—';
  const dec    = el('rpt-final-decision')?.textContent || '—';
  const code   = el('rpt-hr-code')?.value   || icd;
  const notes  = el('rpt-hr-comments')?.value || '—';
  const patient= el('hr-rpt-patient')?.textContent || '—';
  const date   = el('hr-rpt-date')?.textContent    || '—';
  const aiDec  = el('hr-ai-decision')?.textContent || '—';
  const conf   = el('hr-ai-conf')?.textContent     || '—';

  const win = window.open('', '_blank');
  win.document.write(`<!DOCTYPE html>
<html><head>
<title>MediCodeAI Human Review Report — ${caseId}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: Arial, sans-serif; font-size: 13px; color: #1a1a1a; background: #fff; padding: 40px; }
  h1 { font-size: 18px; font-weight: 800; color: #0a0a0a; margin-bottom: 4px; }
  .subtitle { font-size: 11px; color: #666; margin-bottom: 24px; }
  .section { margin-bottom: 20px; border: 1px solid #ddd; border-radius: 8px; overflow: hidden; }
  .section-title { background: #1a1a2e; color: #fff; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; padding: 8px 14px; }
  .section-body { padding: 14px; }
  .row { display: flex; justify-content: space-between; border-bottom: 1px solid #f0f0f0; padding: 6px 0; }
  .row:last-child { border-bottom: none; }
  .row label { color: #666; font-size: 11px; text-transform: uppercase; font-weight: 600; }
  .row span { font-weight: 700; font-size: 12px; color: #111; text-align: right; }
  .code-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
  .code-box { background: #f8f9fa; border: 1px solid #e0e0e0; border-top: 3px solid #0066cc; border-radius: 6px; padding: 10px; }
  .code-label { font-size: 9px; font-weight: 700; text-transform: uppercase; color: #888; margin-bottom: 4px; }
  .code-val { font-size: 16px; font-weight: 900; color: #0066cc; font-family: monospace; }
  .code-desc { font-size: 11px; color: #444; margin-top: 2px; }
  .decision-box { display: flex; justify-content: space-between; align-items: center; background: #f0fdf4; border: 1px solid #86efac; border-radius: 8px; padding: 14px 18px; }
  .decision-box.pending { background: #fffbeb; border-color: #fcd34d; }
  .decision-box.rejected { background: #fff1f2; border-color: #fda4af; }
  .decision-label { font-size: 11px; font-weight: 700; text-transform: uppercase; color: #888; }
  .decision-val { font-size: 20px; font-weight: 900; color: #059669; }
  .decision-val.pending { color: #d97706; }
  .decision-val.rejected { color: #dc2626; }
  .notes-box { background: #f9f9f9; border: 1px solid #ddd; border-radius: 6px; padding: 12px; font-size: 12px; color: #333; line-height: 1.5; min-height: 50px; }
  .footer { margin-top: 30px; padding-top: 12px; border-top: 1px solid #ddd; display: flex; justify-content: space-between; font-size: 10px; color: #999; }
  .badge { display: inline-block; padding: 3px 10px; border-radius: 20px; font-size: 10px; font-weight: 700; text-transform: uppercase; background: #e0f2fe; color: #0369a1; }
  @media print { body { padding: 20px; } }
</style>
</head><body>
<h1>&#x1F4CB; MediCodeAI — Human Review Report</h1>
<div class="subtitle">Certified Physician / Payer Reviewer Adjudication Record &nbsp;&bull;&nbsp; Generated: ${new Date().toLocaleString()}</div>

<div class="section">
  <div class="section-title">&#x1F5C2; Claim Details</div>
  <div class="section-body">
    <div class="row"><label>Case ID</label><span>${caseId}</span></div>
    <div class="row"><label>${patient.split(':')[0] || 'Patient'}</label><span>${patient.split(':')[1]?.trim() || patient}</span></div>
    <div class="row"><label>${date.split(':')[0] || 'Service Date'}</label><span>${date.split(':')[1]?.trim() || date}</span></div>
    <div class="row"><label>Reviewer</label><span>REV_DOCTOR_01</span></div>
  </div>
</div>

<div class="section">
  <div class="section-title">&#x1F916; AI Agent Recommendation</div>
  <div class="section-body">
    <div class="row"><label>AI Decision</label><span>${aiDec}</span></div>
    <div class="row"><label>OCR Confidence</label><span>${conf}</span></div>
  </div>
</div>

<div class="section">
  <div class="section-title">&#x1F3F7;&#xFE0F; Extracted Medical Codes</div>
  <div class="section-body">
    <div class="code-grid">
      <div class="code-box">
        <div class="code-label">ICD-10</div>
        <div class="code-val">${icd}</div>
        <div class="code-desc">${el('hr-icd10-desc')?.textContent || '—'}</div>
      </div>
      <div class="code-box">
        <div class="code-label">CPT</div>
        <div class="code-val">${cpt}</div>
        <div class="code-desc">${el('hr-cpt-desc')?.textContent || '—'}</div>
      </div>
      <div class="code-box">
        <div class="code-label">HCPCS</div>
        <div class="code-val">${hcpcs}</div>
        <div class="code-desc">${el('hr-hcpcs-desc')?.textContent || '—'}</div>
      </div>
    </div>
  </div>
</div>

<div class="section">
  <div class="section-title">&#x270F;&#xFE0F; Reviewer Override</div>
  <div class="section-body">
    <div class="row"><label>Verified ICD-10 Code</label><span>${code}</span></div>
    <div class="row"><label>Adjudication Notes</label></div>
    <div class="notes-box">${notes || 'No reviewer notes provided.'}</div>
  </div>
</div>

<div class="section">
  <div class="section-title">&#x2705; Final Decision</div>
  <div class="section-body">
    <div class="decision-box ${dec.includes('APPROVE') ? '' : dec.includes('REJECT') ? 'rejected' : 'pending'}">
      <div>
        <div class="decision-label">Adjudication Decision</div>
        <div class="decision-val ${dec.includes('APPROVE') ? '' : dec.includes('REJECT') ? 'rejected' : 'pending'}">${dec}</div>
      </div>
      <div class="badge">REV_DOCTOR_01</div>
    </div>
  </div>
</div>

<div class="footer">
  <span>MediCodeAI v1.0 — AI-Assisted Medical Billing Intelligence</span>
  <span>This report is for review purposes. Not a legal guarantee of coverage.</span>
</div>

<script>window.onload = () => { window.print(); }<\/script>
</body></html>`);
  win.document.close();
};

/* ── Human Review (from report) ────────────────────────────── */
async function submitHumanReview(action) {
  if (!_currentClaimId) {
    // If no analysisResult claim, try to use the selected HR card
    const activeCard = document.querySelector('.hr-claim-card.active-card');
    if (activeCard) {
      _currentClaimId = activeCard.dataset.caseId || null;
    }
    if (!_currentClaimId) {
      showError('No active claim to review. Please analyze a claim first or select a claim from the queue.');
      return;
    }
  }

  const code     = el('rpt-hr-code')?.value    || '';
  const comments = el('rpt-hr-comments')?.value || `${action} by certified reviewer.`;

  // Map action to status label
  const statusMap = { APPROVE:'APPROVED', EDIT:'EDITED APPROVED', REJECT:'REJECTED' };
  const statusKey = statusMap[action] || action;
  const decClsMap = { APPROVE:'badge-approved-dec', EDIT:'badge-edited-dec', REJECT:'badge-rejected-dec' };
  const decCls = decClsMap[action] || 'badge-pending-review';

  // Optimistically update UI
  const badge = el('rpt-final-decision');
  if (badge) {
    badge.textContent = statusKey.replace(/_/g,' ');
    badge.className   = `hr-final-badge ${decCls}`;
  }
  const rpBadge = el('hr-rpt-status-badge');
  if (rpBadge) {
    rpBadge.textContent = statusKey.replace(/_/g,' ');
    rpBadge.className   = `hr-rpt-status-badge status-${action.toLowerCase() === 'approve' ? 'approved' : action.toLowerCase() === 'edit' ? 'edited' : 'rejected'}`;
  }

  // Update the active queue card badge
  const activeCard = document.querySelector('.hr-claim-card.active-card');
  if (activeCard) {
    const cardBadge = activeCard.querySelector('.hrc-badge');
    if (cardBadge) {
      const statusDsMap = { APPROVE:'approved', EDIT:'edited', REJECT:'rejected' };
      const ds = statusDsMap[action] || 'pending';
      activeCard.dataset.status = ds;
      cardBadge.className = `hrc-badge badge-${ds}`;
      cardBadge.textContent = statusKey;
    }
  }
  updateHRCounts();

  try {
    const res = await fetch(`/api/reviews/${_currentClaimId}`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ action, edited_code: code, comments, reviewer_id: 'REV_DOCTOR_01' }),
    });

    if (res.ok) {
      fetchAuditLogs();
      showToast(`✓ Claim ${statusKey}. Action recorded in audit log.`);
      loadDashboard(); // refresh dashboard counts

    } else {
      const e = await res.json().catch(() => ({}));
      showError(e.detail || 'Review submission failed.');
    }
  } catch(e) {
    showError('Review submission failed: ' + e.message);
  }
}

/* ════════════════════════════════════════════════════════════
   DEMO WORKFLOW SECTION (existing, preserved)
════════════════════════════════════════════════════════════ */
function initDemoWorkflow() {
  const demoCasesMap = {
    DEMO_1: { case_id: 'CASE_001', text: "Patient admitted with high fever, retro-orbital pain, severe joint body aches for 3 days. Lab report shows positive Dengue NS1 antigen test and low platelet count of 68,000/mcL. Diagnosis: Dengue fever." },
    DEMO_2: { case_id: 'CASE_002', text: "Patient presents with polyuria, polydipsia, and fatigue over past 2 months. Fasting blood sugar 195 mg/dL, HbA1c 8.8%. Diagnosis: Type 2 diabetes mellitus without complications. Prescribed Metformin 500mg PO." },
    DEMO_3: { case_id: 'CASE_023', text: "Patient evaluated for cough and suspected pneumonia. No chest X-ray attached or laboratory findings recorded in chart. Diagnosis: Pneumonia." },
    DEMO_4: { case_id: 'CASE_026', text: "Elective procedure encounter. Patient diagnosed with essential primary hypertension. Procedure note indicates laparoscopic appendectomy CPT 44950 performed." },
    DEMO_5: { case_id: 'CASE_027', text: "Patient presents with epigastric burning pain and nausea. Endoscopy shows mucosal erythema. Diagnosis: Acute gastritis. Policy ID: POL_EXPIRED_99." },
  };

  const btnRun    = document.getElementById('btn-run-workflow');
  const demoSel   = document.getElementById('demo-case-select');

  btnRun?.addEventListener('click', async () => {
    const demo = demoCasesMap[demoSel?.value || 'DEMO_1'];

    btnRun.disabled = true;
    btnRun.innerHTML = `<i data-lucide="loader-2" class="spin"></i> Processing…`;
    if (window.lucide) window.lucide.createIcons();

    try {
      const form = new FormData();
      form.append('text', demo.text);
      if (demo.patient_id) form.append('patient_id', demo.patient_id);
      if (demo.provider_id) form.append('provider_id', demo.provider_id);
      if (demoSel?.value === 'DEMO_5') form.append('policy_id', 'POL_EXPIRED_99');

      const res = await fetch('/api/workflow/process', { method: 'POST', body: form });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);

      const data = await res.json();
      renderDemoWorkflowUI(data, demo.case_id);
    } catch(e) {
      showError('Demo workflow error: ' + e.message);
    } finally {
      btnRun.disabled = false;
      btnRun.innerHTML = `<i data-lucide="play"></i> Process Case`;
      if (window.lucide) window.lucide.createIcons();
    }
  });

  /* Human review buttons — demo page */
  document.getElementById('btn-wf-approve')?.addEventListener('click',      () => sendDemoReviewAction('APPROVE'));
  document.getElementById('btn-wf-request-info')?.addEventListener('click', () => sendDemoReviewAction('REQUEST_INFO'));
  document.getElementById('btn-wf-flag-risk')?.addEventListener('click',    () => sendDemoReviewAction('REJECT'));
}

function renderDemoWorkflowUI(data, caseId) {
  el('demo-case-id-badge').textContent = data.case_id || caseId || 'CASE_001';

  el('wf-ocr-text').innerHTML = `<p>${data.ocr?.text || '—'}</p>`;
  el('wf-ocr-conf').textContent = `${((data.ocr?.confidence || 0.9) * 100).toFixed(0)}%`;

  el('wf-doc-score').textContent = data.documentation_quality?.score ?? '—';
  el('wf-doc-status').textContent = `Status: ${data.documentation_quality?.status || '—'}`;

  const ci   = data.clinical_information || {};
  const tags = [
    ...(ci.diagnoses  || []).map(d => `<span class="tag tag-red">${d}</span>`),
    ...(ci.symptoms   || []).map(s => `<span class="tag tag-amber">${s}</span>`),
    ...(ci.lab_findings||[]).map(l => `<span class="tag tag-cyan">${l}</span>`),
  ];
  el('wf-entities-cloud').innerHTML = tags.join('') || '<span class="tag tag-muted">No entities</span>';

  // Coding
  const icd = (data.coding?.icd10_recommendations || [])[0] || {};
  el('wf-icd-title').textContent   = `ICD-10: ${icd.code || '—'} — ${icd.description || '—'}`;
  el('wf-icd-conf').textContent    = `Confidence: ${icd.confidence ? (icd.confidence*100).toFixed(0)+'%' : '—'}`;
  el('wf-icd-evidence').textContent= (icd.evidence || []).join('; ') || '—';
  el('wf-hr-code').value           = icd.code || '—';

  const cpt = (data.coding?.cpt_codes || [])[0] || {};
  el('wf-cpt-title').textContent   = `CPT: ${cpt.code || '—'} — ${cpt.title || cpt.description || '—'}`;
  el('wf-cpt-conf').textContent    = `Confidence: ${cpt.confidence ? (cpt.confidence*100).toFixed(0)+'%' : '—'}`;
  el('wf-cpt-evidence').textContent= cpt.evidence || '—';

  const hcpcs = (data.coding?.hcpcs_codes || [])[0] || {};
  el('wf-hcpcs-title').textContent   = `HCPCS: ${hcpcs.code || '—'} — ${hcpcs.title || hcpcs.description || '—'}`;
  el('wf-hcpcs-conf').textContent    = `Confidence: ${hcpcs.confidence ? (hcpcs.confidence*100).toFixed(0)+'%' : '—'}`;
  el('wf-hcpcs-evidence').textContent= hcpcs.evidence || '—';

  // Billing
  const billing = data.billing || {};
  const billingBanner = el('wf-billing-banner');
  if (billingBanner) {
    billingBanner.style.background  = billing.status === 'VALID' ? '' : 'var(--rose-dim)';
    billingBanner.style.borderColor = billing.status === 'VALID' ? '' : 'rgba(239,68,68,0.2)';
  }
  el('wf-billing-title').textContent = `Claim Status: ${billing.status} (Score: ${billing.claim_score}/100)`;
  el('wf-billing-sub').textContent   = `Claim ID: ${data.claim_id || '—'} | Total Billed: $${data.claim_data?.total_billed_amount || 0}`;

  const denial    = data.denial_risk || {};
  const dpEl      = el('wf-denial-pill');
  if (dpEl) {
    dpEl.textContent = `Denial Risk: ${((denial.denial_risk || 0)*100).toFixed(0)}% (${denial.risk_level || '—'})`;
    dpEl.className   = `risk-pill-large pill-${(denial.risk_level || 'low').toLowerCase()}`;
  }
  const factors  = denial.risk_factors || [];
  el('wf-denial-factors').innerHTML = factors.length > 0
    ? factors.map(f => `<li style="font-size:0.82rem;color:var(--amber);padding:3px 0;">• ${f}</li>`).join('')
    : '<li style="font-size:0.82rem;color:var(--emerald);">✓ No high-risk denial indicators.</li>';

  // Insurance
  const ins = data.insurance_review || {};
  el('wf-chk-cov').textContent  = ins.policy_status === 'ACTIVE' ? '✓ Active / Covered' : (ins.policy_status === 'EXPIRED' || ins.policy_status === 'EXPIRED_AT_SERVICE' || ins.policy_status === 'INACTIVE_AT_SERVICE') ? '✗ Inactive at Service Date' : '⚠ ' + (ins.policy_status || 'Unknown');
  el('wf-chk-cov').className    = (ins.policy_status === 'ACTIVE' || ins.policy_status === 'VALID') ? 'text-emerald' : 'text-rose';
  el('wf-chk-doc').textContent  = ins.documentation_status === 'COMPLETE' ? '✓ Complete' : '⚠ Incomplete';
  el('wf-chk-code').textContent = ins.coding_status === 'CONSISTENT' ? '✓ Consistent' : '⚠ Mismatch';
  el('wf-chk-med').textContent  = '✓ Supported';
  el('wf-ai-recommendation').textContent = ins.ai_recommendation || data.human_review?.ai_recommendation || ins.decision || '—';

  el('wf-final-status-badge').textContent = (data.final_status || '—').replace(/_/g, ' ');

  // Populate clinical tab
  populateClinicalTab(ci);
  fetchAuditLogs();
  if (window.lucide) window.lucide.createIcons();
}

async function sendDemoReviewAction(actionName) {
  const claimIdText = el('wf-billing-sub')?.textContent || '';
  const claimId     = claimIdText.split('|')[0].replace('Claim ID:', '').trim() || 'CLM_CASE_001';
  const editedCode  = el('wf-hr-code')?.value  || '';
  const comments    = el('wf-hr-comment')?.value || `${actionName} by certified reviewer.`;

  try {
    const res = await fetch(`/api/reviews/${claimId}`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ action: actionName, edited_code: editedCode, comments, reviewer_id: 'REV_DOCTOR_01' }),
    });

    if (res.ok) {
      const out = await res.json();
      el('wf-final-status-badge').textContent = (out.new_status || actionName).replace(/_/g, ' ');
      fetchAuditLogs();
      showToast(`Reviewer action '${actionName}' recorded.`);
    }
  } catch(e) {
    showError('Review action failed: ' + e.message);
  }
}

/* ════════════════════════════════════════════════════════════
   CLINICAL TAB POPULATION
════════════════════════════════════════════════════════════ */
function populateClinicalTab(ci) {
  const tag  = (items, cls) => items.map(i => `<span class="tag ${cls}">${i}</span>`).join('') || '<span class="tag tag-muted">None</span>';
  const safe = (id, html) => { const e = el(id); if (e) e.innerHTML = html; };

  safe('ce-diagnoses',  tag(ci.diagnoses    || [], 'tag-red'));
  safe('ce-symptoms',   tag(ci.symptoms     || [], 'tag-amber'));
  safe('ce-procedures', tag(ci.procedures   || [], 'tag-purple'));
  safe('ce-medications',tag(ci.medications  || [], 'tag-emerald'));
  safe('ce-labs',       tag(ci.lab_findings || [], 'tag-cyan'));

  const evidEl = el('ce-evidence');
  if (evidEl) evidEl.textContent = (ci.clinical_evidence || []).join('; ') || '—';

  const mcEl = el('ce-medcode-json');
  if (mcEl) mcEl.textContent = JSON.stringify(ci.medcode_records || [], null, 2);
}

/* ════════════════════════════════════════════════════════════
   AUDIT LOGS
════════════════════════════════════════════════════════════ */
async function fetchAuditLogs() {
  try {
    const res = await fetch('/api/audit/logs');
    if (!res.ok) return;
    const logs = await res.json();
    const tbody = el('audit-table-body');
    if (!tbody) return;

    if (!logs.length) {
      tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--text-muted)">No audit logs yet.</td></tr>';
      return;
    }

    tbody.innerHTML = logs.slice(0, 15).map(l => `
      <tr>
        <td>${(l.timestamp || '').replace('T', ' ').substring(0, 19)}</td>
        <td>${l.agent || '—'}</td>
        <td>${l.action || '—'}</td>
        <td>${l.input_reference || '—'}</td>
        <td>${l.reviewer_decision || l.output_summary || 'Logged'}</td>
      </tr>
    `).join('');
  } catch(e) {
    console.error('Audit log error:', e);
  }
}

/* ════════════════════════════════════════════════════════════
   UTILITIES
════════════════════════════════════════════════════════════ */
function el(id) { 
  const element = document.getElementById(id);
  if (element) return element;
  return new Proxy({}, {
    get(target, prop) {
      if (prop === 'classList') {
        return { add: () => {}, remove: () => {}, toggle: () => {}, contains: () => false };
      }
      if (prop === 'style' || prop === 'dataset') {
        return new Proxy({}, { get: () => '', set: () => true });
      }
      if (prop === 'querySelector') return () => null;
      if (prop === 'querySelectorAll') return () => [];
      if (prop === 'addEventListener' || prop === 'setAttribute' || prop === 'removeAttribute' || prop === 'appendChild') {
        return () => {};
      }
      return '';
    },
    set(target, prop, value) {
      return true;
    }
  });
}

function renderTagCloud(id, items, tagClass) {
  const container = el(id);
  if (!container) return;
  container.innerHTML = items.length
    ? items.map(i => `<span class="tag ${tagClass}">${i}</span>`).join('')
    : `<span class="tag tag-muted">None detected</span>`;
}

function formatBytes(bytes) {
  if (bytes < 1024)         return bytes + ' B';
  if (bytes < 1024 * 1024)  return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function showError(msg) {
  alert('⚠ ' + msg);
}

function showToast(msg) {
  // Simple toast implementation
  const toast = document.createElement('div');
  toast.style.cssText = `
    position:fixed; bottom:24px; right:24px; z-index:9999;
    background: var(--emerald-dim); border: 1px solid rgba(16,185,129,0.3);
    color: var(--emerald); padding: 12px 20px; border-radius: 10px;
    font-size: 0.875rem; font-weight: 600; font-family: Inter, sans-serif;
    box-shadow: 0 8px 32px rgba(0,0,0,0.4);
    animation: fade-in 0.3s ease;
  `;
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 3000);
}
