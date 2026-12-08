/* 轮胎硫化台 · 硫变仪读点（硫变席预挂签 · TC09 同锁拒挂失败胎） */
(function () {
  const api = "/api/rheos";
  const title = "硫变仪读点";

  function renderPrehangs(rows) {
    const el = document.getElementById("prehang-table");
    if (!el) return;
    if (!rows.length) { el.innerHTML = '<p class="muted">尚无预挂签（好胎清锁后可预挂；失败胎被同锁拒挂并留归档）。</p>'; return; }
    el.innerHTML = "<table><thead><tr><th>预挂号</th><th>批号</th><th>硫变单号</th><th>状态</th><th>备注</th><th>操作人</th><th>时间</th></tr></thead><tbody>" +
      rows.map(r => `<tr><td><strong>${TC.esc(r.prehang_no)}</strong></td><td>${TC.esc(r.batch_no)}</td>
        <td>${TC.esc(r.rheo_no || "—")}</td><td><span class="tc09-state green">${TC.esc(r.status)}</span></td>
        <td class="tc09-mini">${TC.esc(r.note || "")}</td><td>${TC.esc(r.actor || "")}</td>
        <td class="tc09-mini">${TC.esc(r.created_at || "")}</td></tr>`).join("") + "</tbody></table>";
  }

  async function loadPrehangs() {
    const data = await TC.get("/api/rheos/pre-sign");
    renderPrehangs(data.items || []);
    const dl = document.getElementById("tc09-rheo-batch-list");
    const bundle = TC.tc09.locks;
    if (dl && bundle) {
      dl.innerHTML = [...new Set([...(bundle.locked_batches || []), ...(bundle.signable_batches || [])])]
        .map(b => `<option value="${TC.esc(b)}"></option>`).join("");
    }
  }

  function updateGuard() {
    const input = document.getElementById("prehang-batch");
    const note = document.getElementById("prehang-guard");
    if (!input || !note) return;
    const batch = input.value.trim();
    if (!batch) { note.className = "tc09-guard-note"; note.textContent = ""; return; }
    const g = TC.guardSignable(batch);
    if (g.ok) {
      note.className = "tc09-guard-note show pass";
      note.textContent = g.lock ? `🟢 ${g.lock.state}：动平衡清锁，硫变席允许预挂签。` : "锁束未覆盖该批号，以服务端裁决为准。";
    } else {
      note.className = "tc09-guard-note show block";
      note.textContent = "🔒 " + g.reason + " —— 硫变席不得对失败胎预挂签。";
    }
  }

  async function refresh() {
    const rows = await TC.get(api);
    TC.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "rheo_no", "batch_no", "tc90_s", "status", "note"]);
    const sum = await TC.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  function bind() {
    TC.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => TC.flash(e, true));
    const lockBtn = document.getElementById("btn-tc09-refresh");
    if (lockBtn) lockBtn.onclick = async () => {
      try { await TC.loadTc09(true); await loadPrehangs(); TC.flash("硫变席锁束已刷新", false); }
      catch (e) { TC.flash(e, true); }
    };
    const batchInput = document.getElementById("prehang-batch");
    if (batchInput) batchInput.addEventListener("input", updateGuard);

    document.getElementById("prehang-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {
        batch_no: String(fd.get("batch_no") || "").trim(),
        rheo_no: String(fd.get("rheo_no") || "").trim(),
        note: "硫变席预挂签（TC09 同锁）"
      };
      if (!body.batch_no) { TC.flash("批号不能为空", true); return; }
      try { await TC.loadTc09(); } catch (_) {}
      const g = TC.guardSignable(body.batch_no);
      const result = document.getElementById("prehang-result");
      if (!g.ok) {
        updateGuard();
        if (result) result.innerHTML = `<div class="tc09-guard-note show block">✗ 预挂被前端预守卫拦截：${TC.esc(g.reason)}</div>`;
        TC.flash("失败胎禁止预挂签：" + g.reason, true);
        return;
      }
      try {
        const res = await TC.post("/api/rheos/pre-sign", body);
        const item = res.item || {};
        if (result) result.innerHTML = `<div class="tc09-guard-note show pass">✅ 预挂签已立：${TC.esc(item.prehang_no || "")}（${TC.esc(item.batch_no || body.batch_no)}，状态 ${TC.esc(item.status || "预挂")}）${res.idempotent ? "（幂等返回既有预挂）" : ""}</div>`;
        TC.flash("硫变预挂签成功", false);
        e.target.reset();
        batchInput && (batchInput.value = body.batch_no);
        await Promise.all([loadPrehangs(), TC.loadTc09(true)]);
      } catch (ex) {
        const lock = ex.lock || null;
        if (result) result.innerHTML = `<div class="tc09-guard-note show block">✗ 预挂被拒 <code>${TC.esc(ex.code || "ERROR")}</code>：${TC.esc(ex.message)}` +
          (lock ? `<br/>${TC.esc((lock.reasons || []).join("；"))}` : "") + `</div>`;
        TC.flash(ex, true);
        await TC.loadTc09(true).catch(() => {});
      }
    };

    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        if (body.tc90_s) body.tc90_s = Number(body.tc90_s);
        await TC.post(api, body);
        TC.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { TC.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await TC.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        TC.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { TC.flash(ex, true); }
    };
    window.addEventListener("tc09:ready", () => { updateGuard(); });
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await TC.boot(title);
        await TC.loadTc09();
        await Promise.all([refresh(), loadPrehangs()]);
        updateGuard();
      } catch (e) { TC.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
