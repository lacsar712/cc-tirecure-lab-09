/* 轮胎硫化台 · 出厂硫化签（出厂签策略屏 · TC09 甲案签发台 + 对账 + 归档） */
(function () {
  const api = "/api/certs";
  const title = "出厂硫化签";

  function renderStrategy() {
    const box = document.getElementById("strategy-box");
    if (box) box.innerHTML = TC.lockBoardHtml(TC.tc09.locks);
    const dl = document.getElementById("tc09-batch-list");
    const bundle = TC.tc09.locks;
    if (dl && bundle) {
      const batches = [
        ...(bundle.locked_batches || []),
        ...(bundle.signable_batches || [])
      ];
      dl.innerHTML = [...new Set(batches)].map(b => `<option value="${TC.esc(b)}"></option>`).join("");
    }
    updateGuard();
  }

  function updateGuard() {
    const input = document.getElementById("sign-batch");
    const note = document.getElementById("sign-guard");
    if (!input || !note) return;
    const batch = input.value.trim();
    if (!batch) { note.className = "tc09-guard-note"; note.textContent = ""; return; }
    const g = TC.guardSignable(batch);
    if (g.ok) {
      note.className = "tc09-guard-note show pass";
      note.textContent = g.lock ? `🟢 同源锁态 ${g.lock.state}：动平衡清锁通过，签徽点亮，可走甲案同事务签发。`
        : "锁束未覆盖该批号（无动平衡行），最终以服务端事务裁决为准。";
    } else {
      note.className = "tc09-guard-note show block";
      note.textContent = "🔒 客户端预守卫：" + g.reason + " —— 提交将被服务端 FAIL_LOCK 同事务拒写。";
    }
  }

  function renderCerts(rows) {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!rows.length) { el.innerHTML = '<p class="muted">暂无签册记录</p>'; return; }
    el.innerHTML = "<table><thead><tr><th>ID</th><th>签号</th><th>批号</th><th>签级</th><th>状态/签徽</th><th>备注</th><th>操作人</th></tr></thead><tbody>" +
      rows.map(r => {
        const formal = ["正式", "已签发"].includes(String(r.status || ""));
        const lock = TC.lockFor(r.batch_no);
        let badge;
        if (formal && lock && lock.locked) badge = TC.signBadgeHtml(lock);
        else if (formal) badge = '<span class="tc09-badge lit">🏅 ' + TC.esc(r.status) + "</span>";
        else badge = '<span class="tc09-badge">' + TC.esc(r.status || "草稿") + "</span>";
        return `<tr class="${formal && lock && lock.locked ? "tc09-row-red" : ""}">
          <td>${TC.esc(r.id)}</td><td><strong>${TC.esc(r.cert_no)}</strong></td>
          <td>${TC.esc(r.batch_no)}</td><td>${TC.esc(r.sign_grade)}</td>
          <td>${badge}</td><td class="tc09-mini">${TC.esc(r.note || "")}</td><td>${TC.esc(r.actor || "")}</td>
        </tr>`;
      }).join("") + "</tbody></table>";
  }

  async function refresh() {
    const data = await TC.get(api);
    renderCerts(data.items || []);
    const sum = await TC.get(api + "/summary");
    const sumBox = document.getElementById("summary-box");
    if (sumBox) sumBox.textContent = JSON.stringify(sum, null, 2);
  }

  async function loadReconcile() {
    const box = document.getElementById("reconcile-box");
    if (!box) return;
    try {
      const rec = await TC.get(api + "/reconcile");
      const splits = rec.splits || [];
      box.innerHTML = `<p>对账结论：<span class="${rec.consistent ? "tc09-recon-ok" : "tc09-recon-bad"}">` +
        (rec.consistent ? "✓ 账实同源一致" : "✗ 发现账实分裂 " + splits.length + " 处") + `</span></p>
        <p class="tc09-mini">计数：正式主行 ${rec.counts.formal_certs} · 挂靠边 ${rec.counts.edges} ·
          动平衡 ${rec.counts.balances}（失败 ${rec.counts.balance_failed}）· 归档 ${rec.counts.archive} · 预挂 ${rec.counts.prehangs}</p>` +
        (splits.length ? `<table><thead><tr><th>分裂类型</th><th>批号</th><th>签号/边号</th><th>说明</th></tr></thead><tbody>` +
          splits.map(s => `<tr class="tc09-row-red"><td>${TC.esc(s.type)}</td><td>${TC.esc(s.batch_no || "")}</td>
            <td>${TC.esc(s.cert_no || s.edge_no || "")}</td><td>${TC.esc(s.detail)}</td></tr>`).join("") + `</tbody></table>` : "") +
        `<details><summary class="tc09-mini">跨表联查 join 明细（${(rec.join || []).length} 行）</summary>
          <pre class="tc09-detail">${TC.esc(JSON.stringify(rec.join || [], null, 2))}</pre></details>`;
    } catch (e) { box.innerHTML = `<p class="tc09-recon-bad">对账口不可用：${TC.esc(e.message)}</p>`; }
  }

  async function loadArchive() {
    const box = document.getElementById("archive-table");
    if (!box) return;
    try {
      const data = await TC.get(api + "/archive");
      const rows = data.items || [];
      if (!rows.length) { box.innerHTML = '<p class="muted">暂无拒签归档（失败锁触发后在此留档）。</p>'; return; }
      box.innerHTML = "<table><thead><tr><th>归档号</th><th>批号</th><th>尝试签号</th><th>裁决结果</th><th>原因</th><th>锁源单</th><th>时间</th></tr></thead><tbody>" +
        rows.map(a => `<tr><td>${TC.esc(a.archive_no)}</td><td><strong>${TC.esc(a.batch_no)}</strong></td>
          <td>${TC.esc(a.cert_no || "—")}</td><td><span class="tc09-state red">${TC.esc(a.outcome)}</span></td>
          <td class="tc09-reason" style="color:var(--text)">${TC.esc(a.reason || "")}</td>
          <td>${TC.esc(a.lock_source || "—")}</td><td class="tc09-mini">${TC.esc(a.created_at || "")}</td></tr>`).join("") +
        "</tbody></table>";
    } catch (e) { box.innerHTML = `<p class="muted">归档读取失败：${TC.esc(e.message)}</p>`; }
  }

  function showSignResult(html, ok) {
    const box = document.getElementById("sign-result");
    if (box) box.innerHTML = `<div class="tc09-guard-note show ${ok ? "pass" : "block"}">${html}</div>`;
  }

  function bind() {
    TC.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => TC.flash(e, true));
    const lockBtn = document.getElementById("btn-tc09-refresh");
    if (lockBtn) lockBtn.onclick = async () => {
      try { await TC.loadTc09(true); renderStrategy(); TC.flash("策略锁束已刷新", false); }
      catch (e) { TC.flash(e, true); }
    };
    document.getElementById("btn-reconcile").onclick = () => loadReconcile().catch(e => TC.flash(e, true));
    document.getElementById("btn-archive").onclick = () => loadArchive().catch(e => TC.flash(e, true));

    const batchInput = document.getElementById("sign-batch");
    if (batchInput) batchInput.addEventListener("input", updateGuard);

    document.getElementById("sign-desk-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {
        batch_no: String(fd.get("batch_no") || "").trim(),
        cert_no: String(fd.get("cert_no") || "").trim(),
        sign_grade: Number(fd.get("sign_grade") || 9.6),
        status: "正式",
        note: "TC09 出厂签签发台（甲案同事务双写）"
      };
      if (!body.batch_no) { TC.flash("批号不能为空", true); return; }
      try { await TC.loadTc09(); } catch (_) {}
      const g = TC.guardSignable(body.batch_no);
      if (!g.ok) {
        updateGuard();
        showSignResult("🔒 " + TC.esc(g.reason) + "（前端预守卫拦截，未发请求）", false);
        TC.flash("失败锁禁签：" + g.reason, true);
        return;
      }
      try {
        const res = await TC.post("/api/certs/sign", body);
        const cert = res.item || {};
        const edge = res.edge || {};
        showSignResult(`✅ 签发成功（甲案同事务）：正式主行 <strong>${TC.esc(cert.cert_no)}</strong>（id=${TC.esc(cert.id)}）` +
          ` 与挂靠边 <strong>${TC.esc(edge.edge_no || "")}</strong>（cert_id=${TC.esc(edge.cert_id)}，` +
          `balance=${TC.esc(edge.bal_no || "—")}）已同提交；签徽点亮。`, true);
        TC.flash(`出厂硫化签 ${cert.cert_no} 正式成立，主行+挂靠边同事务双写`, false);
        e.target.reset();
        batchInput && (batchInput.value = body.batch_no);
        await Promise.all([refresh(), loadReconcile(), loadArchive(), TC.loadTc09(true)]);
        renderStrategy();
      } catch (ex) {
        const lock = ex.lock || null;
        showSignResult(`✗ 签发被拒 <code>${TC.esc(ex.code || "ERROR")}</code>（HTTP ${ex.status || "?"}）：${TC.esc(ex.message)}` +
          (lock && lock.source_no ? `<br/>锁源：${TC.esc(lock.source_no)} · ${TC.esc((lock.reasons || []).join("；"))}` : "") +
          `<br/>正式主行与挂靠边均未写入，拒绝尝试已沉只读归档。`, false);
        TC.flash(ex, true);
        await Promise.all([refresh(), loadArchive(), TC.loadTc09(true).catch(() => {})]);
        renderStrategy();
      }
    };

    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        if (body.sign_grade) body.sign_grade = Number(body.sign_grade);
        await TC.post(api, body);
        TC.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
        await TC.loadTc09(true);
        renderStrategy();
        loadReconcile();
      } catch (ex) {
        TC.flash(ex, true);
        await TC.loadTc09(true).catch(() => {});
        renderStrategy();
        loadArchive();
      }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await TC.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        TC.renderReadiness(document.getElementById("readiness-box"), out.readiness);
        if (out.tc09) { TC.tc09.locks = out.tc09; renderStrategy(); }
      } catch (ex) { TC.flash(ex, true); }
    };
    window.addEventListener("tc09:ready", renderStrategy);
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await TC.boot(title);
        await TC.loadTc09();
        renderStrategy();
        await refresh();
        await Promise.all([loadReconcile(), loadArchive()]);
      } catch (e) { TC.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
