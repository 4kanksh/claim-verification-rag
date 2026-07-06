import os
import glob
from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings

# Constants
DATA_DIR = "data/articles"
CHROMA_DB_DIR = "backend/chroma_db"
CHUNK_SIZE = 250
CHUNK_OVERLAP = 50

# Initialize embedding model
model = SentenceTransformer('all-MiniLM-L6-v2')

# Initialize ChromaDB client
client = chromadb.PersistentClient(path=CHROMA_DB_DIR)
collection = client.get_or_create_collection(name="articles")

def chunk_text(text, chunk_size, overlap):
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i:i + chunk_size])
        chunks.append(chunk)
        i += chunk_size - overlap
    return chunks

def ingest_data():
    file_paths = glob.glob(os.path.join(DATA_DIR, "*.txt"))
    for file_path in file_paths:
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            if len(lines) < 3:
                continue
            title = lines[0].strip()
            source = lines[1].strip()
            body = " ".join([line.strip() for line in lines[2:]])
            
            chunks = chunk_text(body, CHUNK_SIZE, CHUNK_OVERLAP)
            
            for i, chunk in enumerate(chunks):
                doc_id = f"{os.path.basename(file_path)}_chunk_{i}"
                embedding = model.encode(chunk).tolist()
                
                collection.upsert(
                    ids=[doc_id],
                    embeddings=[embedding],
                    documents=[chunk],
                    metadatas=[{"title": title, "source": source}]
                )
    print("Ingestion complete!")

if __name__ == "__main__":
    ingest_data()
