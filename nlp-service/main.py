# nlp-service/main.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from summarizer import Summarizer
from generator import MCQGenerator
from typing import List

app = FastAPI(title="The Daily GK Express - NLP Service")

# instantiate models once (heavy)
summ = Summarizer()
mcg = MCQGenerator()

class GenerateRequest(BaseModel):
    title: str = ""
    content: str

class OptionOut(BaseModel):
    question: str
    options: List[str]
    correct_index: int
    answer: str
    context_sentence: str
    confidence: float

class GenerateResponse(BaseModel):
    mcqs: List[OptionOut]

@app.post("/generate-mcq", response_model=GenerateResponse)
def generate_mcq(req: GenerateRequest):
    if not req.content or len(req.content) < 50:
        raise HTTPException(status_code=400, detail="Content too short to generate MCQs")
    try:
        # 1. summarize (get top sentences)
        key_sents = summ.summarize(req.content, top_k=8)
        # 2. generate MCQs using generator (we pass full article for context)
        mcqs = mcg.generate_mcqs(req.content, top_k=6)
        # If generator returned fewer than desired, try using key sentences to force generation
        if len(mcqs) < 4:
            # attempt per key sentence
            for s in key_sents:
                # naive answer extraction: prefer entities
                from generator import nlp
                ents = nlp(s).ents
                if ents:
                    ans = ents[0].text
                else:
                    ans = s.split()[-1]
                try:
                    question = mcg._generate_question_from_sentence(s, ans)
                    distractors = mcg._select_distractors(s, ans, [e.text for e in nlp(req.content).ents], ents[0].label_ if ents else "NOUN")
                    options = distractors + [ans]
                    import random
                    random.shuffle(options)
                    mcqs.append({
                        "question": question,
                        "options": options,
                        "correct_index": options.index(ans),
                        "answer": ans,
                        "context_sentence": s,
                        "confidence": 0.5
                    })
                except Exception:
                    continue
                if len(mcqs) >= 4:
                    break
        return {"mcqs": mcqs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
