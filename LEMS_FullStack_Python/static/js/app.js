let currentUser = null;

const TAB_META = {
  dashboard: { title: "Role Dashboard", badge: "Overview", subtitle: "KPI telemetry, alerts & quick lab actions" },
  catalog: { title: "Equipment Catalog", badge: "SRS 3.2.4", subtitle: "Search real-time availability & reserve laboratory apparatus" },
  inventory: { title: "Inventory Management", badge: "SRS 3.2.1", subtitle: "Register new equipment records, asset codes & stock counts" },
  transactions: { title: "Issue, Return & Fines", badge: "SRS 3.2.2", subtitle: "Approve borrow requests, log returns & calculate overdue penalties" },
  maintenance: { title: "Maintenance & Calibration", badge: "SRS 3.2.3", subtitle: "Track servicing intervals, report faults & schedule calibration" },
  procurement: { title: "Procurement & Orders", badge: "DFD 5.0", subtitle: "Manage supplier purchase orders and incoming laboratory stock" },
  users: { title: "User & Role Control", badge: "RBAC", subtitle: "Manage institutional accounts and role-based permissions" },
  reports: { title: "Usage & Audit Reports", badge: "SRS 3.2.5", subtitle: "Export CSV audit logs, inventory reports & penalty summaries" },
  auth: { title: "Login & Registration", badge: "SRS 4.1", subtitle: "Secure institutional authentication and user onboarding" }
};

function showToast(msg) {
  const t = document.getElementById("toastBox");
  t.textContent = msg;
  t.style.display = "block";
  setTimeout(() => { t.style.display = "none"; }, 3200);
}

function switchTab(tabKey) {
  document.querySelectorAll(".nav-item").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.tab === tabKey);
  });
  document.querySelectorAll(".view-section").forEach(sec => {
    sec.classList.toggle("active", sec.id === `view-${tabKey}`);
  });
  const meta = TAB_META[tabKey] || TAB_META.dashboard;
  document.getElementById("topPageTitle").textContent = meta.title;
  document.getElementById("topPageBadge").textContent = meta.badge;
  document.getElementById("topPageSubtitle").textContent = meta.subtitle;

  if (tabKey === "dashboard") loadDashboard();
  if (tabKey === "catalog" || tabKey === "inventory" || tabKey === "maintenance") loadEquipment();
  if (tabKey === "transactions") loadTransactions();
  if (tabKey === "procurement") loadPurchases();
  if (tabKey === "users") loadUsers();
  if (tabKey === "reports") loadDashboard();
}

async function initSession() {
  const res = await fetch("/api/session");
  const data = await res.json();
  if (data.current_user) {
    applyUserToUI(data.current_user);
  }
  await loadDashboard();
  await loadEquipment();
}

function applyUserToUI(user) {
  currentUser = user;
  const initials = user.full_name.split(" ").map(p => p[0]).slice(0, 2).join("").toUpperCase();
  document.getElementById("sidebarAvatar").textContent = initials;
  document.getElementById("sidebarUserName").textContent = user.full_name;
  document.getElementById("sidebarUserRole").textContent = user.role;
  document.getElementById("heroUserName").textContent = user.full_name;
  document.getElementById("heroDept").textContent = (user.department || "COMPUTER SCIENCE & ENGG.").toUpperCase();
  document.getElementById("roleSelect").value = user.role;
}

async function handleRoleSwitch(role) {
  const res = await fetch("/api/switch-role", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role })
  });
  const data = await res.json();
  if (res.ok) {
    applyUserToUI(data.user);
    showToast(`Switched active session to ${data.user.full_name} (${data.user.role})`);
    loadDashboard();
    loadEquipment();
    loadTransactions();
  } else {
    showToast(data.error || "Failed to switch role");
  }
}

async function loadDashboard() {
  const res = await fetch("/api/dashboard");
  const data = await res.json();
  const k = data.kpis;

  document.getElementById("kpiTotalAssets").textContent = k.total_assets;
  document.getElementById("kpiActiveModels").textContent = k.active_models;
  document.getElementById("kpiAvailUnits").textContent = k.available_units;
  document.getElementById("kpiAvailPct").textContent = k.availability_pct;
  document.getElementById("kpiActiveLoans").textContent = k.active_loans;
  document.getElementById("kpiOverdueLoans").textContent = k.overdue_loans;
  document.getElementById("kpiPendingReqs").textContent = k.pending_requests;
  document.getElementById("kpiRepairCal").textContent = k.repair_cal_due;

  document.getElementById("heroPendingCount").textContent = k.pending_requests;
  document.getElementById("navPendingBadge").textContent = k.pending_requests;
  document.getElementById("navMaintBadge").textContent = k.repair_cal_due;

  const alertsEl = document.getElementById("dashboardAlertsList");
  let alertHtml = "";
  data.overdue_items.forEach(o => {
    alertHtml += `
      <div class="alert-item danger">
        <div>
          <strong>OVERDUE LOAN #${o.transaction_id}: ${o.equipment_name} (${o.asset_code})</strong>
          <div style="font-size:12px; color:#881337;">Borrower: ${o.borrower_name} | Due: ${o.due_date}</div>
        </div>
        <span class="status-pill st-overdue">Fine: Rs. ${o.fine_amount}</span>
      </div>`;
  });
  data.alerts.forEach(a => {
    alertHtml += `
      <div class="alert-item">
        <div>
          <strong>${a.name} (${a.asset_code})</strong>
          <div style="font-size:12px; color:#78350f;">${a.fault_notes || "Calibration due on " + a.next_service_due}</div>
        </div>
        <span class="status-pill st-${a.condition_status.toLowerCase()}">${a.condition_status}</span>
      </div>`;
  });
  alertsEl.innerHTML = alertHtml || `<p style="font-size:13px; color:var(--text-secondary);">All laboratory instruments are compliant and within calibration windows.</p>`;

  const logsHtml = data.audit_logs.map(l => `
    <div class="audit-item">
      <div style="display:flex; justify-content:space-between; font-size:11.5px; color:var(--text-secondary); margin-bottom:2px;">
        <strong>${l.actor_name} (${l.actor_role})</strong>
        <span>${l.created_at}</span>
      </div>
      <div><span style="font-weight:600; color:var(--indigo);">[${l.action}]</span> ${l.details}</div>
    </div>
  `).join("");
  document.getElementById("dashboardAuditList").innerHTML = logsHtml;
  const fullLogEl = document.getElementById("fullAuditLogList");
  if (fullLogEl) fullLogEl.innerHTML = logsHtml;
}

async function loadEquipment() {
  const q = encodeURIComponent(document.getElementById("catSearch")?.value || "");
  const cat = encodeURIComponent(document.getElementById("catCategory")?.value || "ALL");
  const st = encodeURIComponent(document.getElementById("catStatus")?.value || "ALL");
  const res = await fetch(`/api/equipment?q=${q}&category=${cat}&status=${st}`);
  const data = await res.json();
  const items = data.equipment || [];

  // Catalog table
  const catBody = document.getElementById("catalogTableBody");
  if (catBody) {
    catBody.innerHTML = items.map(e => {
      const canBook = e.condition_status === "GOOD" && e.quantity_available > 0;
      return `
        <tr>
          <td><strong>${e.asset_code}</strong></td>
          <td>${e.name}</td>
          <td>${e.category}</td>
          <td>${e.lab_name || "-"}</td>
          <td><strong>${e.quantity_available}</strong> / ${e.quantity_total} units</td>
          <td><span class="status-pill st-${e.condition_status.toLowerCase()}">${e.condition_status}</span></td>
          <td>
            ${canBook
              ? `<button class="btn-sm btn-sm-indigo" onclick="openReserveModal(${e.equipment_id}, '${e.name.replace(/'/g, "")}', ${e.quantity_available})">Reserve / Borrow</button>`
              : `<span style="font-size:12px; color:var(--text-secondary);">Unavailable</span>`}
          </td>
        </tr>`;
    }).join("") || `<tr><td colspan="7">No matching equipment found.</td></tr>`;
  }

  // Inventory table
  const invBody = document.getElementById("inventoryTableBody");
  if (invBody) {
    invBody.innerHTML = items.map(e => `
      <tr>
        <td><strong>${e.asset_code}</strong></td>
        <td>${e.name}</td>
        <td>${e.lab_name || "-"}</td>
        <td>${e.quantity_available} / ${e.quantity_total}</td>
        <td><span class="status-pill st-${e.condition_status.toLowerCase()}">${e.condition_status}</span></td>
        <td>${e.next_service_due || "-"}</td>
        <td>
          ${e.condition_status !== "RETIRED"
            ? `<button class="btn-sm btn-sm-rose" onclick="retireEquipment(${e.equipment_id})">Retire Asset</button>`
            : `<span style="font-size:12px; color:var(--text-secondary);">Archived</span>`}
        </td>
      </tr>`).join("");
  }

  // Maintenance table
  const maintBody = document.getElementById("maintenanceTableBody");
  if (maintBody) {
    maintBody.innerHTML = items.map(e => `
      <tr>
        <td><strong>${e.asset_code}</strong></td>
        <td>${e.name}</td>
        <td><span class="status-pill st-${e.condition_status.toLowerCase()}">${e.condition_status}</span></td>
        <td>${e.fault_notes || "Nominal operating condition"}</td>
        <td>${e.last_service_date || "-"}</td>
        <td>${e.next_service_due || "-"}</td>
        <td style="display:flex; gap:6px; flex-wrap:wrap;">
          <button class="btn-sm btn-sm-amber" onclick="maintAction(${e.equipment_id}, 'REPORT_FAULT')">Flag Fault</button>
          <button class="btn-sm btn-sm-teal" onclick="maintAction(${e.equipment_id}, 'COMPLETE_SERVICE')">Mark Calibrated</button>
        </td>
      </tr>`).join("");
  }

  // Populate Procurement Equipment Dropdown
  const poSelect = document.getElementById("poEquipmentId");
  if (poSelect) {
    poSelect.innerHTML = items.map(e => `<option value="${e.equipment_id}">${e.asset_code} — ${e.name}</option>`).join("");
  }
}

function openReserveModal(eqId, eqName, maxQty) {
  document.getElementById("reserveEqId").value = eqId;
  document.getElementById("reserveEqLabel").textContent = `${eqName} (Max available: ${maxQty} units)`;
  document.getElementById("reserveQty").max = maxQty;
  const d = new Date();
  d.setDate(d.getDate() + 5);
  document.getElementById("reserveDueDate").value = d.toISOString().split("T")[0];
  document.getElementById("reserveModal").classList.add("open");
}

function closeModal(id) {
  document.getElementById(id).classList.remove("open");
}

async function submitReservation() {
  const equipment_id = document.getElementById("reserveEqId").value;
  const quantity = document.getElementById("reserveQty").value;
  const due_date = document.getElementById("reserveDueDate").value;

  const res = await fetch("/api/transactions/request", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ equipment_id, quantity, due_date })
  });
  const data = await res.json();
  if (res.ok) {
    closeModal("reserveModal");
    showToast(data.message);
    loadDashboard();
    loadTransactions();
  } else {
    showToast(data.error || "Reservation failed");
  }
}

async function handleAddEquipment(e) {
  e.preventDefault();
  const payload = {
    asset_code: document.getElementById("eqCode").value,
    name: document.getElementById("eqName").value,
    category: document.getElementById("eqCategory").value,
    lab_name: document.getElementById("eqLab").value,
    quantity_total: document.getElementById("eqQty").value,
    next_service_due: document.getElementById("eqCalDue").value
  };
  const res = await fetch("/api/equipment", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (res.ok) {
    e.target.reset();
    showToast(data.message);
    loadEquipment();
    loadDashboard();
  } else {
    showToast(data.error || "Failed to register equipment");
  }
}

async function retireEquipment(eqId) {
  const res = await fetch(`/api/equipment/${eqId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ condition_status: "RETIRED" })
  });
  const data = await res.json();
  if (res.ok) {
    showToast("Equipment retired and archived");
    loadEquipment();
    loadDashboard();
  } else {
    showToast(data.error || "Cannot retire equipment");
  }
}

async function loadTransactions() {
  const res = await fetch("/api/transactions");
  const data = await res.json();
  const rows = data.transactions || [];
  const tbody = document.getElementById("transactionsTableBody");
  if (!tbody) return;

  tbody.innerHTML = rows.map(t => {
    let actions = `<span style="font-size:12px; color:var(--text-secondary);">${t.return_condition || "Completed"}</span>`;
    if (t.status === "PENDING") {
      actions = `
        <button class="btn-sm btn-sm-teal" onclick="approveTx(${t.transaction_id})">Approve &amp; Issue</button>
        <button class="btn-sm btn-sm-rose" onclick="rejectTx(${t.transaction_id})">Reject</button>`;
    } else if (t.status === "ISSUED" || t.status === "OVERDUE") {
      actions = `<button class="btn-sm btn-sm-indigo" onclick="openReturnModal(${t.transaction_id})">Process Return</button>`;
    }
    return `
      <tr>
        <td><strong>#${t.transaction_id}</strong></td>
        <td>${t.borrower_name}<br/><span style="font-size:11px; color:var(--text-secondary);">${t.borrower_role}</span></td>
        <td><strong>${t.asset_code}</strong><br/><span style="font-size:12px;">${t.equipment_name}</span></td>
        <td>${t.quantity}</td>
        <td>Issued: ${t.issue_date || "-"}<br/>Due: <strong>${t.due_date}</strong></td>
        <td><span class="status-pill st-${t.status.toLowerCase()}">${t.status}</span></td>
        <td><strong>Rs. ${t.fine_amount || 0}</strong></td>
        <td>${actions}</td>
      </tr>`;
  }).join("") || `<tr><td colspan="8">No transaction records found.</td></tr>`;
}

async function approveTx(txId) {
  const res = await fetch(`/api/transactions/${txId}/approve`, { method: "POST" });
  const data = await res.json();
  showToast(data.message || data.error);
  loadTransactions();
  loadEquipment();
  loadDashboard();
}

async function rejectTx(txId) {
  const res = await fetch(`/api/transactions/${txId}/reject`, { method: "POST" });
  const data = await res.json();
  showToast(data.message || data.error);
  loadTransactions();
  loadDashboard();
}

function openReturnModal(txId) {
  document.getElementById("returnTxId").value = txId;
  document.getElementById("returnCondNote").value = "";
  document.getElementById("returnIsDamaged").checked = false;
  document.getElementById("returnDamageFine").value = 0;
  document.getElementById("returnModal").classList.add("open");
}

async function submitReturn() {
  const txId = document.getElementById("returnTxId").value;
  const payload = {
    return_condition: document.getElementById("returnCondNote").value,
    is_damaged: document.getElementById("returnIsDamaged").checked,
    damage_fine: document.getElementById("returnDamageFine").value
  };
  const res = await fetch(`/api/transactions/${txId}/return`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (res.ok) {
    closeModal("returnModal");
    showToast(`${data.message} (Total Fine: Rs. ${data.fine_amount})`);
    loadTransactions();
    loadEquipment();
    loadDashboard();
  } else {
    showToast(data.error || "Return failed");
  }
}

async function maintAction(eqId, action) {
  let payload = { action };
  if (action === "REPORT_FAULT") {
    const note = prompt("Enter fault or repair observation:", "Calibration drift detected during lab check");
    if (note === null) return;
    payload.fault_notes = note;
  } else if (action === "COMPLETE_SERVICE") {
    const nextDate = new Date();
    nextDate.setDate(nextDate.getDate() + 180);
    payload.next_service_due = nextDate.toISOString().split("T")[0];
  }
  const res = await fetch(`/api/maintenance/${eqId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  showToast(data.message || data.error);
  loadEquipment();
  loadDashboard();
}

async function loadPurchases() {
  const res = await fetch("/api/purchases");
  const data = await res.json();
  const tbody = document.getElementById("procurementTableBody");
  if (!tbody) return;
  tbody.innerHTML = (data.purchases || []).map(p => `
    <tr>
      <td><strong>PO-${p.purchase_id}</strong></td>
      <td>${p.asset_code} — ${p.equipment_name}</td>
      <td>${p.supplier_name}</td>
      <td>${p.quantity}</td>
      <td>Rs. ${(p.quantity * p.unit_cost).toLocaleString()}</td>
      <td>${p.invoice_no || "Pending"} (${p.order_date})</td>
      <td><span class="status-pill st-${p.status.toLowerCase()}">${p.status}</span></td>
      <td>
        ${p.status !== "DELIVERED"
          ? `<button class="btn-sm btn-sm-teal" onclick="deliverPO(${p.purchase_id})">Mark Delivered (+Stock)</button>`
          : `Delivered ${p.delivery_date || ""}`}
      </td>
    </tr>`).join("");
}

async function handleCreatePO(e) {
  e.preventDefault();
  const payload = {
    equipment_id: document.getElementById("poEquipmentId").value,
    supplier_name: document.getElementById("poSupplier").value,
    quantity: document.getElementById("poQty").value,
    unit_cost: document.getElementById("poCost").value,
    invoice_no: document.getElementById("poInvoice").value
  };
  const res = await fetch("/api/purchases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  showToast(data.message || data.error);
  if (res.ok) {
    e.target.reset();
    loadPurchases();
    loadDashboard();
  }
}

async function deliverPO(poId) {
  const res = await fetch(`/api/purchases/${poId}/deliver`, { method: "POST" });
  const data = await res.json();
  showToast(data.message || data.error);
  loadPurchases();
  loadEquipment();
  loadDashboard();
}

async function loadUsers() {
  const res = await fetch("/api/users");
  const data = await res.json();
  const tbody = document.getElementById("usersTableBody");
  if (!tbody) return;
  tbody.innerHTML = (data.users || []).map(u => `
    <tr>
      <td>#${u.user_id}</td>
      <td><strong>${u.full_name}</strong></td>
      <td>${u.email}</td>
      <td>${u.department || "-"}</td>
      <td><span class="role-badge" style="background:#e0e7ff; color:#3730a3;">${u.role}</span></td>
      <td><span class="status-pill ${u.is_active ? "st-active" : "st-retired"}">${u.is_active ? "ACTIVE" : "DISABLED"}</span></td>
      <td>
        <button class="btn-sm btn-sm-amber" onclick="toggleUserStatus(${u.user_id}, ${u.is_active ? 0 : 1})">
          ${u.is_active ? "Deactivate" : "Activate"}
        </button>
      </td>
    </tr>`).join("");
}

async function toggleUserStatus(uid, newState) {
  const res = await fetch(`/api/users/${uid}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_active: newState })
  });
  const data = await res.json();
  showToast(data.message || data.error);
  loadUsers();
}

async function handleLogin(e) {
  e.preventDefault();
  const payload = {
    email: document.getElementById("loginEmail").value,
    password: document.getElementById("loginPassword").value
  };
  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (res.ok) {
    applyUserToUI(data.user);
    showToast(`Logged in as ${data.user.full_name}`);
    switchTab("dashboard");
  } else {
    showToast(data.error || "Login failed");
  }
}

async function handleRegister(e) {
  e.preventDefault();
  const payload = {
    full_name: document.getElementById("regName").value,
    email: document.getElementById("regEmail").value,
    department: document.getElementById("regDept").value,
    role: document.getElementById("regRole").value,
    password: document.getElementById("regPassword").value
  };
  const res = await fetch("/api/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (res.ok) {
    applyUserToUI(data.user);
    showToast("Account created & signed in!");
    switchTab("dashboard");
  } else {
    showToast(data.error || "Registration failed");
  }
}

function openQuickScanModal() {
  document.getElementById("quickScanInput").value = "";
  document.getElementById("quickScanResult").innerHTML = "";
  document.getElementById("quickScanModal").classList.add("open");
}

async function runQuickScan() {
  const code = document.getElementById("quickScanInput").value.trim();
  if (!code) return;
  const res = await fetch(`/api/equipment?q=${encodeURIComponent(code)}`);
  const data = await res.json();
  const item = (data.equipment || [])[0];
  const box = document.getElementById("quickScanResult");
  if (!item) {
    box.innerHTML = `<span style="color:#e11d48;">No equipment found for code "${code}".</span>`;
  } else {
    box.innerHTML = `
      <div style="padding:10px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px;">
        <strong>${item.asset_code} — ${item.name}</strong><br/>
        Location: ${item.lab_name}<br/>
        Availability: <strong>${item.quantity_available} / ${item.quantity_total}</strong> (${item.condition_status})
      </div>`;
  }
}

window.addEventListener("DOMContentLoaded", initSession);
