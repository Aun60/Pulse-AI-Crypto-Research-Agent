# Pulse AI — Interview Prep & Concept Review

Read this like a study sheet, not a changelog. Every section should let
you re-derive the concept from scratch, not just recognize it.

---

## 1. The one-sentence pitch

"I extended a crypto dashboard into an agentic system: a hand-written
tool-calling agent loop that can search a local RAG knowledge base,
check live prices, and calculate real volatility, deciding for itself
across multiple turns which tools it needs before answering — with a
frontend trace panel showing every tool call."

---

## 2. RAG (Retrieval-Augmented Generation)

**What it is, in one sentence:** instead of relying on what the LLM
memorized during training, you fetch the most relevant pieces of your
own text data and stuff them into the prompt, so the model answers from
material you can point to.

**Why it exists:** LLMs (a) don't know your private/recent data, (b)
can hallucinate confident-sounding facts, (c) can't cite sources. RAG
fixes all three by grounding the answer in retrieved, verifiable text.

**The pipeline, step by step (map each to a file):**

1. **Chunking** (`vectorstore.py: chunk_text`) — split documents into
   ~500-character overlapping pieces. Why chunk at all? A whole document
   embedded as one vector is a blurry average of every idea in it;
   individual paragraphs give you precise, individually retrievable units.
   Why overlap? So a sentence split across a chunk boundary still
   appears whole in at least one chunk.

2. **Embedding** (`embeddings.py`) — turn each chunk into a vector of
   floats (384 numbers, from `all-MiniLM-L6-v2`) such that
   semantically-similar text produces nearby vectors. This is a local
   model, not an API call — zero cost, deterministic, ~80MB.

3. **Storage** (`vectorstore.py: ingest_document`) — store each chunk's
   vector + original text + metadata in ChromaDB, a local vector
   database persisted to disk.

4. **Retrieval** (`vectorstore.py: query`) — embed the user's QUESTION
   with the same model, then ask ChromaDB for the N stored vectors
   closest to it (cosine similarity). This is the entire "search"
   mechanism — no keywords, no SQL, pure vector nearness.

5. **Augmentation** — the retrieved chunks get returned as plain text
   to the agent (see `tools.py: search_knowledge_base`), which the LLM
   reads like any other tool result and incorporates into its answer.

**Common interview follow-ups you should be able to answer:**

- *"Why not just put your whole knowledge base in the system prompt?"*
  Context windows are finite and expensive; RAG scales to knowledge
  bases far larger than any prompt could hold, and only pulls in what's
  actually relevant to THIS question.
- *"What's cosine similarity, actually?"* The cosine of the angle
  between two vectors. 1.0 = pointing the same direction (very similar
  meaning), 0 = unrelated, -1 = opposite. It ignores vector magnitude,
  only direction — which is what you want when comparing meaning.
- *"What would you improve?"* Smarter chunking (split on sentence/
  paragraph boundaries instead of raw character counts), reranking
  retrieved results with a cross-encoder before returning them,
  or hybrid search (combine vector search with keyword/BM25 search)
  for queries where exact terms matter.
- *"How would you evaluate RAG quality?"* Check retrieval precision
  (are the retrieved chunks actually relevant?) separately from
  generation quality (did the model use them correctly?) — a common
  real-world failure is good retrieval + the model ignoring the context.

---

## 3. Agents / tool calling

**What it is, in one sentence:** an LLM that can request the execution
of external functions (tools) mid-conversation, see their results, and
decide — across multiple turns — when it has enough information to answer.

**Why LLMs need this at all:** a language model can only generate text.
It cannot know today's Bitcoin price, run a calculation reliably, or
query a database. Tool calling is the bridge: the model asks (in a
structured format), your code executes, your code reports back.

**The loop, step by step (map to `agent_loop.py: run_agent`):**

1. Send the model: system prompt + conversation history + the list of
   available tools (as JSON schemas — name, description, parameters).
2. Model responds with EITHER plain text (done) OR one or more
   structured tool-call requests (`{"name": ..., "arguments": {...}}`).
3. If tool calls: look up each tool by name in Python, execute it with
   the model-provided arguments, catch any errors (feed errors back to
   the model, don't crash).
4. Append the model's tool-call message AND the tool result(s)
   (`role: "tool"`) to the conversation history.
5. Go back to step 1 — the model now has the tool's output and decides:
   answer now, or call another tool.
6. Cap iterations (we use 5) so a confused model can't loop forever.

**Why this is called "ReAct"**: the model alternates between REasoning
("what do I need to answer this?") and ACTing (calling a tool to get
it) — hence Re-Act. It's not one big reasoning step, it's an
interleaved cycle.

**Why we hand-wrote this instead of using LangChain:** frameworks hide
this exact loop behind an abstraction (`AgentExecutor.run()` or
similar). Writing it manually means you can explain every single line
of what happens between "user asks a question" and "user gets an
answer" — which is precisely what gets probed in interviews. Also: it's
genuinely not that much code once you see it (~100 lines).

**Common interview follow-ups:**

- *"What stops an agent from calling tools forever?"* An iteration cap
  (we use `MAX_ITERATIONS = 5`) and, in production systems, often a
  token/cost budget too.
- *"What happens if a tool call fails?"* We catch the exception and
  feed the ERROR MESSAGE back to the model as the tool result (not to
  the user) — the model can then react, e.g. retry with different
  arguments or explain the limitation to the user. This is important:
  crashing the whole request on one bad tool call is bad UX.
- *"How is this different from a single function-calling API call?"*
  A single call can request ONE tool and stop. An agent LOOP keeps
  going — call tool, see result, maybe call another tool based on what
  the first one returned, etc. Multi-step reasoning, not one-shot.
- *"What's the difference between this and RAG?"* RAG is a single
  retrieval technique. Our agent uses RAG as ONE of its four tools —
  agents are the more general pattern; RAG is one useful tool an agent
  can have in its toolbox.
- *"How would you make this production-grade?"* Add structured logging/
  tracing (e.g. LangSmith-style observability, though we roll our own
  simple trace here), rate limiting, streaming responses instead of
  waiting for the full loop, and probably a proper framework once the
  tool count grows past a handful (LangGraph is the natural next step
  once you understand what it's abstracting).

---

## 4. Specific implementation details worth remembering

- **Model used:** `llama-3.3-70b-versatile` via Groq — same model as
  the original `/api/insights` single-shot call, now also driving the
  agent loop with `tools=` and `tool_choice="auto"`.
- **Vector dimensions:** 384 (from `all-MiniLM-L6-v2`).
- **Chunk size:** ~500 characters, 50-character overlap.
- **Vector DB:** ChromaDB, `PersistentClient`, stored at `agent/chroma_db/`.
- **4 tools:** `search_knowledge_base` (RAG), `get_live_price`,
  `calculate_volatility` (real stdev of % price changes from 7-day
  sparkline), `get_trending_coins` (CoinGecko's trending endpoint).
- **Volatility formula:** percentage change between consecutive price
  points, then `statistics.stdev()` of those percentage changes.

## 5. What I'd say if asked "what would you build next"

- Add a 5th tool that does something agentic beyond read-only lookups
  (e.g. building a small "watchlist" the agent can add coins to across
  a conversation) — shows state management, not just Q&A.
- Swap the hand-rolled loop for LangGraph once comfortable, to show
  familiarity with the industry-standard framework too.
- Add basic evaluation: a small set of test questions with expected
  tool-call sequences, run automatically to catch regressions.
