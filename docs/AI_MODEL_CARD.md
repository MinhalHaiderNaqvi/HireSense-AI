# HireSense AI model card

## Intended use
Resume parsing, skills extraction, job relevance estimates, skill-gap suggestions, and interview practice feedback for candidate/recruiter assistance.

## Current methods
- PDF/DOCX text extraction (image-only scanned PDF OCR is not included).
- Skill extraction using a curated keyword taxonomy and boundary-aware matching.
- ATS estimate: transparent weighted heuristic over skill coverage, resume section completeness, document length, and optional target-skill match.
- Job matching: TF-IDF text similarity blended with explicit skill overlap by default. Optional Sentence Transformers embeddings can be enabled with `ENABLE_SENTENCE_TRANSFORMERS=true`; the configured model is downloaded on first use and falls back to TF-IDF if unavailable.
- Interview questions are templated from the role and required skills. Practice feedback uses answer structure/length signals; it is not an expert evaluation.

## Limitations
- Not a validated commercial ATS score, psychometric test, or predictor of job performance.
- Keyword taxonomy may miss synonyms, emerging skills, non-English resumes, and unusual formatting.
- TF-IDF is lexical, not deep semantic understanding. Embedding similarity may still encode bias or be mismatched to a specific occupation.
- Resume length and section signals are generic and should be interpreted in context.
- No OCR for scanned documents; no external generative AI provider is connected by default.

## Human oversight and fairness
Use scores as review aids only. Do not auto-reject or automatically hire candidates. Recruiters must review original documents and job-related evidence, allow candidates to correct profile data, and avoid protected attributes or proxy variables. Audit outcomes for disparate impact before any real employment use.
