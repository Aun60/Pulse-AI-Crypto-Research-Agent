"""
Knowledge-base validation utility.

The old architecture embedded Markdown into ChromaDB. The Vercel-friendly
architecture needs no generated database: Markdown files are indexed in memory
on first use. Run this command after editing docs to verify the corpus:

    python -m agent.build_knowledge_base
"""
from agent.vectorstore import collection_count, reset_collection

def main():
    reset_collection()
    count = collection_count()
    print(f"Knowledge base ready: {count} searchable chunks.")
    print("No ChromaDB build is required; Markdown files are indexed automatically.")

if __name__ == "__main__":
    main()
