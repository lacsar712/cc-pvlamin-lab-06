window.PV = {
  tokenKey: "pvlamin_token",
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
    if (token) h["X-Pvlamin-Token"] = token;
    return h;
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
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    if (me.user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = .5;
        el.querySelectorAll("input,button,select").forEach(i => i.disabled = true);
      });
    }
    this.renderChainHint();
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前无阻断提示</span>';
        return;
      }
      box.innerHTML = `<p class="muted">共 ${data.count} 条</p><ul>` +
        data.items.slice(0, 12).map(i => `<li><span class="chip warn">${i.kind}</span> ${i.ref} · ${i.text}</li>`).join("") +
        "</ul>";
    }).catch((e) => { box.textContent = e.message || String(e); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = `<p>${readiness.summary_zh || ""}</p>` + (readiness.checks || []).map(c =>
      `<div class="chip ${c.ok ? "ok" : "warn"}">${c.title}: ${c.ok ? "可继续" : "阻断"}</div> <span class="muted">${c.detail}</span><br/>`
    ).join("");
  },
  renderZoneGate(el, data) {
    if (!el) return;
    if (!data || !data.zone_detail) {
      el.innerHTML = '<p class="muted">输入批号后显示温区齐套缺口</p>';
      return;
    }
    const zd = data.zone_detail;
    const zoneChips = (zd.zones || []).map(z =>
      `<span class="chip ${z.gap ? "warn" : "ok"}">${z.zone_no}: ${z.status}${z.gap ? " · 缺口" : ""}</span>`
    ).join(" ");
    const card = data.frame_card;
    const shadowRows = (data.shadows || []).map(s =>
      `<tr><td>${s.ticket_no}</td><td>${s.track}</td><td>${s.el_no}</td><td>${s.dark_pct}</td><td>${s.status}</td><td>${s.archived ? "只读归档" : "不齐在途"}</td></tr>`
    ).join("");
    const formalRows = (data.formal_els || []).map(f =>
      `<tr><td>${f.el_no}</td><td>${f.dark_pct}</td><td>${f.status}</td></tr>`
    ).join("");
    el.innerHTML =
      `<div class="zone-head"><span class="chip ${zd.complete ? "ok" : "warn"}">温区齐套 ${zd.complete_count}/${zd.expected_count}</span>` +
      (zd.complete ? "" : `<span class="chip warn">缺口 ${zd.gap_count}</span>`) +
      `</div><div class="zone-zones">${zoneChips || '<span class="muted">无分区记录</span>'}</div>` +
      (zd.gap_reasons && zd.gap_reasons.length ? `<ul class="gap-reasons">${zd.gap_reasons.map(r => `<li>${r}</li>`).join("")}</ul>` : "") +
      `<h4>EL 分镜附页（影子票·只读）</h4>` +
      (shadowRows ? `<table><thead><tr><th>票号</th><th>轨</th><th>el_no</th><th>dark_pct</th><th>状态</th><th>归档</th></tr></thead><tbody>${shadowRows}</tbody></table>` : '<p class="muted">无影子票</p>') +
      `<h4>EL 正式读集合（边框可读）</h4>` +
      (formalRows ? `<table><thead><tr><th>el_no</th><th>dark_pct</th><th>状态</th></tr></thead><tbody>${formalRows}</tbody></table>` : '<p class="chip warn">正式读集合为空（不齐分区禁入）</p>') +
      (card ? `<h4>边框候审卡片</h4><div class="chip ${card.packable ? "ok" : "warn"}">${card.packable ? "可封装" : "候审阻断"}</div>` +
        `<ul class="gap-reasons">${(card.reasons || []).map(r => `<li>${r}</li>`).join("")}</ul>` : "");
  },
  async refreshZoneGate(refInputId, outId) {
    const ref = (document.getElementById(refInputId).value || "").trim();
    const out = document.getElementById(outId);
    if (!ref) { this.renderZoneGate(out, null); return; }
    const data = await this.get("/api/gate/zone?ref=" + encodeURIComponent(ref));
    this.renderZoneGate(out, data);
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
    if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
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
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" + keys.map(k => `<td>${r[k] ?? ""}</td>`).join("") + "</tr>").join("") + "</tbody></table>";
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    if (!bar) { alert(msg); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = String(msg && msg.message ? msg.message : msg);
  }
};
PV.wireChrome();
