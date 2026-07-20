// agent.js
// --------
// Talks to POST /api/agent/ask, renders the chat, and renders the
// step-by-step tool-call trace so you can SEE the agent reasoning,
// not just read its final answer.

const chatLog = document.getElementById("chatLog");
const traceLog = document.getElementById("traceLog");
const chatForm = document.getElementById("chatForm");
const chatInput = document.getElementById("chatInput");

function addMessage(text, role) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.textContent = text;
  chatLog.appendChild(div);
  chatLog.scrollTop = chatLog.scrollHeight;
  return div;
}

function renderTrace(trace) {
  traceLog.innerHTML = "";
  if (!trace || trace.length === 0) {
    traceLog.innerHTML = '<p class="trace-empty">No tools were needed for this answer.</p>';
    return;
  }

  trace.forEach((step) => {
    if (step.type !== "tool_call") return; // skip final_answer/max_iterations markers
    const el = document.createElement("div");
    el.className = "trace-step";
    el.innerHTML = `
      <div class="tool-name">${step.tool}()</div>
      <div class="tool-args">args: ${JSON.stringify(step.arguments)}</div>
      <div class="tool-result">${step.result}</div>
    `;
    traceLog.appendChild(el);
  });

  if (traceLog.innerHTML === "") {
    traceLog.innerHTML = '<p class="trace-empty">No tools were needed for this answer.</p>';
  }
}

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = chatInput.value.trim();
  if (!question) return;

  addMessage(question, "user");
  chatInput.value = "";
  const pending = addMessage("Thinking...", "agent pending");
  traceLog.innerHTML = '<p class="trace-empty">Running...</p>';

  try {
    const res = await fetch("/api/agent/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await res.json();
    if (!res.ok) {
      const detail = data.detail || `Server error: ${res.status}`;
      throw new Error(detail);
    }

    pending.textContent = data.answer;
    pending.classList.remove("pending");
    renderTrace(data.trace);
  } catch (err) {
    pending.textContent = "Something went wrong: " + err.message;
    pending.classList.remove("pending");
  }
});
