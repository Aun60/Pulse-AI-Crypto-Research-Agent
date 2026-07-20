// agent-widget.js
// ----------------
// Self-contained floating chat widget. Injects its own HTML into the
// page, so you only need to add <link agent-widget.css> and
// <script src="agent-widget.js"> to any page -- no other markup needed.
//
// This is the SAME /api/agent/ask backend as the full agent.html page,
// just presented as an always-visible corner widget instead of a
// separate page you have to navigate to.

(function () {
  const SUGGESTIONS = [
    "Is Bitcoin more volatile than Ethereum right now?",
    "What's trending right now?",
    "What is market cap vs fully diluted valuation?",
  ];

  // --- Build and inject the widget markup ---
  const fab = document.createElement("button");
  fab.className = "agent-fab";
  fab.innerHTML = `<span class="fab-dot"></span> Ask Pulse AI`;
  document.body.appendChild(fab);

  const panel = document.createElement("div");
  panel.className = "agent-widget-panel";
  panel.innerHTML = `
    <div class="agent-widget-header">
      <div class="title"><span class="dot"></span> Pulse AI research agent</div>
      <div class="actions">
        <button id="widgetExpand" title="Open full page">&#8599;</button>
        <button id="widgetClose" title="Close">&times;</button>
      </div>
    </div>
    <div class="agent-widget-tabs">
      <button class="tab-btn active" data-tab="chat">CHAT</button>
      <button class="tab-btn" data-tab="trace">AGENT TRACE</button>
    </div>
    <div class="agent-widget-body">
      <div class="agent-widget-view active" data-view="chat">
        <div class="widget-chat-log" id="widgetChatLog"></div>
        <form class="widget-chat-form" id="widgetChatForm">
          <input type="text" id="widgetChatInput" placeholder="Ask about any coin..." autocomplete="off">
          <button type="submit">Ask</button>
        </form>
      </div>
      <div class="agent-widget-view" data-view="trace">
        <div class="widget-trace-log" id="widgetTraceLog">
          <p class="widget-trace-empty">Tool calls will appear here as the agent reasons.</p>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(panel);

  // --- Element refs ---
  const chatLog = panel.querySelector("#widgetChatLog");
  const traceLog = panel.querySelector("#widgetTraceLog");
  const chatForm = panel.querySelector("#widgetChatForm");
  const chatInput = panel.querySelector("#widgetChatInput");
  const closeBtn = panel.querySelector("#widgetClose");
  const expandBtn = panel.querySelector("#widgetExpand");
  const tabBtns = panel.querySelectorAll(".tab-btn");
  const views = panel.querySelectorAll(".agent-widget-view");

  // --- Open/close ---
  function openPanel() {
    panel.classList.add("open");
    fab.classList.add("hidden");
    if (chatLog.children.length === 0) showSuggestions();
    chatInput.focus();
  }
  function closePanel() {
    panel.classList.remove("open");
    fab.classList.remove("hidden");
  }
  fab.addEventListener("click", openPanel);
  closeBtn.addEventListener("click", closePanel);
  expandBtn.addEventListener("click", () => { window.location.href = "/agent.html"; });

  // --- Tab switching ---
  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      tabBtns.forEach((b) => b.classList.remove("active"));
      views.forEach((v) => v.classList.remove("active"));
      btn.classList.add("active");
      panel.querySelector(`.agent-widget-view[data-view="${btn.dataset.tab}"]`).classList.add("active");
    });
  });

  // --- Chat rendering ---
  function addMessage(text, role) {
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    div.textContent = text;
    chatLog.appendChild(div);
    chatLog.scrollTop = chatLog.scrollHeight;
    return div;
  }

  function showSuggestions() {
    SUGGESTIONS.forEach((s) => {
      const div = document.createElement("div");
      div.className = "msg suggestion";
      div.textContent = s;
      div.addEventListener("click", () => {
        chatInput.value = s;
        chatForm.requestSubmit();
      });
      chatLog.appendChild(div);
    });
  }

  function renderTrace(trace) {
    traceLog.innerHTML = "";
    const steps = (trace || []).filter((s) => s.type === "tool_call");
    if (steps.length === 0) {
      traceLog.innerHTML = '<p class="widget-trace-empty">No tools were needed for this answer.</p>';
      return;
    }
    steps.forEach((step) => {
      const el = document.createElement("div");
      el.className = "widget-trace-step";
      el.innerHTML = `
        <div class="tool-name">${step.tool}()</div>
        <div class="tool-args">args: ${JSON.stringify(step.arguments)}</div>
        <div class="tool-result">${step.result}</div>
      `;
      traceLog.appendChild(el);
    });
  }

  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const question = chatInput.value.trim();
    if (!question) return;

    // Clear suggestion chips once a real conversation starts.
    chatLog.querySelectorAll(".suggestion").forEach((el) => el.remove());

    addMessage(question, "user");
    chatInput.value = "";
    const pending = addMessage("Thinking...", "agent pending");
    traceLog.innerHTML = '<p class="widget-trace-empty">Running...</p>';

    try {
      const res = await fetch("/api/agent/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `Server error: ${res.status}`);

      pending.textContent = data.answer;
      pending.classList.remove("pending");
      renderTrace(data.trace);
    } catch (err) {
      pending.textContent = "Something went wrong: " + err.message;
      pending.classList.remove("pending");
    }
  });
})();