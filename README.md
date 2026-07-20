# Pulse AI — Live Crypto Dashboard + AI Research Agent

Pulse AI combines a real-time cryptocurrency dashboard with a tool-using AI research agent. The agent can retrieve grounded crypto knowledge, inspect live market prices, calculate recent volatility, and query trending coins before producing an answer. A visible Agent Trace shows which tools were called and what they returned.

## Features

### Live crypto dashboard
- Live prices and 24-hour price changes
- Top cryptocurrency market data
- 7-day sparkline charts
- AI-generated market insights
- Responsive vanilla HTML/CSS/JavaScript interface
- FastAPI backend

### AI research agent
- Custom agent loop in `agent/agent_loop.py` using Groq native tool calling
- No LangChain: tool selection, execution, retries, caching, and synthesis are implemented directly
- Four tools:
  - `search_knowledge_base`
  - `get_live_price`
  - `calculate_volatility`
  - `get_trending_coins`
- Duplicate tool-call caching within a request
- Retry handling for transient Groq `tool_use_failed` responses
- Forced final synthesis if the normal tool loop reaches its iteration limit
- Defensive handling for tools that return `null` arguments
- Agent Trace UI for inspecting tool calls and results
- Floating chat widget plus a full-page agent interface

## Current Knowledge Retrieval Architecture

The deployed version uses a lightweight local retrieval layer designed for serverless deployment.

```text
User question
    |
    v
Groq agent decides whether knowledge is needed
    |
    v
search_knowledge_base()
    |
    v
BM25-style lexical ranking + crypto-aware query expansion
    |
    v
Relevant Markdown knowledge chunks
    |
    v
Groq synthesizes a grounded answer
```

The knowledge corpus is stored as human-readable Markdown under `agent/knowledge/`. It covers topics including:

- Blockchain fundamentals and consensus
- Bitcoin and Ethereum
- Smart contracts and gas
- DeFi, AMMs, lending, and TVL
- Stablecoins and depeg risk
- Tokenomics, supply, FDV, and unlocks
- Market capitalization and market cycles
- Volatility and crypto risk management
- Wallets, private keys, custody, and common security threats
- Centralized and decentralized exchanges
- Liquidity, slippage, and market structure
- Technical analysis fundamentals and limitations
- Layer 2 scaling and rollups
- NFTs, DAOs, and Web3
- Oracles, bridges, and MEV
- Regulation and taxation concepts
- Fundamental analysis and crypto terminology

The retriever builds a small in-memory index automatically from these files. There is no database build step and no generated vector database required for deployment.

## Architecture

```text
Browser: Dashboard + Agent UI
             |
             v
POST /api/agent/ask
             |
             v
FastAPI (api/index.py)
             |
             v
run_agent() (agent/agent_loop.py)
             |
             +--> search_knowledge_base()
             |       -> local Markdown corpus
             |       -> BM25-style retrieval
             |
             +--> get_live_price()
             |       -> CoinGecko
             |
             +--> calculate_volatility()
             |       -> CoinGecko 7-day sparkline data
             |
             +--> get_trending_coins()
                     -> CoinGecko
             |
             v
Groq final synthesis
             |
             v
{ "answer": "...", "trace": [...] }
```

## Engineering Evolution: Original Vector RAG vs Deployed Retrieval

The first version of Pulse AI used a traditional local vector-RAG pipeline:

```text
Knowledge Markdown
    -> chunking
    -> Sentence Transformers (all-MiniLM-L6-v2)
    -> embeddings
    -> ChromaDB

User query
    -> Sentence Transformer query embedding
    -> ChromaDB similarity search
    -> relevant chunks
    -> Groq answer
```

This version was implemented and tested locally using `sentence-transformers` and `ChromaDB`. It provided semantic vector retrieval without a paid embeddings API.

During deployment, however, the Python serverless bundle became approximately **5 GB**, primarily because `sentence-transformers` brings heavyweight ML dependencies such as PyTorch/Transformers and ChromaDB adds its own dependency tree. Vercel rejected the function because it exceeded the applicable function bundle limit.

Rather than removing the knowledge feature or deploying a non-functional agent UI, the retrieval layer was redesigned for the deployment environment. The current version keeps the same tool-based agent architecture and grounded local knowledge corpus, but replaces the heavyweight embedding/vector runtime with dependency-free BM25-style lexical retrieval plus crypto-specific query expansion.

This trade-off is deliberate:

| Original approach | Current deployed approach |
|---|---|
| Sentence Transformers embeddings | Tokenized BM25-style relevance scoring |
| ChromaDB vector store | In-memory index over Markdown |
| Strong semantic similarity | Strong lexical relevance with domain synonym expansion |
| Heavy PyTorch/Transformers dependency | Python standard library only for retrieval |
| Generated `chroma_db` artifact | Markdown files are the source of truth |
| Excellent local prototype | Better fit for Vercel serverless constraints |

The original implementation remains an important part of the project's engineering history: it demonstrates vector embeddings, vector storage, document chunking, semantic retrieval, and RAG design. The deployed redesign demonstrates a separate engineering concern: adapting architecture to real infrastructure constraints instead of shipping an impractically large runtime.

## Project Structure

```text
Pulse-AI/
├── agent/
│   ├── agent_loop.py
│   ├── tools.py
│   ├── vectorstore.py          # lightweight retrieval implementation
│   ├── build_knowledge_base.py # validation utility; no DB build required
│   └── knowledge/              # Markdown knowledge corpus
├── api/
│   ├── index.py
│   └── coingecko.py
├── static/
├── requirements.txt
└── vercel.json
```

## Setup

```bash
python -m venv venv
```

Activate the environment:

```bash
# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Optionally validate the knowledge corpus:

```bash
python -m agent.build_knowledge_base
```

Run locally:

```bash
uvicorn api.index:app --reload
```

Then open the local dashboard and agent interface in your browser.

## Environment Variables

Create a local `.env` file:

```text
GROQ_API_KEY=your_key_here
GROQ_MODEL=llama-3.3-70b-versatile
```

`GROQ_MODEL` is optional if the default model is available. Configure the same variables in the deployment platform. Never commit `.env` or API keys.

## Deployment

The lightweight retrieval redesign removes `chromadb` and `sentence-transformers` from the production dependency list, significantly reducing the Python function bundle compared with the original vector-RAG prototype.

The project is designed for Vercel Git integration using `vercel.json`. Push the updated project to the connected branch and configure `GROQ_API_KEY` in Vercel Environment Variables.

## Important Notes

- Live market data depends on the availability and rate limits of the upstream CoinGecko API.
- Crypto information produced by the agent is educational and research-oriented, not financial advice.
- Knowledge-base answers are grounded in the local curated corpus, while current prices/trends are obtained through live tools.
- A lightweight lexical retriever is not identical to embedding-based semantic search. The architecture prioritizes deployability while retaining a broad, inspectable knowledge source and domain-aware retrieval.

---
Developed by **Aun Ali Kazi**
