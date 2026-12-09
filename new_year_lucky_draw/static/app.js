/* New Year Lucky Draw System - Frontend Logic */

let appState = {
  settings: {},
  participants: [],
  prizes: [],
  winners: [],
  importPreview: null,
  currentPrize: null,
  eligiblePool: [],
  isDrawing: false,
  drawInterval: null,
  drawAutoTimer: null,
  previewIdx: 0,
  fxRunning: false,
};

const DEFAULT_AVATAR = "/static/default-avatar.svg";

/* -------------------- UTILITIES & AUTO-SAVE STATUS -------------------- */
function setSaveStatus(state, text) {
  const badge = document.getElementById("saveStatusBadge");
  if (!badge) return;
  badge.className = "save-badge";
  if (state === "saving") {
    badge.classList.add("saving");
    badge.textContent = text || "กำลังบันทึก...";
  } else if (state === "error") {
    badge.classList.add("error");
    badge.textContent = text || "บันทึกไม่สำเร็จ ✕";
  } else {
    badge.textContent = text || "บันทึกสำเร็จ ✓";
  }
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.borderColor = isError ? "#f87171" : "var(--gold)";
  el.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.add("hidden"), 3800);
}

async function apiFetch(url, options = {}) {
  const isMutation = options.method && options.method !== "GET";
  if (isMutation) setSaveStatus("saving", "กำลังบันทึก...");
  try {
    const res = await fetch(url, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (isMutation) setSaveStatus("error", "บันทึกไม่สำเร็จ ✕");
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    if (isMutation) setSaveStatus("saved", "บันทึกสำเร็จ ✓");
    return data;
  } catch (err) {
    if (isMutation) setSaveStatus("error", "บันทึกไม่สำเร็จ ✕");
    throw err;
  }
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function avatarUrl(path) {
  if (!appState.settings.show_photos && appState.settings.show_photos !== undefined) {
    return DEFAULT_AVATAR;
  }
  return path && path.trim() ? path : DEFAULT_AVATAR;
}

/* -------------------- INITIALIZATION & MODE SWITCHING -------------------- */
async function initApp() {
  try {
    await Promise.all([loadSettings(), loadParticipants(), loadPrizes(), loadWinners()]);
    setSaveStatus("saved", "บันทึกอัตโนมัติพร้อมใช้งาน ✓");
  } catch (err) {
    showToast("ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้: " + err.message, true);
  }
}

function switchMode(mode) {
  const admin = document.getElementById("adminMode");
  const pres = document.getElementById("presentationMode");
  if (mode === "presentation") {
    admin.classList.add("hidden");
    pres.classList.remove("hidden");
    renderPresentationPrizes();
    backToPrizeSelect();
  } else {
    pres.classList.add("hidden");
    admin.classList.remove("hidden");
    stopDrawTimers();
    loadPrizes();
    loadWinners();
  }
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll("main > section").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `tab-${tabName}`);
  });
}

function openModal(id) {
  document.getElementById(id).classList.remove("hidden");
}
function closeModal(id) {
  document.getElementById(id).classList.add("hidden");
}

function toggleFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().catch(() => {});
  } else {
    document.exitFullscreen?.().catch(() => {});
  }
}

/* -------------------- SETTINGS & BRANDING -------------------- */
async function loadSettings() {
  const data = await apiFetch("/api/settings");
  appState.settings = data.settings;
  applySettingsToUI();
}

function applySettingsToUI() {
  const s = appState.settings;
  document.body.className = `theme-${s.theme_color || "gold-black"}`;
  if (s.bg_image) {
    document.body.style.backgroundImage = `linear-gradient(rgba(8,8,14,0.72), rgba(8,8,14,0.84)), url('${s.bg_image}')`;
  } else {
    document.body.style.backgroundImage = "";
  }

  document.getElementById("adminEventName").textContent = s.event_name || "";
  document.getElementById("adminOrgName").textContent = s.org_name || "";
  document.getElementById("presEventName").textContent = s.event_name || "";
  document.getElementById("presOrgName").textContent = s.org_name || "";

  const adminLogo = document.getElementById("adminLogo");
  const presLogo = document.getElementById("presLogo");
  if (s.org_logo) {
    adminLogo.src = s.org_logo;
    presLogo.src = s.org_logo;
    adminLogo.classList.remove("hidden");
    presLogo.classList.remove("hidden");
  } else {
    adminLogo.classList.add("hidden");
    presLogo.classList.add("hidden");
  }

  // Settings Form
  document.getElementById("setEventName").value = s.event_name || "";
  document.getElementById("setOrgName").value = s.org_name || "";
  document.getElementById("setThemeColor").value = s.theme_color || "gold-black";
  document.getElementById("setDisplayDuration").value = String(s.display_duration || 4);
  document.getElementById("setAnimSpeed").value = s.animation_speed || "normal";
  document.getElementById("setOrgLogo").value = s.org_logo || "";
  document.getElementById("setBgImage").value = s.bg_image || "";
  document.getElementById("setSoundEnabled").checked = !!s.sound_enabled;
  document.getElementById("setFireworksEnabled").checked = !!s.fireworks_enabled;
  document.getElementById("setConfettiEnabled").checked = !!s.confetti_enabled;
  document.getElementById("setShowPhotos").checked = s.show_photos !== false;

  document.getElementById("presSoundBtn").textContent = s.sound_enabled ? "🔊 เสียง: เปิด" : "🔇 เสียง: ปิด";
}

async function saveSettings() {
  const payload = {
    event_name: document.getElementById("setEventName").value.trim(),
    org_name: document.getElementById("setOrgName").value.trim(),
    theme_color: document.getElementById("setThemeColor").value,
    display_duration: Number(document.getElementById("setDisplayDuration").value) || 4,
    animation_speed: document.getElementById("setAnimSpeed").value,
    org_logo: document.getElementById("setOrgLogo").value.trim(),
    bg_image: document.getElementById("setBgImage").value.trim(),
    sound_enabled: document.getElementById("setSoundEnabled").checked,
    fireworks_enabled: document.getElementById("setFireworksEnabled").checked,
    confetti_enabled: document.getElementById("setConfettiEnabled").checked,
    show_photos: document.getElementById("setShowPhotos").checked,
  };
  try {
    const res = await apiFetch("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    appState.settings = res.settings;
    applySettingsToUI();
    showToast("บันทึกการตั้งค่าระบบสำเร็จ");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function toggleSoundQuick() {
  appState.settings.sound_enabled = !appState.settings.sound_enabled;
  try {
    await apiFetch("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sound_enabled: appState.settings.sound_enabled }),
    });
    applySettingsToUI();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function uploadImageFile(file, category) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("category", category);
  const res = await apiFetch("/api/upload-image", { method: "POST", body: fd });
  return res.url;
}

async function uploadBrandingImage(event, targetInputId) {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    const url = await uploadImageFile(file, "branding");
    document.getElementById(targetInputId).value = url;
    showToast("อัปโหลดรูปภาพสำเร็จ กดบันทึกการตั้งค่าเพื่อใช้งาน");
  } catch (err) {
    showToast(err.message, true);
  }
}

/* -------------------- PARTICIPANTS CRUD & DYNAMIC COLUMNS -------------------- */
async function loadParticipants() {
  const q = encodeURIComponent(document.getElementById("participantSearch")?.value || "");
  const data = await apiFetch(`/api/participants?q=${q}`);
  appState.participants = data.participants;
  document.getElementById("tabParticipantCount").textContent = data.total;
  renderParticipantsTable();
}

function renderParticipantsTable() {
  const list = appState.participants;
  const thead = document.getElementById("participantsThead");
  const tbody = document.getElementById("participantsTbody");

  // Collect all extra column keys across participants
  const extraKeys = [];
  const seenKeys = new Set();
  for (const p of list) {
    if (p.extra_data && typeof p.extra_data === "object") {
      for (const k of Object.keys(p.extra_data)) {
        if (!seenKeys.has(k)) {
          seenKeys.add(k);
          extraKeys.push(k);
        }
      }
    }
  }

  thead.innerHTML = `
    <tr>
      <th>#</th>
      <th>รูปภาพ</th>
      <th>รหัสพนักงาน</th>
      <th>ชื่อ-นามสกุล</th>
      <th>ตำแหน่ง</th>
      <th>แผนก</th>
      ${extraKeys.map((k) => `<th>${escapeHtml(k)}</th>`).join("")}
      <th>จัดการ</th>
    </tr>
  `;

  if (!list.length) {
    tbody.innerHTML = `<tr><td colspan="${7 + extraKeys.length}" style="text-align:center;color:var(--text-muted);padding:30px;">ยังไม่มีรายชื่อผู้เข้าร่วม</td></tr>`;
    return;
  }

  tbody.innerHTML = list
    .map(
      (p, idx) => `
      <tr>
        <td>${idx + 1}</td>
        <td><img class="avatar-sm" src="${escapeHtml(p.photo_path || DEFAULT_AVATAR)}" onerror="this.src='${DEFAULT_AVATAR}'" alt="" /></td>
        <td>${escapeHtml(p.employee_id || "-")}</td>
        <td style="font-weight:600;">${escapeHtml(p.full_name)}</td>
        <td>${escapeHtml(p.position || "-")}</td>
        <td>${escapeHtml(p.department || "-")}</td>
        ${extraKeys.map((k) => `<td>${escapeHtml((p.extra_data && p.extra_data[k]) || "")}</td>`).join("")}
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" onclick="openParticipantModal(${p.id})">แก้ไข</button>
          <button class="btn btn-red btn-sm" onclick="deleteParticipant(${p.id})">ลบ</button>
        </td>
      </tr>
    `
    )
    .join("");
}

function openParticipantModal(id = null) {
  document.getElementById("editParticipantId").value = id || "";
  if (id) {
    const p = appState.participants.find((x) => x.id === id);
    if (!p) return;
    document.getElementById("participantModalTitle").textContent = "แก้ไขข้อมูลผู้เข้าร่วม";
    document.getElementById("pFullName").value = p.full_name;
    document.getElementById("pEmpId").value = p.employee_id;
    document.getElementById("pPosition").value = p.position;
    document.getElementById("pDepartment").value = p.department;
    document.getElementById("pPhotoPath").value = p.photo_path;
  } else {
    document.getElementById("participantModalTitle").textContent = "เพิ่มผู้เข้าร่วมใหม่";
    document.getElementById("pFullName").value = "";
    document.getElementById("pEmpId").value = "";
    document.getElementById("pPosition").value = "";
    document.getElementById("pDepartment").value = "";
    document.getElementById("pPhotoPath").value = "";
  }
  openModal("participantModal");
}

async function uploadParticipantPhoto(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    const url = await uploadImageFile(file, "avatars");
    document.getElementById("pPhotoPath").value = url;
    showToast("อัปโหลดและปรับขนาดรูปภาพสำเร็จ");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function saveParticipant() {
  const id = document.getElementById("editParticipantId").value;
  const payload = {
    full_name: document.getElementById("pFullName").value.trim(),
    employee_id: document.getElementById("pEmpId").value.trim(),
    position: document.getElementById("pPosition").value.trim(),
    department: document.getElementById("pDepartment").value.trim(),
    photo_path: document.getElementById("pPhotoPath").value.trim(),
  };
  try {
    if (id) {
      await apiFetch(`/api/participants/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      await apiFetch("/api/participants", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    closeModal("participantModal");
    await loadParticipants();
    showToast("บันทึกข้อมูลผู้เข้าร่วมสำเร็จ");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function deleteParticipant(id) {
  if (!confirm("ต้องการลบรายชื่อผู้เข้าร่วมนี้หรือไม่?")) return;
  try {
    await apiFetch(`/api/participants/${id}`, { method: "DELETE" });
    await loadParticipants();
    showToast("ลบรายชื่อผู้เข้าร่วมแล้ว");
  } catch (err) {
    showToast(err.message, true);
  }
}

/* -------------------- IMPORT EXCEL / CSV / GOOGLE SHEETS -------------------- */
async function previewFileImport() {
  const file = document.getElementById("importFileInput").files?.[0];
  if (!file) return showToast("กรุณาเลือกไฟล์ .xlsx หรือ .csv", true);
  const fd = new FormData();
  fd.append("file", file);
  try {
    const data = await apiFetch("/api/import/preview", { method: "POST", body: fd });
    showImportPreview(data);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function previewSheetsImport() {
  const url = document.getElementById("googleSheetsUrl").value.trim();
  if (!url) return showToast("กรุณาวางลิงก์ Google Sheets", true);
  try {
    const data = await apiFetch("/api/import/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ google_sheets_url: url }),
    });
    showImportPreview(data);
  } catch (err) {
    showToast(err.message, true);
  }
}

function showImportPreview(data) {
  appState.importPreview = data;
  document.getElementById("importMappingSection").classList.remove("hidden");
  document.getElementById("importTotalCount").textContent = data.total_rows;

  const opts = [`<option value="">-- ไม่ระบุ --</option>`]
    .concat(data.headers.map((h) => `<option value="${escapeHtml(h)}">${escapeHtml(h)}</option>`))
    .join("");

  const fields = [
    ["mapFullName", "full_name"],
    ["mapEmpId", "employee_id"],
    ["mapPosition", "position"],
    ["mapDepartment", "department"],
    ["mapPhotoUrl", "photo_url"],
  ];
  for (const [elId, key] of fields) {
    const sel = document.getElementById(elId);
    sel.innerHTML = opts;
    sel.value = data.suggested_mapping?.[key] || "";
  }

  document.getElementById("importPreviewThead").innerHTML = `<tr>${data.headers
    .map((h) => `<th>${escapeHtml(h)}</th>`)
    .join("")}</tr>`;
  document.getElementById("importPreviewTbody").innerHTML = data.preview_rows
    .map((r) => `<tr>${data.headers.map((h) => `<td>${escapeHtml(r[h] || "")}</td>`).join("")}</tr>`)
    .join("");
}

async function commitImport() {
  if (!appState.importPreview) return;
  const mapping = {
    full_name: document.getElementById("mapFullName").value,
    employee_id: document.getElementById("mapEmpId").value,
    position: document.getElementById("mapPosition").value,
    department: document.getElementById("mapDepartment").value,
    photo_url: document.getElementById("mapPhotoUrl").value,
  };
  if (!mapping.full_name) {
    return showToast("กรุณาเลือกคอลัมน์สำหรับ ชื่อ-นามสกุล", true);
  }
  try {
    const res = await apiFetch("/api/import/commit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        records: appState.importPreview.records,
        mapping,
        duplicate_mode: document.getElementById("duplicateMode").value,
      }),
    });
    await loadParticipants();
    await loadPrizes();
    showToast(
      `นำเข้าสำเร็จ: เพิ่มใหม่ ${res.inserted} | อัปเดต ${res.updated} | ข้ามซ้ำ ${res.skipped_duplicates}`
    );
    switchTab("participants");
  } catch (err) {
    showToast(err.message, true);
  }
}

/* -------------------- PRIZE MANAGEMENT -------------------- */
async function loadPrizes() {
  const data = await apiFetch("/api/prizes");
  appState.prizes = data.prizes;
  document.getElementById("tabPrizeCount").textContent = data.prizes.length;
  renderAdminPrizes();
  if (!document.getElementById("presentationMode").classList.contains("hidden")) {
    renderPresentationPrizes();
  }
}

function renderAdminPrizes() {
  const grid = document.getElementById("adminPrizeGrid");
  if (!appState.prizes.length) {
    grid.innerHTML = `<p style="color:var(--text-muted);">ยังไม่มีรายการรางวัล กด "+ เพิ่มรายการรางวัล" เพื่อเริ่มต้น</p>`;
    return;
  }
  grid.innerHTML = appState.prizes
    .map((pr) => {
      const isGrand = pr.prize_type === "grand";
      return `
      <div class="prize-card ${isGrand ? "grand" : ""}">
        ${pr.image_path ? `<img class="prize-img" src="${escapeHtml(pr.image_path)}" alt="${escapeHtml(pr.name)}" />` : ""}
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <span class="badge ${isGrand ? "badge-red" : "badge-gold"}">${isGrand ? "👑 GRAND PRIZE" : "🎁 รางวัลธรรมดา"}</span>
          <span class="badge ${pr.remaining_count > 0 ? "badge-green" : ""}">เหลือ ${pr.remaining_count} / ${pr.quantity}</span>
        </div>
        <h3 style="font-size:1.15rem;font-weight:700;">${escapeHtml(pr.name)}</h3>
        <div style="font-size:0.85rem;color:var(--text-muted);">ผู้มีสิทธิ์ลุ้นรางวัลนี้: ${pr.eligible_count} คน</div>
        <div style="display:flex;gap:8px;margin-top:auto;flex-wrap:wrap;">
          <button class="btn btn-gold btn-sm" onclick="goDrawPrize(${pr.id})" ${pr.remaining_count <= 0 ? "disabled" : ""}>🎲 สุ่มรางวัลนี้</button>
          <button class="btn btn-outline btn-sm" onclick="openPrizeModal(${pr.id})">แก้ไข</button>
          <button class="btn btn-red btn-sm" onclick="deletePrize(${pr.id})">ลบ</button>
        </div>
      </div>
    `;
    })
    .join("");
}

function onPrizeTypeChange() {
  const t = document.getElementById("prType").value;
  const qtyInput = document.getElementById("prQuantity");
  if (t === "grand") {
    qtyInput.value = "1";
    qtyInput.disabled = true;
  } else {
    qtyInput.disabled = false;
  }
}

function openPrizeModal(id = null) {
  document.getElementById("editPrizeId").value = id || "";
  if (id) {
    const pr = appState.prizes.find((x) => x.id === id);
    if (!pr) return;
    document.getElementById("prizeModalTitle").textContent = "แก้ไขรายการรางวัล";
    document.getElementById("prName").value = pr.name;
    document.getElementById("prType").value = pr.prize_type;
    document.getElementById("prQuantity").value = pr.quantity;
    document.getElementById("prImagePath").value = pr.image_path;
  } else {
    document.getElementById("prizeModalTitle").textContent = "เพิ่มรายการรางวัลใหม่";
    document.getElementById("prName").value = "";
    document.getElementById("prType").value = "normal";
    document.getElementById("prQuantity").value = "1";
    document.getElementById("prImagePath").value = "";
  }
  onPrizeTypeChange();
  openModal("prizeModal");
}

async function uploadPrizePhoto(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    const url = await uploadImageFile(file, "prizes");
    document.getElementById("prImagePath").value = url;
    showToast("อัปโหลดรูปภาพรางวัลสำเร็จ");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function savePrize() {
  const id = document.getElementById("editPrizeId").value;
  const payload = {
    name: document.getElementById("prName").value.trim(),
    prize_type: document.getElementById("prType").value,
    quantity: Number(document.getElementById("prQuantity").value) || 1,
    image_path: document.getElementById("prImagePath").value.trim(),
  };
  try {
    if (id) {
      await apiFetch(`/api/prizes/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      await apiFetch("/api/prizes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    closeModal("prizeModal");
    await loadPrizes();
    showToast("บันทึกรายการรางวัลสำเร็จ");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function deletePrize(id) {
  if (!confirm("ต้องการลบรายการรางวัลนี้หรือไม่?")) return;
  try {
    await apiFetch(`/api/prizes/${id}`, { method: "DELETE" });
    await loadPrizes();
    showToast("ลบรายการรางวัลแล้ว");
  } catch (err) {
    showToast(err.message, true);
  }
}

/* -------------------- PRESENTATION & DYNAMIC LUCKY DRAW -------------------- */
function renderPresentationPrizes() {
  const grid = document.getElementById("presPrizeGrid");
  if (!appState.prizes.length) {
    grid.innerHTML = `<p style="text-align:center;color:var(--text-muted);grid-column:1/-1;">ยังไม่มีรายการรางวัล กรุณาเพิ่มรางวัลในโหมดผู้ดูแล</p>`;
    return;
  }
  grid.innerHTML = appState.prizes
    .map((pr) => {
      const isGrand = pr.prize_type === "grand";
      return `
      <div class="prize-card ${isGrand ? "grand" : ""}">
        ${pr.image_path ? `<img class="prize-img" src="${escapeHtml(pr.image_path)}" alt="" />` : ""}
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span class="badge ${isGrand ? "badge-red" : "badge-gold"}">${isGrand ? "👑 GRAND PRIZE" : "🎁 รางวัลธรรมดา"}</span>
          <span class="badge badge-green">เหลือ ${pr.remaining_count} / ${pr.quantity}</span>
        </div>
        <h3 style="font-size:1.3rem;font-weight:800;">${escapeHtml(pr.name)}</h3>
        <p style="font-size:0.9rem;color:var(--text-muted);">ผู้มีสิทธิ์: ${pr.eligible_count} คน</p>
        <button class="btn ${isGrand ? "btn-red" : "btn-gold"} btn-lg" onclick="selectPrizeForDraw(${pr.id})" ${pr.remaining_count <= 0 ? "disabled" : ""}>
          ${pr.remaining_count > 0 ? "🎯 เลือกรางวัลนี้เพื่อสุ่ม" : "✓ สุ่มครบแล้ว"}
        </button>
      </div>
    `;
    })
    .join("");
}

function goDrawPrize(prizeId) {
  switchMode("presentation");
  selectPrizeForDraw(prizeId);
}

async function selectPrizeForDraw(prizeId) {
  try {
    const data = await apiFetch(`/api/draw/eligible/${prizeId}`);
    appState.currentPrize = data.prize;
    appState.eligiblePool = data.eligible;

    document.getElementById("presPrizeSelectView").classList.add("hidden");
    document.getElementById("presDrawView").classList.remove("hidden");

    const isGrand = data.prize.prize_type === "grand";
    document.getElementById("drawPrizeBanner").textContent = `${isGrand ? "👑 GRAND PRIZE: " : "🎁 "}${data.prize.name} (เหลือ ${data.prize.remaining_count} รางวัล)`;
    document.getElementById("drawPhaseLabel").textContent = `ผู้มีสิทธิ์ลุ้นรางวัลนี้ทั้งหมด ${data.eligible_count} คน — กด START เพื่อเริ่มสุ่ม`;
    document.getElementById("drawAvatar").src = DEFAULT_AVATAR;
    document.getElementById("drawFullName").textContent = "พร้อมสำหรับการสุ่ม";
    document.getElementById("drawRole").textContent = `แสดงรายชื่อคนละ ${appState.settings.display_duration || 4} วินาที`;
    document.getElementById("drawMetaChips").innerHTML = "";

    document.getElementById("btnStartDraw").classList.remove("hidden");
    document.getElementById("btnStartDraw").disabled = data.prize.remaining_count <= 0 || data.eligible_count <= 0;
    document.getElementById("btnStopAndPick").classList.add("hidden");
    document.getElementById("btnBackToPrizes").disabled = false;
  } catch (err) {
    showToast(err.message, true);
  }
}

function backToPrizeSelect() {
  stopDrawTimers();
  document.getElementById("presDrawView").classList.add("hidden");
  document.getElementById("presPrizeSelectView").classList.remove("hidden");
  loadPrizes();
}

function stopDrawTimers() {
  clearInterval(appState.drawInterval);
  clearTimeout(appState.drawAutoTimer);
  appState.drawInterval = null;
  appState.drawAutoTimer = null;
  appState.isDrawing = false;
}

function renderPreviewPerson(person) {
  const wrap = document.getElementById("drawPersonWrap");
  wrap.classList.add("fade-swap");
  setTimeout(() => {
    document.getElementById("drawAvatar").src = avatarUrl(person.photo_path);
    document.getElementById("drawFullName").textContent = person.full_name;
    const roleParts = [person.position, person.department].filter(Boolean);
    document.getElementById("drawRole").textContent = roleParts.join(" • ") || "-";

    const chips = [];
    if (person.employee_id) chips.push(`<span class="meta-chip">รหัส: ${escapeHtml(person.employee_id)}</span>`);
    if (person.extra_data) {
      let extraShown = 0;
      for (const [k, v] of Object.entries(person.extra_data)) {
        if (v && extraShown < 3 && ![person.full_name, person.position, person.department, person.employee_id].includes(v)) {
          chips.push(`<span class="meta-chip">${escapeHtml(k)}: ${escapeHtml(v)}</span>`);
          extraShown++;
        }
      }
    }
    document.getElementById("drawMetaChips").innerHTML = chips.join("");
    wrap.classList.remove("fade-swap");
  }, 220);
}

/*
 * PART 1: Animation Preview (does NOT determine winner, does NOT mutate DB)
 * Each eligible participant is displayed for the configured duration (2/4/6/8s, default 4s).
 */
function cancelLuckyDrawMidway() {
  if (!appState.isDrawing) return;
  appState.pendingWinner = null;
  stopDrawTimers();
  document.getElementById("btnStopAndPick").classList.add("hidden");
  document.getElementById("btnStartDraw").classList.remove("hidden");
  document.getElementById("btnBackToPrizes").disabled = false;
  document.getElementById("drawPhaseLabel").textContent = "ยกเลิกการสุ่มกลางคันแล้ว (ไม่มีการบันทึกผล)";
  document.getElementById("drawAvatar").src = DEFAULT_AVATAR;
  document.getElementById("drawFullName").textContent = "พร้อมสำหรับการสุ่ม";
  document.getElementById("drawRole").textContent = "กด START เพื่อเริ่มสุ่มใหม่อีกครั้ง";
  document.getElementById("drawMetaChips").innerHTML = "";
  showToast("ยกเลิกการสุ่มกลางคัน — ระบบไม่ได้บันทึกผลรางวัล");
}

async function startLuckyDraw() {
  if (appState.isDrawing || !appState.currentPrize) return;
  if (!appState.eligiblePool.length) {
    return showToast("ไม่มีผู้มีสิทธิ์ลุ้นรางวัลนี้", true);
  }

  appState.isDrawing = true;
  document.getElementById("btnStartDraw").classList.add("hidden");
  document.getElementById("btnStopAndPick").classList.remove("hidden");
  document.getElementById("btnBackToPrizes").disabled = true;

  const poolAll = appState.eligiblePool;
  appState.pendingWinner = poolAll[Math.floor(Math.random() * poolAll.length)];
  const others = poolAll.filter((x) => x.id !== appState.pendingWinner.id).sort(() => Math.random() - 0.5);
  const previewOrder = others.length ? others : [appState.pendingWinner];

  const durationSec = Number(appState.settings.display_duration) || 4;
  const slowTail = Math.max(900, Math.min(durationSec * 350, 1800));
  const delays = [85, 90, 95, 105, 115, 130, 150, 175, 210, 255, 310, 380, 470, 580, 720, slowTail];
  let step = 0;

  document.getElementById("drawPhaseLabel").textContent = "✨ กำลังสุ่มรายชื่อ (หมุนเร็วและค่อยๆ ช้าลงอัตโนมัติ)...";

  const runStep = () => {
    if (!appState.isDrawing) return;
    const isLast = step === delays.length - 1;
    const p = isLast ? appState.pendingWinner : previewOrder[step % previewOrder.length];
    const delay = delays[step];
    renderPreviewPerson(p);
    playTickSound();
    step++;
    if (step < delays.length) {
      appState.drawAutoTimer = setTimeout(runStep, delay);
    } else {
      document.getElementById("drawPhaseLabel").textContent = "🎯 ได้ผู้โชคดีแล้ว!";
      appState.drawAutoTimer = setTimeout(() => {
        if (appState.isDrawing) finalizeLuckyDrawNow();
      }, 700);
    }
  };

  runStep();
}

/*
 * PART 2: Final Winner Selection (Server-side SQLite Transaction + Lock)
 * Strictly independent of the last person shown in Animation!
 */
async function finalizeLuckyDrawNow() {
  if (!appState.currentPrize) return;
  clearInterval(appState.drawInterval);
  clearTimeout(appState.drawAutoTimer);
  document.getElementById("btnStopAndPick").disabled = true;
  document.getElementById("drawPhaseLabel").textContent = "⏳ กำลังตรวจสอบสิทธิ์และคัดเลือกผู้โชคดีจากฐานข้อมูล...";

  try {
    const chosenId = appState.pendingWinner ? appState.pendingWinner.id : null;
    appState.pendingWinner = null;
    const res = await apiFetch(`/api/draw/execute/${appState.currentPrize.id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ participant_id: chosenId }),
    });
    appState.isDrawing = false;
    document.getElementById("btnStopAndPick").disabled = false;
    showWinnerAnnouncement(res.winner, res.prize_status);
    await Promise.all([loadPrizes(), loadWinners()]);
  } catch (err) {
    appState.isDrawing = false;
    document.getElementById("btnStopAndPick").disabled = false;
    document.getElementById("btnStopAndPick").classList.add("hidden");
    document.getElementById("btnStartDraw").classList.remove("hidden");
    document.getElementById("btnBackToPrizes").disabled = false;
    showToast(err.message, true);
  }
}

/* -------------------- WINNER ANNOUNCEMENT & FX -------------------- */
function showWinnerAnnouncement(winner, prizeStatus) {
  const isGrand = winner.prize_type === "grand";
  document.getElementById("winPrizeName").textContent = `${isGrand ? "👑 GRAND PRIZE: " : "🎁 "}${winner.prize_name}`;
  document.getElementById("winAvatar").src = avatarUrl(winner.photo_path);
  document.getElementById("winFullName").textContent = winner.full_name;
  const roleParts = [winner.position, winner.department].filter(Boolean);
  document.getElementById("winRole").textContent = roleParts.join(" • ") || "-";
  document.getElementById("winMetaChips").innerHTML = winner.employee_id
    ? `<span class="meta-chip">รหัสพนักงาน: ${escapeHtml(winner.employee_id)}</span>`
    : "";

  const btnNext = document.getElementById("btnNextDraw");
  btnNext.disabled = prizeStatus.remaining_count <= 0;
  btnNext.textContent =
    prizeStatus.remaining_count > 0
      ? `🎲 สุ่มรางวัลถัดไป (เหลือ ${prizeStatus.remaining_count})`
      : "✓ รางวัลนี้ครบจำนวนแล้ว";

  document.getElementById("winnerOverlay").classList.remove("hidden");
  playFanfareSound();
  startCelebrationFX();
}

function stopCelebrationFX() {
  appState.fxRunning = false;
}

function nextDrawFromWinner() {
  stopCelebrationFX();
  document.getElementById("winnerOverlay").classList.add("hidden");
  if (appState.currentPrize) {
    selectPrizeForDraw(appState.currentPrize.id);
  }
}

function closeWinnerToPrizes() {
  stopCelebrationFX();
  document.getElementById("winnerOverlay").classList.add("hidden");
  backToPrizeSelect();
}

function closeWinnerToHistory() {
  stopCelebrationFX();
  document.getElementById("winnerOverlay").classList.add("hidden");
  switchMode("admin");
  switchTab("history");
}

/* -------------------- CANVAS FIREWORKS & CONFETTI -------------------- */
function startCelebrationFX() {
  const canvas = document.getElementById("fxCanvas");
  const ctx = canvas.getContext("2d");
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;
  appState.fxRunning = true;

  const useConfetti = appState.settings.confetti_enabled !== false;
  const useFireworks = appState.settings.fireworks_enabled !== false;
  if (!useConfetti && !useFireworks) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    return;
  }

  const colors = ["#FFD700", "#FF3B3B", "#FFFFFF", "#FFA500", "#FFE58F"];
  const confetti = useConfetti
    ? Array.from({ length: 110 }, () => ({
        x: Math.random() * canvas.width,
        y: Math.random() * -canvas.height,
        w: 7 + Math.random() * 6,
        h: 10 + Math.random() * 8,
        vy: 2.5 + Math.random() * 3.5,
        vx: (Math.random() - 0.5) * 2,
        rot: Math.random() * Math.PI * 2,
        color: colors[Math.floor(Math.random() * colors.length)],
      }))
    : [];

  const sparks = [];
  function spawnFirework() {
    if (!useFireworks) return;
    const cx = canvas.width * (0.15 + Math.random() * 0.7);
    const cy = canvas.height * (0.15 + Math.random() * 0.45);
    const col = colors[Math.floor(Math.random() * colors.length)];
    for (let i = 0; i < 42; i++) {
      const ang = (Math.PI * 2 * i) / 42;
      const spd = 2 + Math.random() * 5;
      sparks.push({ x: cx, y: cy, vx: Math.cos(ang) * spd, vy: Math.sin(ang) * spd, life: 1, color: col });
    }
  }

  let frame = 0;
  function loop() {
    if (!appState.fxRunning) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      return;
    }
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    if (useFireworks && frame % 38 === 0) spawnFirework();
    frame++;

    for (const c of confetti) {
      c.x += c.vx;
      c.y += c.vy;
      c.rot += 0.06;
      if (c.y > canvas.height) {
        c.y = -20;
        c.x = Math.random() * canvas.width;
      }
      ctx.save();
      ctx.translate(c.x, c.y);
      ctx.rotate(c.rot);
      ctx.fillStyle = c.color;
      ctx.fillRect(-c.w / 2, -c.h / 2, c.w, c.h);
      ctx.restore();
    }

    for (let i = sparks.length - 1; i >= 0; i--) {
      const s = sparks[i];
      s.x += s.vx;
      s.y += s.vy;
      s.vy += 0.06;
      s.life -= 0.018;
      if (s.life <= 0) {
        sparks.splice(i, 1);
        continue;
      }
      ctx.globalAlpha = s.life;
      ctx.fillStyle = s.color;
      ctx.beginPath();
      ctx.arc(s.x, s.y, 3, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    requestAnimationFrame(loop);
  }
  loop();
}

/* -------------------- WEB AUDIO API SOUND EFFECTS -------------------- */
function playTickSound() {
  if (!appState.settings.sound_enabled) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(660, ctx.currentTime);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.12);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.13);
  } catch {}
}

function playFanfareSound() {
  if (!appState.settings.sound_enabled) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const notes = [523.25, 659.25, 783.99, 1046.5];
    notes.forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, ctx.currentTime + i * 0.12);
      gain.gain.setValueAtTime(0.14, ctx.currentTime + i * 0.12);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.12 + 0.5);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.12);
      osc.stop(ctx.currentTime + i * 0.12 + 0.52);
    });
  } catch {}
}

/* -------------------- WINNER HISTORY & CLEAR HISTORY -------------------- */
async function loadWinners() {
  const q = encodeURIComponent(document.getElementById("historySearch")?.value || "");
  const pt = encodeURIComponent(document.getElementById("historyFilterType")?.value || "");
  const data = await apiFetch(`/api/winners?q=${q}&prize_type=${pt}`);
  appState.winners = data.winners;
  document.getElementById("tabWinnerCount").textContent = data.total;
  renderWinnersTable();
}

function renderWinnersTable() {
  const tbody = document.getElementById("historyTbody");
  if (!appState.winners.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:30px;">ยังไม่มีประวัติผู้ได้รับรางวัล</td></tr>`;
    return;
  }
  tbody.innerHTML = appState.winners
    .map(
      (w, idx) => `
      <tr>
        <td>${idx + 1}</td>
        <td><img class="avatar-sm" src="${escapeHtml(w.photo_path || DEFAULT_AVATAR)}" onerror="this.src='${DEFAULT_AVATAR}'" alt="" /></td>
        <td style="font-weight:700;color:var(--gold-bright);">${escapeHtml(w.prize_name)}</td>
        <td><span class="badge ${w.prize_type === "grand" ? "badge-red" : "badge-gold"}">${w.prize_type === "grand" ? "รางวัลใหญ่" : "รางวัลธรรมดา"}</span></td>
        <td>${escapeHtml(w.employee_id || "-")}</td>
        <td style="font-weight:600;">${escapeHtml(w.full_name)}</td>
        <td>${escapeHtml(w.position || "-")}</td>
        <td>${escapeHtml(w.department || "-")}</td>
        <td>${escapeHtml(w.won_at)}</td>
      </tr>
    `
    )
    .join("");
}

function openClearHistoryModal() {
  openModal("clearHistoryModal");
}

async function confirmClearHistory() {
  const scope = document.getElementById("clearScopeSelect").value;
  try {
    const res = await apiFetch("/api/history/clear", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scope }),
    });
    closeModal("clearHistoryModal");
    await Promise.all([loadWinners(), loadPrizes()]);
    showToast(`ล้างประวัติสำเร็จ (${res.deleted_winners} รายการ) และคืนสิทธิ์การสุ่มเรียบร้อยแล้ว`);
  } catch (err) {
    showToast(err.message, true);
  }
}

/* -------------------- BACKUP & RESTORE -------------------- */
function downloadBackup() {
  window.location.href = "/api/backup/export";
}

async function restoreBackup(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  if (!confirm("ต้องการกู้คืนข้อมูลจากไฟล์สำรองนี้หรือไม่? ข้อมูลปัจจุบันจะถูกแทนที่ด้วยไฟล์สำรอง")) return;
  try {
    const text = await file.text();
    const json = JSON.parse(text);
    await apiFetch("/api/backup/restore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(json),
    });
    await initApp();
    showToast("กู้คืนข้อมูลจากไฟล์สำรองสำเร็จ");
  } catch (err) {
    showToast("กู้คืนข้อมูลไม่สำเร็จ: " + err.message, true);
  }
}

document.addEventListener("DOMContentLoaded", initApp);
