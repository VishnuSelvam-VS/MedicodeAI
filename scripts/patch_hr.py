#!/usr/bin/env python3
"""Patch the Human Review Workspace section in index.html"""

new_section = """\
      <!-- 6. HUMAN REVIEW WORKSPACE TAB -->
      <section id="view-human-review" class="tab-view">

        <!-- Status Summary Bar -->
        <div class="hr-status-bar">
          <div class="hr-status-pill pill-approved">
            <i data-lucide="check-circle-2"></i>
            <div>
              <div class="hr-stat-num" id="hr-count-approved">0</div>
              <div class="hr-stat-lbl">Approved</div>
            </div>
          </div>
          <div class="hr-status-pill pill-pending">
            <i data-lucide="clock"></i>
            <div>
              <div class="hr-stat-num" id="hr-count-pending">0</div>
              <div class="hr-stat-lbl">Pending</div>
            </div>
          </div>
          <div class="hr-status-pill pill-rejected">
            <i data-lucide="x-octagon"></i>
            <div>
              <div class="hr-stat-num" id="hr-count-rejected">0</div>
              <div class="hr-stat-lbl">Rejected</div>
            </div>
          </div>
          <div class="hr-status-pill pill-edited">
            <i data-lucide="edit-2"></i>
            <div>
              <div class="hr-stat-num" id="hr-count-edited">0</div>
              <div class="hr-stat-lbl">Edited</div>
            </div>
          </div>
          <div class="hr-reviewer-id">
            <i data-lucide="shield-check"></i>
            <span>REV_DOCTOR_01</span>
          </div>
        </div>

        <div class="hr-workspace-grid">

          <!-- LEFT: Claims Queue -->
          <div class="hr-queue-panel">
            <div class="hr-queue-header">
              <h4><i data-lucide="list-checks"></i> Claims Queue</h4>
              <button class="btn btn-outline btn-sm" onclick="loadHRQueue()"><i data-lucide="refresh-cw"></i></button>
            </div>
            <div class="hr-filter-row">
              <button class="hr-filter-btn active" onclick="filterQueue(this,'all')">All</button>
              <button class="hr-filter-btn" onclick="filterQueue(this,'pending')">Pending</button>
              <button class="hr-filter-btn" onclick="filterQueue(this,'approved')">Approved</button>
              <button class="hr-filter-btn" onclick="filterQueue(this,'rejected')">Rejected</button>
            </div>
            <div class="hr-claims-list" id="hr-claims-list">
              <div class="hr-claim-card active-card" onclick="selectHRClaim(this,'CASE_20260930_01','PAT_DEMO_001','Dengue fever with thrombocytopenia','A97.0','pending')" data-status="pending">
                <div class="hrc-top"><span class="hrc-id">CASE-20260930-01</span><span class="hrc-badge badge-pending">PENDING</span></div>
                <div class="hrc-patient">PAT_DEMO_001 &middot; $18,000</div>
                <div class="hrc-dx">Dengue fever with thrombocytopenia</div>
                <div class="hrc-code">ICD-10: A97.0</div>
              </div>
              <div class="hr-claim-card" onclick="selectHRClaim(this,'CASE_20260929_02','PAT_DEMO_002','Type 2 diabetes mellitus','E11.9','approved')" data-status="approved">
                <div class="hrc-top"><span class="hrc-id">CASE-20260929-02</span><span class="hrc-badge badge-approved">APPROVED</span></div>
                <div class="hrc-patient">PAT_DEMO_002 &middot; $4,500</div>
                <div class="hrc-dx">Type 2 diabetes mellitus</div>
                <div class="hrc-code">ICD-10: E11.9</div>
              </div>
              <div class="hr-claim-card" onclick="selectHRClaim(this,'CASE_20260928_03','PAT_DEMO_023','Pneumonia - Missing CXR','J18.9','rejected')" data-status="rejected">
                <div class="hrc-top"><span class="hrc-id">CASE-20260928-03</span><span class="hrc-badge badge-rejected">REJECTED</span></div>
                <div class="hrc-patient">PAT_DEMO_023 &middot; $12,400</div>
                <div class="hrc-dx">Pneumonia (Missing CXR)</div>
                <div class="hrc-code">ICD-10: J18.9</div>
              </div>
            </div>
          </div>

          <!-- RIGHT: Review Panel -->
          <div class="hr-review-panel">

            <!-- Report Header -->
            <div class="hr-report-header">
              <div class="hr-rh-left">
                <div class="hr-rh-case" id="hr-rpt-case-id">CASE-20260930-01</div>
                <div class="hr-rh-meta">
                  <span id="hr-rpt-patient">Patient: PAT_DEMO_001</span>
                  <span>&middot;</span>
                  <span id="hr-rpt-date">Date: 2026-09-30</span>
                  <span>&middot;</span>
                  <span id="hr-rpt-provider">Provider: PROV_METRO</span>
                </div>
              </div>
              <div class="hr-rh-right">
                <span class="hr-rpt-status-badge" id="hr-rpt-status-badge">PENDING REVIEW</span>
                <button class="btn btn-outline btn-sm" onclick="printHRReport()"><i data-lucide="printer"></i> Print</button>
              </div>
            </div>

            <!-- Report Body -->
            <div class="hr-report-body">

              <!-- AI Recommendation -->
              <div class="hr-section">
                <div class="hr-section-title"><i data-lucide="bot"></i> AI Agent Recommendation</div>
                <div class="hr-ai-rec-box">
                  <div class="hr-ai-left">
                    <div class="hr-ai-label">AI Decision</div>
                    <div class="hr-ai-decision" id="hr-ai-decision">NEEDS REVIEW</div>
                    <div class="hr-ai-reason" id="hr-ai-reason">Reviewer verification required for primary ICD-10 code.</div>
                  </div>
                  <div class="hr-ai-right">
                    <div class="hr-ai-metric"><div class="hr-aim-val" id="hr-ai-conf">95%</div><div class="hr-aim-lbl">OCR Confidence</div></div>
                    <div class="hr-ai-metric"><div class="hr-aim-val" id="hr-ai-risk">LOW</div><div class="hr-aim-lbl">Denial Risk</div></div>
                    <div class="hr-ai-metric"><div class="hr-aim-val" id="hr-ai-score">92</div><div class="hr-aim-lbl">Claim Score</div></div>
                  </div>
                </div>
              </div>

              <!-- Coding Summary -->
              <div class="hr-section">
                <div class="hr-section-title"><i data-lucide="tag"></i> Extracted Medical Codes</div>
                <div class="hr-coding-grid">
                  <div class="hr-code-block">
                    <div class="hr-cb-label">Primary ICD-10</div>
                    <div class="hr-cb-code" id="hr-icd10-code">A97.0</div>
                    <div class="hr-cb-desc" id="hr-icd10-desc">Dengue fever with haemorrhagic manifestations</div>
                    <div class="hr-cb-conf" id="hr-icd10-conf">Confidence: 94%</div>
                  </div>
                  <div class="hr-code-block">
                    <div class="hr-cb-label">Primary CPT</div>
                    <div class="hr-cb-code" id="hr-cpt-code">99233</div>
                    <div class="hr-cb-desc" id="hr-cpt-desc">Subsequent hospital care</div>
                    <div class="hr-cb-conf" id="hr-cpt-conf">Confidence: 88%</div>
                  </div>
                  <div class="hr-code-block">
                    <div class="hr-cb-label">HCPCS</div>
                    <div class="hr-cb-code" id="hr-hcpcs-code">J0696</div>
                    <div class="hr-cb-desc" id="hr-hcpcs-desc">Ceftriaxone injection</div>
                    <div class="hr-cb-conf" id="hr-hcpcs-conf">Confidence: 85%</div>
                  </div>
                </div>
              </div>

              <!-- Clinical Summary -->
              <div class="hr-section">
                <div class="hr-section-title"><i data-lucide="stethoscope"></i> Clinical Summary</div>
                <div class="hr-clinical-row">
                  <div class="hr-clinical-col">
                    <div class="hr-cl-label">Diagnoses</div>
                    <div id="hr-cl-diagnoses" class="hr-tag-cloud"><span class="tag tag-red">Dengue fever</span><span class="tag tag-red">Thrombocytopenia</span></div>
                  </div>
                  <div class="hr-clinical-col">
                    <div class="hr-cl-label">Symptoms</div>
                    <div id="hr-cl-symptoms" class="hr-tag-cloud"><span class="tag tag-amber">Fever</span><span class="tag tag-amber">Body aches</span></div>
                  </div>
                  <div class="hr-clinical-col">
                    <div class="hr-cl-label">Procedures</div>
                    <div id="hr-cl-procedures" class="hr-tag-cloud"><span class="tag tag-purple">CBC with platelet</span><span class="tag tag-purple">NS1 antigen test</span></div>
                  </div>
                </div>
              </div>

              <!-- Insurance Validation -->
              <div class="hr-section">
                <div class="hr-section-title"><i data-lucide="shield"></i> Insurance &amp; Billing Validation</div>
                <div class="hr-checks-grid">
                  <div class="hr-check-item"><span class="hr-chk-icon emerald">&#10003;</span><span id="hr-chk-policy">Policy Active</span></div>
                  <div class="hr-check-item"><span class="hr-chk-icon emerald">&#10003;</span><span id="hr-chk-coverage">Coverage Valid</span></div>
                  <div class="hr-check-item"><span class="hr-chk-icon emerald">&#10003;</span><span id="hr-chk-auth">Authorization Obtained</span></div>
                  <div class="hr-check-item"><span class="hr-chk-icon emerald">&#10003;</span><span id="hr-chk-doc">Documentation Complete</span></div>
                  <div class="hr-check-item"><span class="hr-chk-icon emerald">&#10003;</span><span id="hr-chk-coding">Coding Consistent</span></div>
                  <div class="hr-check-item"><span class="hr-chk-icon emerald">&#10003;</span><span id="hr-chk-med-nec">Medical Necessity Supported</span></div>
                </div>
              </div>

              <!-- Adjudication Form -->
              <div class="hr-section hr-adjudication">
                <div class="hr-section-title"><i data-lucide="user-check"></i> Reviewer Adjudication</div>
                <form class="hr-adj-form" onsubmit="event.preventDefault();">
                  <div class="hr-adj-row">
                    <div class="hr-adj-field">
                      <label>Override / Verified ICD-10 Code</label>
                      <input type="text" id="rpt-hr-code" class="input-field" placeholder="e.g. A97.0">
                    </div>
                    <div class="hr-adj-field">
                      <label>Reviewer ID</label>
                      <input type="text" id="hr-reviewer-id" class="input-field" value="REV_DOCTOR_01" readonly>
                    </div>
                  </div>
                  <div class="hr-adj-field">
                    <label>Review Rationale / Clinical Notes</label>
                    <textarea id="rpt-hr-comments" class="input-field" rows="3" placeholder="Enter clinical rationale, supporting evidence, or justification for decision..."></textarea>
                  </div>
                  <div class="hr-adj-actions">
                    <button type="button" id="btn-hr-approve" class="btn-adj btn-adj-approve">
                      <i data-lucide="check-circle-2"></i><span>Approve Claim</span>
                    </button>
                    <button type="button" id="btn-hr-modify" class="btn-adj btn-adj-edit">
                      <i data-lucide="edit-3"></i><span>Edit &amp; Approve</span>
                    </button>
                    <button type="button" id="btn-hr-reject" class="btn-adj btn-adj-reject">
                      <i data-lucide="x-octagon"></i><span>Reject Claim</span>
                    </button>
                  </div>
                  <div class="hr-decision-status">
                    <span class="hr-ds-label">Current Decision Status</span>
                    <span id="rpt-final-decision" class="hr-final-badge badge-pending-review">PENDING HUMAN REVIEW</span>
                  </div>
                </form>
              </div>

            </div><!-- /.hr-report-body -->
          </div><!-- /.hr-review-panel -->

        </div><!-- /.hr-workspace-grid -->
      </section>

"""

with open(r'd:\Final Year project\MedicodeAI\frontend\index.html', 'r', encoding='utf-8') as f:
    content = f.read()

start_marker = '<!-- 6. HUMAN REVIEW WORKSPACE TAB -->'
end_marker = '<!-- 7. AUDIT TRAIL TAB'

start_idx = content.find(start_marker)
end_idx = content.find(end_marker, start_idx)

if start_idx == -1 or end_idx == -1:
    print(f'ERROR: start={start_idx}, end={end_idx}')
else:
    new_content = content[:start_idx] + new_section + content[end_idx:]
    with open(r'd:\Final Year project\MedicodeAI\frontend\index.html', 'w', encoding='utf-8') as f:
        f.write(new_content)
    print(f'Done! Total lines: {new_content.count(chr(10))}')
