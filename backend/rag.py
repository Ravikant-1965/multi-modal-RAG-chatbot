import csv
import json
import os
import re
import time

import pymupdf
import requests
from openai import OpenAI
from dotenv import load_dotenv
import chromadb

load_dotenv() #by default looks for .env file

EMBED_MODEL_NAME  = os.getenv("EMBED_MODEL", "nomic-ai/nomic-embed-text-v1.5")
KB_FOLDER         = os.getenv("KB_FOLDER")
VECTOR_STORE_FILE = os.getenv("VECTOR_STORE_FILE")


# Creates a persistent Chroma database folder on disk
chroma_client = chromadb.PersistentClient(path="./chromadbStorage")

# Create or fetch collection using cosine similarity
collection = chroma_client.get_or_create_collection(
    name="knowledge_base",
    metadata={"hnsw:space": "cosine"}
)


def _resolve_embed_provider():
    explicit = os.getenv("EMBED_PROVIDER", "").strip().lower()
    if explicit:
        return explicit
    if os.getenv("HF_TOKEN"):
        return "huggingface"
    if os.getenv("GEMINI_API_KEY"):
        return "gemini"
    if os.getenv("EMBED_API_KEY"):
        return "openai"
    return None


def _embed_huggingface(text):
    token = os.getenv("HF_TOKEN")
    if not token:
        raise RuntimeError("HF_TOKEN is not set for Hugging Face embeddings.")

    url = f"https://router.huggingface.co/hf-inference/models/{EMBED_MODEL_NAME}/pipeline/feature-extraction"
    response = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={"inputs": text, "options": {"wait_for_model": True}},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()

    # Handle both 1D sentence vector and 2D token-level embeddings
    if data and isinstance(data[0], list):
        return [sum(col) / len(data) for col in zip(*data)]
    return data


def _gemini_model_name():
    model = EMBED_MODEL_NAME
    if not model or model.startswith("nomic-ai/"):
        return "gemini-embedding-001"
    return model


def _gemini_retry_delay(response, attempt):
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            return max(1.0, float(retry_after))
        except ValueError:
            pass
    match = re.search(r'"retryDelay"\s*:\s*"([0-9.]+)s"', response.text or "")
    if match:
        return max(1.0, float(match.group(1)) + 1.0)
    return min(65.0, 5.0 * (2 ** attempt))


def _post_gemini_with_retry(url, api_key, payload, timeout=60):
    for attempt in range(7):
        response = requests.post(url, params={"key": api_key}, json=payload, timeout=timeout)
        if response.status_code == 429 and attempt < 6:
            delay = _gemini_retry_delay(response, attempt)
            print(f"Gemini API rate-limited (429). Retrying in {delay:.1f}s...", flush=True)
            time.sleep(delay)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError("Gemini embedding request exceeded retry attempts.")


def _embed_gemini(text):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set for Gemini embeddings.")

    model = _gemini_model_name()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
    data = _post_gemini_with_retry(
        url,
        api_key,
        {"content": {"parts": [{"text": text}]}},
        timeout=30,
    )
    return data["embedding"]["values"]


def _embed_gemini_batch(texts):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set for Gemini embeddings.")

    model = _gemini_model_name()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
    payload = {
        "requests": [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": t}]},
            }
            for t in texts
        ]
    }
    data = _post_gemini_with_retry(url, api_key, payload, timeout=60)
    return [item["values"] for item in data["embeddings"]]


def _embed_openai(text):
    api_key = os.getenv("EMBED_API_KEY")
    if not api_key:
        raise RuntimeError("EMBED_API_KEY is not set for OpenAI-compatible embeddings.")

    model = EMBED_MODEL_NAME
    if not model or model.startswith("nomic-ai/"):
        model = "text-embedding-3-small"

    embed_client = OpenAI(
        base_url=os.getenv("EMBED_BASE_URL") or None,
        api_key=api_key,
    )
    response = embed_client.embeddings.create(model=model, input=text)
    return response.data[0].embedding


_EMBED_PROVIDERS = {
    "huggingface": _embed_huggingface,
    "hf": _embed_huggingface,
    "gemini": _embed_gemini,
    "openai": _embed_openai,
}


def get_embedding(text):
    """Fetch a text embedding from the configured hosted embedding API."""
    provider = _resolve_embed_provider()
    embed_fn = _EMBED_PROVIDERS.get(provider)
    if not embed_fn:
        raise RuntimeError(
            "No hosted embedding API configured. Set HF_TOKEN, GEMINI_API_KEY, or EMBED_API_KEY."
        )
    return embed_fn(text)


def get_embeddings_batch(texts):
    """Fetch embeddings for a batch of texts, using batch API when supported."""
    if not texts:
        return []
    provider = _resolve_embed_provider()
    if provider == "gemini":
        return _embed_gemini_batch(texts)
    return [get_embedding(t) for t in texts]


def _load_text_file(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _load_pdf_file(path):
    doc = pymupdf.open(path)
    pages = []
    for i, page in enumerate(doc):
        txt = page.get_text("text").strip()
        if txt:
            pages.append(f"[Page {i + 1}]\n{txt}")
    doc.close()
    return "\n\n".join(pages)


def _load_csv_file(path):
    with open(path, "r", encoding="utf-8", errors="ignore", newline="") as f:
        reader = csv.DictReader(f)
        rows = []
        for row in reader:
            parts = [f"{k}: {v.strip()}" for k, v in row.items() if k and v and v.strip()]
            if parts:
                rows.append(" | ".join(parts))

    # Group rows into clean multi-row blocks so tabular records stay searchable
    blocks = []
    for i in range(0, len(rows), 8):
        blocks.append("\n".join(rows[i : i + 8]))
    return "\n\n".join(blocks)


_DOCUMENT_LOADERS = {
    ".txt": _load_text_file,
    ".md": _load_text_file,
    ".pdf": _load_pdf_file,
    ".csv": _load_csv_file,
}


# Load all supported documents (.txt, .md, .pdf, .csv) from KnowledgeBase
def load_documents(folder=KB_FOLDER):
    documents = []
    if not folder or not os.path.exists(folder):
        return documents

    for filename in sorted(os.listdir(folder)):
        ext = os.path.splitext(filename)[1].lower()
        loader = _DOCUMENT_LOADERS.get(ext)
        if not loader:
            continue

        path = os.path.join(folder, filename)
        text = loader(path).strip()
        if not text:
            print(f"RAG Loader: Skipped empty/image-only file '{filename}' (using companion OCR if present).")
            continue

        documents.append({
            "source": filename,
            "text": text,
        })

    return documents


# Add embeddings in the chunks
def add_embeddings(chunks):
    for chunk in chunks:
        vector = get_embedding(chunk["text"])
        chunk["vector"] = vector

    return chunks


def _split_long_text(text, max_chars=900, overlap=120):
    """Recursively split oversized text blocks while preserving natural boundaries."""
    if len(text) <= max_chars:
        return [text]

    pieces = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            # Prefer breaking on newline, sentence end, or space
            split_at = -1
            for sep in ("\n", ". ", " "):
                pos = text.rfind(sep, start + max_chars // 2, end)
                if pos != -1:
                    split_at = pos + len(sep)
                    break
            if split_at != -1:
                end = split_at

        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)

    return pieces


# Takes one file and creates multiple chunks using paragraph + recursive splitting
def chunk_document(document):
    chunks = []
    chunk_id = 0

    for part in document["text"].split("\n\n"):
        part = part.strip()
        if not part:
            continue
        for sub in _split_long_text(part):
            chunks.append({
                "source": document["source"],
                "chunk_id": chunk_id,
                "text": sub,
            })
            chunk_id += 1

    return chunks


# loads the knowledge base and creates chunks from each document
def create_chunks():
    documents = load_documents()
    chunks = []

    for document in documents:
        chunks.extend(chunk_document(document))

    return chunks


def _reset_collection():
    """Recreate the ChromaDB collection so new embedding dimensions take effect."""
    global collection
    chroma_client.delete_collection(name="knowledge_base")
    collection = chroma_client.get_or_create_collection(
        name="knowledge_base",
        metadata={"hnsw:space": "cosine"}
    )
    return collection


def index_documents(force_reindex=False):
    # Re-index if requested or if ChromaDB is currently empty
    if force_reindex or collection.count() == 0:
        if force_reindex:
            _reset_collection()
            print("ChromaDB: Reset collection for re-indexing.")

        chunks = create_chunks()
        if not chunks:
            print("ChromaDB: No chunks found to index.")
            return

        batch_size = 50
        total_indexed = 0
        for start in range(0, len(chunks), batch_size):
            if start > 0:
                time.sleep(1.5)
            batch = chunks[start : start + batch_size]
            texts = [c["text"] for c in batch]
            embeddings = get_embeddings_batch(texts)
            ids = [f"{c['source']}#{c['chunk_id']}" for c in batch]
            metadatas = [{"source": c["source"], "chunk_id": c["chunk_id"]} for c in batch]

            try:
                collection.upsert(
                    ids=ids,
                    documents=texts,
                    embeddings=embeddings,
                    metadatas=metadatas,
                )
            except Exception as e:
                if "dimension" not in str(e).lower():
                    raise
                _reset_collection()
                collection.upsert(
                    ids=ids,
                    documents=texts,
                    embeddings=embeddings,
                    metadatas=metadatas,
                )

            total_indexed += len(batch)
            print(f"ChromaDB: Indexed {total_indexed}/{len(chunks)} chunks...", flush=True)

        print(f"ChromaDB: Indexed {total_indexed} chunks into persistent storage.")
    else:
        print(f"ChromaDB: Loaded {collection.count()} existing chunks from disk.")
# ---[Previous]--- Before integrating ChromaDB
# def save_vector_store(chunks):
#     with open(VECTOR_STORE_FILE, "w", encoding="utf-8") as f:
#         json.dump(chunks, f, indent=4)




# ---[Previous]--- Before integrating ChromaDB
# def load_vector_store():
#     with open(VECTOR_STORE_FILE, "r", encoding="utf-8") as f:
#         return json.load(f) #returns the chunks

# def load_chunks():
#     if os.path.exists(VECTOR_STORE_FILE):
#         chunks = load_vector_store()
#         print(f"Loaded {len(chunks)} chunks from the {VECTOR_STORE_FILE}")
#     else:
#         chunks = create_chunks()
#         chunks = add_embeddings(chunks)
#         save_vector_store(chunks)
#         print(f"Created and embedded {len(chunks)} chunks and saved to {VECTOR_STORE_FILE}")

#     return chunks

# chunks = load_chunks()
# --- [NEW: Populate & Load ChromaDB on startup] ---
index_documents()

#Search method to search the top_k chunks for a user_query
def search(query, top_k=3):
    # --- [NEW: Handle empty collection]
    #If your knowledge base has fewer chunks than top_k (for example, you only have 2 chunks, but top_k=3),
    # ChromaDB can raise a warning. Adding a check for collection.count() avoids this:
    if collection.count() == 0:
        return []
    actual_k = min(top_k, collection.count())
    query_vector = get_embedding(query)
    query_results = collection.query(
        query_embeddings=[query_vector],
        n_results=actual_k
    )

    # Transform ChromaDB's output back to the format tools.py expects:
    results = []
    num_results = len(query_results["ids"][0])
    for i in range(num_results):
        metadata = query_results["metadatas"][0][i]
        document_text = query_results["documents"][0][i]
        # In cosine distance: similarity = 1 - distance
        distance = query_results["distances"][0][i]
        similarity_score = 1.0 - distance

        results.append({
            "source": metadata["source"],
            "chunk_id": metadata["chunk_id"],
            "text": document_text,
            "score": similarity_score,
            "size": len(document_text)
        })

    return results
# ---[Previous]--- Before integrating ChromaDB
# def search(query, top_k=3):
#     query_vector = get_embedding(query)

#     results = []
#     for chunk in chunks:
#         score = cosine_similarity(query_vector, chunk["vector"])
#         results.append(
#             {
#                 "score" : float(score),
#                 "source": chunk["source"],
#                 "chunk_id": chunk["chunk_id"],
#                 "text": chunk["text"],
#                 "size": len(chunk["text"])
#             }
#         )

#     results.sort(key=lambda rec: rec["score"], reverse=True)
#     return results[:top_k]