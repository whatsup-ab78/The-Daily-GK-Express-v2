# nlp-service/summarizer.py
from sentence_transformers import SentenceTransformer, util
import nltk
from nltk.tokenize import sent_tokenize
import numpy as np

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

class Summarizer:
    def __init__(self, model_name: str = MODEL_NAME):
        self.model = SentenceTransformer(model_name)

    def extract_sentences(self, text: str):
        # split into sentences
        sents = sent_tokenize(text)
        # filter trivial sentences
        sents = [s.strip() for s in sents if len(s.strip()) > 20]
        return sents

    def rank_sentences(self, text: str, top_k: int = 5):
        sents = self.extract_sentences(text)
        if not sents:
            return []

        embeddings = self.model.encode(sents, convert_to_tensor=True)
        doc_embedding = self.model.encode(text, convert_to_tensor=True)
        # cosine similarity
        scores = util.cos_sim(embeddings, doc_embedding).squeeze(1).cpu().numpy()
        # pair (score, idx)
        ranked_idx = np.argsort(-scores)
        top = [sents[i] for i in ranked_idx[:min(top_k, len(sents))]]
        return top

    def summarize(self, text: str, top_k: int = 5):
        return self.rank_sentences(text, top_k=top_k)
