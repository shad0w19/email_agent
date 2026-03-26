(async () => {
  const HOST_ID = "gmail-copilot-host";
  const API_BASE = "http://localhost:8000";
  const MAX_SUBJECT_LENGTH = 500;
  const MAX_BODY_LENGTH = 10000;
  const SIMPLE_EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  if (document.getElementById(HOST_ID)) {
    return;
  }

  const host = document.createElement("div");
  host.id = HOST_ID;
  document.documentElement.appendChild(host);

  const shadowRoot = host.attachShadow({ mode: "open" });
  const styleText = await fetch(chrome.runtime.getURL("styles.css")).then((response) => response.text());

  shadowRoot.innerHTML = `
    <style>${styleText}</style>
    <div class="copilot-root">
      <button class="copilot-fab" type="button" title="Open Gmail Copilot">✦</button>
      <section class="copilot-panel" aria-label="Gmail Copilot panel">
        <header class="panel-header">
          <div>
            <h2 class="panel-title">Gmail Copilot</h2>
            <p class="panel-subtitle">AI triage and one-shot outbound drafting</p>
          </div>
          <button class="panel-close" type="button" aria-label="Close panel">×</button>
        </header>

        <div class="tab-bar">
          <button class="tab-button active" data-tab="triage" type="button">📥 Triage</button>
          <button class="tab-button" data-tab="send" type="button">📤 Quick Send</button>
        </div>

        <div class="panel-body">
          <div class="spinner-overlay"><div class="spinner"></div></div>

          <section class="tab-content active" data-content="triage">
            <div id="triage-status" class="status"></div>
            <div class="action-row">
              <button id="fetch-triage" class="primary-button" type="button">Fetch Unread Emails</button>
            </div>
            <div id="triage-list" class="stack">
              <div class="empty-state">Fetch unread emails to see AI categorization, summaries, and ready-to-send draft replies.</div>
            </div>
          </section>

          <section class="tab-content" data-content="send">
            <div id="send-status" class="status"></div>
            <div class="stack">
              <div>
                <label class="label" for="quick-prompt">Prompt</label>
                <textarea id="quick-prompt" class="text-area" placeholder="Tell John I'll be 15 minutes late and ask him to start without me."></textarea>
              </div>
              <div class="action-row">
                <button id="generate-email" class="primary-button" type="button">Generate</button>
              </div>
              <div>
                <label class="label" for="quick-to">To</label>
                <input id="quick-to" class="text-input" type="email" placeholder="recipient@example.com" />
              </div>
              <div>
                <label class="label" for="quick-subject">Subject</label>
                <input id="quick-subject" class="text-input" type="text" placeholder="Subject" />
              </div>
              <div>
                <label class="label" for="quick-body">Body</label>
                <textarea id="quick-body" class="text-area" placeholder="Generated email body appears here."></textarea>
              </div>
              <div class="action-row">
                <button id="send-generated" class="secondary-button" type="button">🚀 Send</button>
              </div>
            </div>
          </section>
        </div>
      </section>
    </div>
  `;

  const root = shadowRoot.querySelector(".copilot-root");
  const fab = shadowRoot.querySelector(".copilot-fab");
  const closeButton = shadowRoot.querySelector(".panel-close");
  const tabButtons = Array.from(shadowRoot.querySelectorAll(".tab-button"));
  const tabContents = Array.from(shadowRoot.querySelectorAll(".tab-content"));
  const spinner = shadowRoot.querySelector(".spinner-overlay");
  const triageStatus = shadowRoot.getElementById("triage-status");
  const sendStatus = shadowRoot.getElementById("send-status");
  const triageList = shadowRoot.getElementById("triage-list");
  const fetchTriageButton = shadowRoot.getElementById("fetch-triage");
  const quickPrompt = shadowRoot.getElementById("quick-prompt");
  const quickTo = shadowRoot.getElementById("quick-to");
  const quickSubject = shadowRoot.getElementById("quick-subject");
  const quickBody = shadowRoot.getElementById("quick-body");
  const generateButton = shadowRoot.getElementById("generate-email");
  const sendGeneratedButton = shadowRoot.getElementById("send-generated");

  const setLoading = (isLoading) => {
    spinner.classList.toggle("show", isLoading);
    [fetchTriageButton, generateButton, sendGeneratedButton].forEach((button) => {
      button.disabled = isLoading;
    });
  };

  const setStatus = (element, type, message) => {
    element.className = `status show ${type}`;
    element.textContent = message;
  };

  const clearStatus = (element) => {
    element.className = "status";
    element.textContent = "";
  };

  const formatValidationDetail = (detail) => {
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          const loc = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "field";
          return `${loc}: ${item.msg}`;
        })
        .join("; ");
    }
    if (typeof detail === "string") {
      return detail;
    }
    return JSON.stringify(detail);
  };

  const extractEmailAddress = (value) => {
    const raw = String(value || "").trim();
    if (!raw) {
      return "";
    }
    if (SIMPLE_EMAIL_PATTERN.test(raw)) {
      return raw;
    }

    const bracketMatch = raw.match(/<([^<>]+)>/);
    if (bracketMatch && SIMPLE_EMAIL_PATTERN.test(bracketMatch[1].trim())) {
      return bracketMatch[1].trim();
    }

    const fallbackMatch = raw.match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i);
    return fallbackMatch ? fallbackMatch[0] : "";
  };

  const validateSendPayload = (payload) => {
    const to = (payload.to || "").trim();
    const subject = (payload.subject || "").trim();
    const body = (payload.body || "").trim();

    if (!to || !subject || !body) {
      return "To, Subject, and Body are required before sending.";
    }
    if (!SIMPLE_EMAIL_PATTERN.test(to)) {
      return "Enter a valid email in the To field (example: name@example.com).";
    }
    if (subject.length > MAX_SUBJECT_LENGTH) {
      return `Subject is too long. Max ${MAX_SUBJECT_LENGTH} characters.`;
    }
    if (body.length > MAX_BODY_LENGTH) {
      return `Body is too long. Max ${MAX_BODY_LENGTH} characters.`;
    }
    return null;
  };

  const apiRequest = async (path, options = {}) => {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {})
      },
      ...options
    });

    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const payload = await response.json();
        detail = formatValidationDetail(payload.detail || payload);
      } catch (error) {
        detail = await response.text();
      }
      throw new Error(detail || `Request failed with status ${response.status}`);
    }

    if (response.status === 204) {
      return null;
    }

    return response.json();
  };

  const replySubject = (subject) => {
    const normalized = (subject || "").trim();
    return normalized.toLowerCase().startsWith("re:") ? normalized : `Re: ${normalized || "Follow-up"}`;
  };

  const badgeClassName = (category) => {
    return `badge ${String(category || "other").toLowerCase().replace(/\s+/g, "-")}`;
  };

  const renderTriage = async () => {
    const stored = await chrome.storage.local.get(["triageEmails"]);
    const emails = stored.triageEmails || [];

    if (!emails.length) {
      triageList.innerHTML = `<div class="empty-state">Fetch unread emails to see AI categorization, summaries, and ready-to-send draft replies.</div>`;
      return;
    }

    triageList.innerHTML = emails.map((email, index) => `
      <article class="card" data-email-index="${index}">
        <div class="card-header">
          <div>
            <h3 class="card-title">${escapeHtml(email.subject)}</h3>
            <p class="card-meta">${escapeHtml(email.from_email)}</p>
          </div>
          <span class="${badgeClassName(email.category)}">${escapeHtml(email.category)}</span>
        </div>
        <p class="muted"><strong>Summary:</strong> ${escapeHtml(email.summary)}</p>
        <p class="muted"><strong>Body:</strong> ${escapeHtml(email.body_clean.slice(0, 280))}${email.body_clean.length > 280 ? "…" : ""}</p>
        <label class="label" for="draft-${index}">Draft Reply</label>
        <textarea id="draft-${index}" class="text-area">${escapeHtml(email.draft_reply)}</textarea>
        <div class="inline-actions">
          <button class="ghost-button" type="button" data-action="copy">Copy Draft</button>
          <button class="secondary-button" type="button" data-action="send">Send Reply</button>
        </div>
      </article>
    `).join("");

    triageList.querySelectorAll("[data-action='copy']").forEach((button) => {
      button.addEventListener("click", async (event) => {
        const card = event.currentTarget.closest("[data-email-index]");
        const draftField = card.querySelector(".text-area");
        await navigator.clipboard.writeText(draftField.value);
        setStatus(triageStatus, "success", "Draft copied to clipboard.");
      });
    });

    triageList.querySelectorAll("[data-action='send']").forEach((button) => {
      button.addEventListener("click", async (event) => {
        const card = event.currentTarget.closest("[data-email-index]");
        const index = Number(card.getAttribute("data-email-index"));
        const emailsFromStorage = (await chrome.storage.local.get(["triageEmails"])).triageEmails || [];
        const email = emailsFromStorage[index];
        const draftField = card.querySelector(".text-area");
        const payload = {
          to: extractEmailAddress(email.from_email),
          subject: replySubject(email.subject).trim(),
          body: draftField.value.trim()
        };

        clearStatus(triageStatus);
        const validationError = validateSendPayload(payload);
        if (validationError) {
          const recipientDetail = email.from_email ? ` Sender: ${email.from_email}` : "";
          setStatus(triageStatus, "error", `${validationError}${recipientDetail}`);
          return;
        }

        setLoading(true);
        try {
          await apiRequest("/api/send", {
            method: "POST",
            body: JSON.stringify(payload)
          });
          setStatus(triageStatus, "success", `Reply sent to ${payload.to}.`);
        } catch (error) {
          setStatus(triageStatus, "error", error.message);
        } finally {
          setLoading(false);
        }
      });
    });
  };

  const fetchTriage = async () => {
    clearStatus(triageStatus);
    setLoading(true);
    try {
      const data = await apiRequest("/api/inbound");
      await chrome.storage.local.set({ triageEmails: data });
      await renderTriage();
      setStatus(triageStatus, "success", `Fetched ${data.length} unread email${data.length === 1 ? "" : "s"}.`);
    } catch (error) {
      setStatus(triageStatus, "error", error.message);
    } finally {
      setLoading(false);
    }
  };

  const generateOutbound = async () => {
    clearStatus(sendStatus);
    if (!quickPrompt.value.trim()) {
      setStatus(sendStatus, "error", "Enter a prompt before generating an email.");
      return;
    }

    setLoading(true);
    try {
      const data = await apiRequest("/api/outbound", {
        method: "POST",
        body: JSON.stringify({ prompt: quickPrompt.value.trim() })
      });
      quickTo.value = data.to_email || "";
      quickSubject.value = data.subject || "";
      quickBody.value = data.body || "";
      await chrome.storage.local.set({ outboundDraft: data });
      setStatus(sendStatus, "success", "Draft generated. Review and send when ready.");
    } catch (error) {
      setStatus(sendStatus, "error", error.message);
    } finally {
      setLoading(false);
    }
  };

  const sendGenerated = async () => {
    clearStatus(sendStatus);
    const payload = {
      to: quickTo.value.trim(),
      subject: quickSubject.value.trim(),
      body: quickBody.value.trim()
    };

    const validationError = validateSendPayload(payload);
    if (validationError) {
      setStatus(sendStatus, "error", validationError);
      return;
    }

    setLoading(true);
    try {
      await apiRequest("/api/send", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      setStatus(sendStatus, "success", `Email sent to ${payload.to}.`);
    } catch (error) {
      setStatus(sendStatus, "error", error.message);
    } finally {
      setLoading(false);
    }
  };

  const switchTab = (tabName) => {
    tabButtons.forEach((button) => {
      button.classList.toggle("active", button.dataset.tab === tabName);
    });
    tabContents.forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.content === tabName);
    });
  };

  const hydrateStoredState = async () => {
    const { outboundDraft } = await chrome.storage.local.get(["outboundDraft"]);
    if (outboundDraft) {
      quickTo.value = outboundDraft.to_email || "";
      quickSubject.value = outboundDraft.subject || "";
      quickBody.value = outboundDraft.body || "";
    }
    await renderTriage();
  };

  const escapeHtml = (value) => String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");

  fab.addEventListener("click", () => {
    root.classList.toggle("panel-open");
  });

  closeButton.addEventListener("click", () => {
    root.classList.remove("panel-open");
  });

  tabButtons.forEach((button) => {
    button.addEventListener("click", () => switchTab(button.dataset.tab));
  });

  fetchTriageButton.addEventListener("click", fetchTriage);
  generateButton.addEventListener("click", generateOutbound);
  sendGeneratedButton.addEventListener("click", sendGenerated);

  try {
    await apiRequest("/api/health");
    await hydrateStoredState();
  } catch (error) {
    setStatus(triageStatus, "info", "Backend is not reachable yet. Start FastAPI on http://localhost:8000.");
    setStatus(sendStatus, "info", "Backend is not reachable yet. Start FastAPI on http://localhost:8000.");
  }
})();
