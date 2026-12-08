/* 轮胎硫化台 · 前端共享层
 * TC09：统一失败锁只读模型（/api/tc09/locks + /api/tc09/merge-zone），
 * 动平衡抽检栏 / 出厂签策略屏 / 均匀合并区 / 硫变席 / 出模冷却 / 生胎入模 同源渲染。
 * 任何写操作被后端 LockRejected 拒绝时，错误对象携带 code/lock，页面据此亮红。
 */
window.TC = {
  tokenKey: "tirecure_token",
  user: null,
  tc09: { locks: null, merge: null, promise: null, timer: null },

  getToken() { try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (_) { return ""; } },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (_) {}
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Tirecure-Token"] = token;
    return h;
  },
  canWrite() { return !!(this.user && this.user.role === "dispatcher"); },

  esc(s) {
    return String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  },

  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (_) {}
        this.setToken("");
        location.href = "/login";
      };
    }
  },

  async boot(title) {
    this.wireChrome();
    let me = null;
    try { me = await this.get("/api/me"); } catch (_) { me = null; }
    if (!me || !me.user) { location.href = "/login"; return; }
    this.user = me.user;
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    if (me.user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = .5;
        el.querySelectorAll("input,button,select").forEach(i => i.disabled = true);
      });
    }
    this.renderChainHint();
    this.initTc09();
  },

  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前无阻断提示</span>';
        return;
      }
      box.innerHTML = `<p class="muted">共 ${data.count} 条（失败锁为 TC09 同源红锁）</p><ul style="padding-left:18px">` +
        data.items.slice(0, 14).map(i => {
          const cls = i.kind === "失败锁" ? "chip lock" : "chip warn";
          const icon = i.kind === "失败锁" ? "🔒 " : "";
          return `<li style="margin:4px 0"><span class="${cls}">${icon}${this.esc(i.kind)}</span> ` +
            `<strong>${this.esc(i.ref)}</strong> · <span>${this.esc(i.text)}</span></li>`;
        }).join("") + "</ul>";
    }).catch((e) => { box.textContent = e.message || String(e); });
  },

  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = `<p>${this.esc(readiness.summary_zh || "")}</p>` + (readiness.checks || []).map(c =>
      `<div class="chip ${c.ok ? "ok" : "warn"}">${this.esc(c.title)}: ${c.ok ? "可继续" : "阻断"}</div> ` +
      `<span class="muted">${this.esc(c.detail)}</span><br/>`
    ).join("");
  },

  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },

  async post(url, body) {
    const r = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const err = new Error(data.error || ("HTTP " + r.status));
      err.status = r.status;
      err.code = data.code || "";
      err.lock = data.lock || null;
      err.data = data;
      throw err;
    }
    return data;
  },

  async api(method, url, body) {
    if (method === "GET") return this.get(url);
    const data = await this.post(url, body);
    if (data.token) this.setToken(data.token);
    return data;
  },

  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set([...prefer, ...Object.keys(rows[0])])] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${this.esc(k)}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" + keys.map(k => `<td>${this.esc(r[k] ?? "")}</td>`).join("") + "</tr>").join("") + "</tbody></table>";
  },

  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    const text = String(msg && msg.message ? msg.message : msg);
    if (!bar) { alert(text); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = text;
    if (!err) setTimeout(() => bar.classList.add("hidden"), 4000);
  },

  /* ---------------- TC09 同源失败锁读模型 ---------------- */

  initTc09() {
    this.mountGlobalBanner();
    this.loadTc09().catch(() => {});
    if (!this.tc09.timer) {
      this.tc09.timer = setInterval(() => { this.loadTc09(true).catch(() => {}); }, 20000);
    }
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") this.loadTc09(true).catch(() => {});
    });
  },

  mountGlobalBanner() {
    if (document.getElementById("tc09-global-banner")) return;
    const host = document.createElement("div");
    host.id = "tc09-global-banner";
    const flash = document.getElementById("flash-bar");
    if (flash && flash.nextSibling) flash.parentNode.insertBefore(host, flash.nextSibling);
    else {
      const main = document.querySelector(".page-main");
      if (main) main.insertBefore(host, main.firstChild);
      else document.body.prepend(host);
    }
  },

  async loadTc09(force) {
    if (this.tc09.promise && !force) return this.tc09.promise;
    const p = Promise.all([
      this.get("/api/tc09/locks").catch(e => ({ __error: String(e) })),
      this.get("/api/tc09/merge-zone").catch(e => ({ __error: String(e) }))
    ]).then(([locks, merge]) => {
      this.tc09.locks = locks && !locks.__error ? locks : null;
      this.tc09.merge = merge && !merge.__error ? merge : null;
      this.renderTc09Chrome();
      try {
        window.dispatchEvent(new CustomEvent("tc09:ready", { detail: { locks: this.tc09.locks, merge: this.tc09.merge } }));
      } catch (_) {}
      return { locks: this.tc09.locks, merge: this.tc09.merge };
    }).finally(() => { this.tc09.promise = null; });
    this.tc09.promise = p;
    return p;
  },

  lockFor(batch) {
    const b = String(batch || "").trim();
    if (!b || !this.tc09.locks) return null;
    return (this.tc09.locks.locks || []).find(l => l.batch_no === b) || null;
  },

  /** 客户端预守卫：失败锁批号直接给出同源原因；服务端事务仍是最终裁决。 */
  guardSignable(batch) {
    const l = this.lockFor(batch);
    if (!l) return { ok: true, lock: null, reason: "" }; // 锁束未覆盖（无动平衡行等）交由后端判定
    if (l.locked || !l.signable) {
      return { ok: false, lock: l, reason: (l.reasons || []).join("；") || this.tc09.locks.rule };
    }
    return { ok: true, lock: l, reason: "" };
  },

  lampHtml(lamp, withText) {
    const map = { red: "红锁", green: "清锁可签", amber: "待检", gray: "无动平衡" };
    return `<span class="tc09-lamp ${this.esc(lamp || "gray")}" title="${this.esc(map[lamp] || lamp)}"></span>` +
      (withText ? `<span class="tc09-state ${this.esc(lamp || "gray")}">${this.esc(map[lamp] || lamp || "")}</span>` : "");
  },

  signBadgeHtml(lock) {
    if (!lock) return `<span class="tc09-badge">签徽 · 待锁束</span>`;
    if (lock.locked || !lock.signable) {
      return `<span class="tc09-badge dead">🔒 出厂硫化签徽不亮 · 失败禁签</span>`;
    }
    return `<span class="tc09-badge lit">${this.lampHtml("green")} 出厂硫化签徽亮 · 可签</span>`;
  },

  bannerHtml(bundle) {
    if (!bundle) return "";
    const locked = (bundle.locks || []).filter(l => l.locked);
    if (!locked.length) {
      return `<div class="tc09-banner ok">
        <h3>${this.lampHtml("green")}TC09 同源失败锁：当前无失败档，可签读集合 ${(bundle.signable_batches || []).length} 批</h3>
        <div class="tc09-mini">${this.esc(bundle.rule || "")}</div></div>`;
    }
    return `<div class="tc09-banner">
      <h3>${this.lampHtml("red")}TC09 失败锁告警：${locked.length} 个批号落失败档 —— 禁签发 / 禁预挂 / 禁入可签读集合</h3>
      <ul>${locked.map(l => `<li><strong>${this.esc(l.batch_no)}</strong>（动平衡单号 ${this.esc(l.source_no || "—")}）：${this.esc((l.reasons || []).join("；"))}</li>`).join("")}</ul>
      <div class="rule">同源规则：${this.esc(bundle.rule || "")} · 三栏同源：动平衡抽检栏 / 出厂签策略屏 / 均匀合并区</div>
    </div>`;
  },

  lockBoardHtml(bundle) {
    if (!bundle || !bundle.locks) return `<p class="muted">失败锁束加载中…</p>`;
    const locks = bundle.locks || [];
    if (!locks.length) return `<p class="muted">动平衡册暂无批号。</p>`;
    return `<div class="tc09-lock-grid">` + locks.map(l => `
      <div class="tc09-lock-item ${l.lamp}">
        <div class="li-head">
          <span class="li-batch">${this.lampHtml(l.lamp)}${this.esc(l.batch_no)}</span>
          ${this.lampHtml(l.lamp, true)}
        </div>
        <div>${this.signBadgeHtml(l)}</div>
        <div class="li-meta">动平衡：${this.esc((l.source && l.source.no) || l.source_no || "—")}
          ${l.balance ? "· 状态 " + this.esc(l.balance.status) : ""}</div>
        ${(l.reasons || []).length ? `<div class="tc09-reason">${this.esc(l.reasons.join("；"))}</div>` : ""}
      </div>`).join("") + `</div>
      <p class="tc09-mini" style="margin-top:8px">可签读集合（仅动平衡清锁通过）：${
        (bundle.signable_batches || []).length ? this.esc(bundle.signable_batches.join("、")) : "（空）"}</p>`;
  },

  mergeZoneHtml(data) {
    if (!data || !data.rows) return `<p class="muted">均匀合并区加载中…</p>`;
    if (!data.rows.length) return `<p class="muted">主链暂无批次。</p>`;
    return `<table class="tc09-merge-table"><thead><tr>
        <th>齐套灯</th><th>批号</th><th>失败锁/原因</th><th>七工序齐套</th><th>签态</th>
      </tr></thead><tbody>` +
      data.rows.map(r => {
        const steps = (r.steps || []).map(s => {
          const cls = s.failed ? "failed" : (s.present ? "present" : "missing");
          return `<span class="tc09-step ${cls}" title="${this.esc(s.title)}: ${this.esc(s.status || "缺")}">${this.esc(s.title)}${s.present ? "" : "·缺"}</span>`;
        }).join("");
        const reason = (r.reasons || []).length
          ? `<div class="tc09-reason">${this.esc(r.reasons.join("；"))}</div>`
          : `<span class="muted">${r.lamp === "green" ? "动平衡通过，齐套可读可签" : "无失败锁"}</span>`;
        return `<tr class="${r.lamp === "red" ? "tc09-row-red" : ""}">
          <td>${this.lampHtml(r.lamp, true)}</td>
          <td><strong>${this.esc(r.batch_no)}</strong><div class="tc09-mini">源单 ${this.esc(r.source_no || "—")} · ${r.completeness.present}/${r.completeness.total}</div></td>
          <td>${reason}</td>
          <td><div class="tc09-step-chips">${steps}</div></td>
          <td>${r.signable ? '<span class="tc09-state green">可签</span>' : (r.locked ? '<span class="tc09-state red">禁签</span>' : `<span class="tc09-state ${this.esc(r.lamp)}">${this.esc(r.state)}</span>`)}</td>
        </tr>`;
      }).join("") + `</tbody></table>`;
  },

  renderTc09Chrome() {
    const banner = document.getElementById("tc09-global-banner");
    if (banner) banner.innerHTML = this.bannerHtml(this.tc09.locks);
    document.querySelectorAll("[data-tc09-locks]").forEach(el => {
      el.innerHTML = this.lockBoardHtml(this.tc09.locks);
    });
    document.querySelectorAll("[data-tc09-merge-zone]").forEach(el => {
      el.innerHTML = this.mergeZoneHtml(this.tc09.merge);
    });
  }
};
TC.wireChrome();
