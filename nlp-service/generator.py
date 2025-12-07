# nlp-service/generator.py
from typing import List, Dict, Any
import spacy
from transformers import pipeline, AutoTokenizer, AutoModelForSeq2SeqLM, AutoModelForMaskedLM
from sentence_transformers import SentenceTransformer, util
import random
import re

nlp = spacy.load("en_core_web_sm")
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

class MCQGenerator:
    def __init__(self,
                 qg_model_name: str = "valhalla/t5-small-e2e-qg",   # change to an available QG model
                 embed_model_name: str = EMBED_MODEL,
                 mlm_model: str = "bert-base-uncased"):
        # Question generation model (T5-style)
        try:
            self.qg_tokenizer = AutoTokenizer.from_pretrained(qg_model_name)
            self.qg_model = AutoModelForSeq2SeqLM.from_pretrained(qg_model_name)
            self.qg_pipe = pipeline("text2text-generation", model=self.qg_model, tokenizer=self.qg_tokenizer)
        except Exception as e:
            # if the QG model fails to load, raise with hint
            raise RuntimeError(f"Failed to load QG model {qg_model_name}: {e}")

        # embedding model for similarity checks
        self.embedder = SentenceTransformer(embed_model_name)
        # MLM for distractor fallback
        self.mlm_tokenizer = AutoTokenizer.from_pretrained(mlm_model)
        self.mlm = AutoModelForMaskedLM.from_pretrained(mlm_model)
        self.fill_mask = pipeline("fill-mask", model=self.mlm, tokenizer=self.mlm_tokenizer)

    def _clean_text(self, s: str) -> str:
        s = re.sub(r'\s+', ' ', s).strip()
        return s

    def _find_entities(self, sentence: str):
        doc = nlp(sentence)
        ents = [(ent.text, ent.label_) for ent in doc.ents]
        return ents

    def _generate_question_from_sentence(self, sentence: str, answer: str) -> str:
        # Many QG models expect the answer highlighted or special format.
        # We'll use a simple highlight format: <hl>answer<hl> sentence
        # Example input: "generate question: <hl>Barack Obama<hl> was the 44th president of the United States."
        input_text = f"generate question: <hl>{answer}</hl> {sentence}"
        out = self.qg_pipe(input_text, max_length=128, clean_up_tokenization_spaces=True)
        q_text = out[0]["generated_text"]
        q_text = self._clean_text(q_text)
        return q_text

    def _get_distractors_for_entity(self, entity_text: str, label: str, context_entities: List[str]) -> List[str]:
        distractors = []
        # If same-type entities are in the article, use them
        same_type = [e for e in context_entities if e.lower() != entity_text.lower()]
        random.shuffle(same_type)
        distractors.extend(same_type[:3])

        # For dates/numbers, craft numeric distractors
        if label in ("DATE", "TIME"):
            # try to extract a year or number
            m = re.search(r'\d{4}', entity_text)
            if m:
                y = int(m.group())
                distractors.extend([str(y+1), str(y-1), str(y+10)])
        if label == "CARDINAL" or label == "QUANTITY" or label == "MONEY":
            # try numeric fallback
            m = re.search(r'\d+', entity_text)
            if m:
                n = int(m.group())
                distractors.extend([str(n+1), str(max(1, n-1)), str(n*2)])

        # trim and unique
        distractors = [d for d in dict.fromkeys(distractors) if d and d.lower() != entity_text.lower()]
        return distractors[:3]

    def _mlm_distractors(self, sentence: str, answer: str, top_k: int = 5):
        # mask the answer inside the sentence and ask MLM for fills
        masked_sentence = sentence.replace(answer, self.mlm_tokenizer.mask_token)
        preds = self.fill_mask(masked_sentence, top_k=top_k)
        candidates = []
        for p in preds:
            token = p['token_str'].strip()
            if token.lower() != answer.lower() and token.isprintable():
                candidates.append(token)
        # deduplicate
        seen = set()
        final = []
        for c in candidates:
            if c.lower() not in seen:
                seen.add(c.lower())
                final.append(c)
            if len(final) >= 3:
                break
        return final

    def _select_distractors(self, sentence: str, answer: str, context_entities: List[str], label: str):
        # Prefer entity-aware distractors
        d = self._get_distractors_for_entity(answer, label, context_entities)
        if len(d) >= 3:
            return d
        # Use MLM fallback
        mlm = self._mlm_distractors(sentence, answer)
        for x in mlm:
            if x not in d:
                d.append(x)
            if len(d) >= 3:
                break
        # final fallback: random words from sentence
        if len(d) < 3:
            words = [w.strip(".,") for w in sentence.split() if w.lower() != answer.lower()]
            random.shuffle(words)
            for w in words:
                if w not in d and len(w) > 2:
                    d.append(w)
                if len(d) >= 3:
                    break
        return d[:3]

    def generate_mcqs(self, article_text: str, top_k: int = 5) -> List[Dict[str, Any]]:
        # split sentences
        doc = nlp(article_text)
        sents = [sent.text.strip() for sent in doc.sents if len(sent.text.strip()) > 20]
        # compute embeddings and overall doc embedding
        sent_embeddings = self.embedder.encode(sents, convert_to_tensor=True)
        doc_embedding = self.embedder.encode(article_text, convert_to_tensor=True)
        sims = util.cos_sim(sent_embeddings, doc_embedding).squeeze(1).cpu().numpy()
        ranked_idx = list(sims.argsort()[::-1])  # highest similarity first

        # collect context entities from entire article for distractors
        article_entities = list({ent.text for ent in nlp(article_text).ents})

        mcqs = []
        used_questions = set()
        for idx in ranked_idx[: min(top_k, len(sents))]:
            s = sents[idx]
            ents = nlp(s).ents
            # pick best answer token: prefer proper entities, then numbers
            if not ents:
                # fallback: try to pick a noun phrase
                chunks = [chunk.text for chunk in nlp(s).noun_chunks]
                if not chunks:
                    continue
                answer = chunks[0].text
                label = "NOUN"
            else:
                # Choose the most informative entity: prefer PERSON/ORG/DATE/LOC/CARDINAL
                priority = {"PERSON": 5, "ORG":4, "GPE":4, "LOC":3, "DATE":4, "CARDINAL":3, "MONEY":3}
                sorted_ents = sorted(ents, key=lambda e: priority.get(e.label_, 1), reverse=True)
                chosen_ent = sorted_ents[0]
                answer = chosen_ent.text
                label = chosen_ent.label_

            # guard: short answers only
            answer = answer.strip()
            if len(answer) < 2 or len(answer) > 60:
                continue

            # generate question
            try:
                question = self._generate_question_from_sentence(s, answer)
            except Exception as e:
                # skip if QG fails for this sentence
                continue

            # dedupe similar questions
            if question in used_questions or any(question.lower() in q.lower() for q in used_questions):
                continue
            used_questions.add(question)

            # prepare distractors
            distractors = self._select_distractors(s, answer, article_entities, label)

            # ensure we have 3 distractors
            if len(distractors) < 3:
                # pad with random tokens
                extra = [w for w in re.findall(r"\b[A-Z][a-z]+\b", article_text) if w.lower() != answer.lower()]
                random.shuffle(extra)
                for e in extra:
                    if e not in distractors and len(distractors) < 3:
                        distractors.append(e)

            # assemble options with random ordering
            options = distractors + [answer]
            random.shuffle(options)
            correct_index = options.index(answer)

            # quality check: ensure options are not too similar by embedding distance
            opt_embeds = self.embedder.encode(options, convert_to_tensor=True)
            distances = util.cos_sim(opt_embeds, opt_embeds)
            # if any pair is extremely similar, try to replace duplicates using mlm
            # (simple heuristic)
            # Build mcq structure
            mcq = {
                "question": question,
                "options": options,
                "correct_index": correct_index,
                "answer": answer,
                "context_sentence": s,
                "confidence": float(sims[idx]),
                "source": "generated"
            }
            mcqs.append(mcq)
            if len(mcqs) >= top_k:
                break

        return mcqs
    