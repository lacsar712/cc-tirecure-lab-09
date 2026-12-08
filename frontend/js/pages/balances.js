/* 轮胎硫化台 · 动平衡复检（动平衡抽检栏 · TC09 失败锁第一现场） */
(function () {
  const api = "/api/balances";
  const title = "动平衡复检";
  let rowsCache = [];
  let selectedId = null;

  function statusChip(status) {
    const s = String(status || "");
    if (s === "失败") return '<span class="tc09-state red">失败 · 锁红</span>';
    if (["已完成", "正式", "已签发", "已封"].includes(s)) return '<span class="tc09-state green">' + TC.esc(s) + "</span>";
    return '<span class="tc09-state amber">' + TC.esc(s || "未测") + "</span>";
  }

  function renderLockBox() {
    const box = document.getElementById("balance-lock-box");
    if (!box) return;
    const bundle = TC.tc09.locks;
    box.innerHTML = TC.lockBoardHtml(bundle);
  }

  function renderTable() {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!rowsCache.length) { el.innerHTML = '<p class="muted">暂无动平衡记录</p>'; return; }
    const canWrite = TC.canWrite();
    el.innerHTML = "<table><thead><tr>" +
      "<th>ID</th><th>动平衡单号</th><th>批号</th><th>不平衡量 g·mm</th><th>状态/锁灯</th><th>失败原因（钉档）</th><th>操作</th>" +
      "</tr></thead><tbody>" +
      rowsCache.map(r => {
        const failed = String(r.status || "") === "失败";
        const reason = r.fail_reason || (String(r.note || "").replace(/^\[失败原因\]\s*/, ""));
        const ops = `<button type="button" class="tc09-btn-ghost" data-action="detail" data-id="${r.id}">详情</button>` +
          (failed ? "" : (canWrite ? ` <button type="button" class="tc09-btn-danger" data-action="fail" data-id="${r.id}" data-bal="${TC.esc(r.bal_no)}">判失败挂红</button>` : ""));
        return `<tr class="${failed ? "tc09-row-red" : ""}">
          <td>${TC.esc(r.id)}</td>
          <td><strong>${TC.esc(r.bal_no)}</strong></td>
          <td>${TC.esc(r.batch_no)}</td>
          <td>${TC.esc(r.gram_mm)}</td>
          <td>${statusChip(r.status)}</td>
          <td>${failed ? `<div class="tc09-reason">${TC.esc(reason || "（未填原因）")}</div>` : `<span class="muted">${TC.esc(r.note || "")}</span>`}</td>
          <td style="white-space:nowrap">${ops}</td>
        </tr>`;
      }).join("") + "</tbody></table>";
  }

  function renderDetail(id) {
    const box = document.getElementById("balance-detail-box");
    const r = rowsCache.find(x => String(x.id) === String(id));
    if (!box || !r) return;
    selectedId = id;
    const lock = TC.lockFor(r.batch_no);
    const reason = r.fail_reason || (String(r.note || "").replace(/^\[失败原因\]\s*/, ""));
    box.innerHTML = `<div class="tc09-detail">` +
      `动平衡单号：${TC.esc(r.bal_no)}　批号：${TC.esc(r.batch_no)}　ID：${TC.esc(r.id)}\n` +
      `不平衡量：${TC.esc(r.gram_mm)} g·mm　状态：${TC.esc(r.status)}\n` +
      `操作人：${TC.esc(r.actor || "—")}　更新时间：${TC.esc(r.updated_at || r.created_at || "—")}\n` +
      `失败原因 fail_reason：${r.fail_reason ? TC.esc(r.fail_reason) : "（无独立列值）"}\n` +
      `备注 note：${TC.esc(r.note || "—")}\n` +
      (String(r.status) === "失败"
        ? `\n🔴 同源失败锁：${lock ? (lock.reasons || []).map(TC.esc).join("；") : "锁束加载中…"}\n` +
          `裁决：出厂硫化签徽不亮 · 签发口同事务拒写主行+挂靠边 · 硫变预挂拒挂 · 均匀合并区红灯`
        : `\n🟢 同源锁态：${lock ? TC.esc(lock.state + " / lamp=" + lock.lamp) : "锁束加载中…"}`) +
      `</div>`;
  }

  async function refresh() {
    const data = await TC.get(api);
    rowsCache = data.items || [];
    renderTable();
    const sum = await TC.get(api + "/summary");
    const sumBox = document.getElementById("summary-box");
    if (sumBox) sumBox.textContent = JSON.stringify(sum, null, 2);
    if (selectedId) renderDetail(selectedId);
  }

  async function pinFailed(id, balNo) {
    const reason = window.prompt(
      `判 ${balNo} 失败挂红：请输入失败原因（将钉入动平衡详情 fail_reason/note，并同源点亮三栏红锁）：`,
      "残留不平衡量 18.6 g·mm 超过限值 12.0 g·mm（动平衡复检席判失败）"
    );
    if (reason === null) return;
    if (!reason.trim()) { TC.flash("失败原因不能为空", true); return; }
    try {
      await TC.post(`/api/balances/${id}/fail`, { reason: reason.trim() });
      TC.flash(`${balNo} 已判失败挂红，三栏同源失败锁已点亮`, false);
      await refresh();
      await TC.loadTc09(true);
      renderLockBox();
      renderDetail(id);
    } catch (ex) {
      TC.flash(ex, true);
      await TC.loadTc09(true).catch(() => {});
      renderLockBox();
    }
  }

  function bind() {
    TC.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => TC.flash(e, true));
    const lockBtn = document.getElementById("btn-tc09-refresh");
    if (lockBtn) lockBtn.onclick = async () => {
      try { await TC.loadTc09(true); renderLockBox(); TC.flash("动平衡抽检栏锁束已刷新", false); }
      catch (e) { TC.flash(e, true); }
    };
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        if (body.gram_mm) body.gram_mm = Number(body.gram_mm);
        await TC.post(api, body);
        TC.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
        await TC.loadTc09(true);
        renderLockBox();
      } catch (ex) { TC.flash(ex, true); }
    };
    document.getElementById("data-table").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-action]");
      if (!btn) return;
      const id = btn.dataset.id;
      if (btn.dataset.action === "detail") renderDetail(id);
      if (btn.dataset.action === "fail") pinFailed(id, btn.dataset.bal);
    });
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await TC.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        TC.renderReadiness(document.getElementById("readiness-box"), out.readiness);
        if (out.tc09) { TC.tc09.locks = out.tc09; renderLockBox(); }
      } catch (ex) { TC.flash(ex, true); }
    };
    window.addEventListener("tc09:ready", () => renderLockBox());
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await TC.boot(title);
        await TC.loadTc09();
        renderLockBox();
        await refresh();
      } catch (e) { TC.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
