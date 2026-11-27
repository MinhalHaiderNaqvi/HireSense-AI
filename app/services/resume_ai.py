import re, os
from pathlib import Path
from typing import Iterable
import fitz
from docx import Document
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

SKILL_TAXONOMY = {
 'python','java','javascript','typescript','sql','postgresql','mysql','mongodb','fastapi','django','flask','html','css','react','node.js',
 'machine learning','deep learning','nlp','scikit-learn','tensorflow','pytorch','pandas','numpy','power bi','tableau','excel','docker','aws',
 'git','linux','statistics','data analysis','rest api','communication','leadership','problem solving','agile','jira','c++','spark','kafka',
 'azure','gcp','kubernetes','computer vision','transformers','matplotlib','seaborn','data visualization','etl','data structures','oop'
}
SECTION_TERMS={
 'summary':['summary','objective','profile'], 'experience':['experience','employment','work history'],
 'education':['education','academic','qualification'], 'skills':['skills','technical skills','competencies'],
 'projects':['projects','project experience'], 'certifications':['certification','certifications','licenses'],
}

def extract_text(filename: str, content: bytes) -> str:
    suffix=Path(filename).suffix.lower()
    if suffix=='.pdf':
        with fitz.open(stream=content,filetype='pdf') as pdf: text='\n'.join(page.get_text('text') for page in pdf)
    elif suffix=='.docx':
        import io
        doc=Document(io.BytesIO(content));text='\n'.join(p.text for p in doc.paragraphs)
        for table in doc.tables:
            for row in table.rows: text+='\n'+' '.join(cell.text for cell in row.cells)
    else: raise ValueError('Only PDF and DOCX files are supported')
    cleaned=re.sub(r'\s+',' ',text).strip()
    if len(cleaned)<40: raise ValueError('Could not extract enough text. The file may be scanned; OCR support is not enabled yet.')
    return cleaned

def find_skills(text:str)->set[str]:
    lower=text.lower()
    return {skill for skill in SKILL_TAXONOMY if re.search(r'(?<![\w+#.])'+re.escape(skill)+r'(?![\w+#.])',lower)}

def analyze_resume(text:str,target_text:str='')->dict:
    lower=text.lower();found=find_skills(text);required=find_skills(target_text) if target_text else set();missing=sorted(required-found)
    words=len(text.split());sections={k:any(term in lower for term in terms) for k,terms in SECTION_TERMS.items()}
    section_score=round(sum(sections.values())/len(sections)*100,1)
    skill_score=round(min(100,len(found)/max(6, min(14,len(SKILL_TAXONOMY)*.22))*100),1)
    length_score=100 if 350<=words<=1100 else (75 if 180<=words<350 or 1100<words<=1500 else 45)
    target_score=round(len(found&required)/len(required)*100,1) if required else None
    # Explainable composite: skills 35%, section coverage 30%, length 15%, target relevance 20% when target exists.
    base=skill_score*.35+section_score*.30+length_score*.15
    ats=round(base+(target_score*.20 if target_score is not None else 20),1)
    suggestions=[]
    for section,present in sections.items():
        if not present:suggestions.append(f'Add a clearly labelled {section.title()} section if relevant to your background.')
    if words<250:suggestions.append('Add more detail to relevant projects and experience, including your individual contribution and measurable outcomes.')
    if words>1500:suggestions.append('Consider making the resume more concise and prioritizing the most relevant experience.')
    if not found:suggestions.append('Add a dedicated skills section containing only skills you can demonstrate.')
    if target_text and missing:suggestions.append('Address missing role skills only through truthful projects, coursework or experience; do not keyword-stuff.')
    if 'http' not in lower and ('github' in lower or 'portfolio' in lower): suggestions.append('Use a complete clickable portfolio or GitHub URL where appropriate.')
    return {'ats_score':min(100,max(0,ats)),'score_breakdown':{'skills_coverage':skill_score,'section_completeness':section_score,'resume_length':length_score,'target_skill_match':target_score},
      'sections_detected':sections,'skills_found':sorted(found),'missing_skills':missing,'suggestions':suggestions,'word_count':words,
      'score_note':'Explainable heuristic estimate, not a commercial ATS result or hiring decision. Review content manually.'}

_embedding_model = None

def match_score(resume_text:str,job_text:str)->float:
    if not resume_text.strip() or not job_text.strip():return 0.0
    semantic=0.0
    # Optional sentence-embedding mode. Install sentence-transformers and set ENABLE_SENTENCE_TRANSFORMERS=true.
    if os.getenv('ENABLE_SENTENCE_TRANSFORMERS','false').lower()=='true':
        global _embedding_model
        try:
            if _embedding_model is None:
                from sentence_transformers import SentenceTransformer
                _embedding_model=SentenceTransformer(os.getenv('SENTENCE_TRANSFORMER_MODEL','all-MiniLM-L6-v2'))
            vectors=_embedding_model.encode([resume_text,job_text],normalize_embeddings=True)
            semantic=float(vectors[0] @ vectors[1])*100
        except Exception:
            semantic=0.0
    if semantic==0.0:
        try:
            matrix=TfidfVectorizer(stop_words='english',ngram_range=(1,2)).fit_transform([resume_text,job_text])
            semantic=float(cosine_similarity(matrix[0:1],matrix[1:2])[0][0])*100
        except ValueError: semantic=0.0
    a=find_skills(resume_text);b=find_skills(job_text);overlap=(len(a&b)/len(b)*100) if b else 0
    return round(min(100,semantic*.55+overlap*.45),1)

def interview_questions(job_title:str,skills:Iterable[str],job_description:str='')->list[str]:
    """Return practical questions grounded in the selected job's title and requirements."""
    skills_list=[]
    seen=set()
    for item in skills:
        value=str(item).strip()
        if value and value.lower() not in seen:
            skills_list.append(value)
            seen.add(value.lower())
    text=(f"{job_title or ''} {job_description or ''} " + ' '.join(skills_list)).lower()
    questions=[]

    def add(items):
        for question in items:
            if question not in questions:
                questions.append(question)

    if any(x in text for x in ('data analyst','business analyst','data analysis','power bi','tableau')):
        add([
            'A business team gives you a raw sales dataset with missing values and duplicate rows. How would you clean and validate it before analysis?',
            'How would you use SQL to find monthly revenue, month-over-month growth and the top five products by sales?',
            'Which KPIs would you choose for a sales dashboard, and how would you explain them to a non-technical manager?',
            'When would you use Excel, Python or Power BI for an analysis task? Explain your choice with an example.',
            'A dashboard shows that sales dropped by 20% this month. What steps would you take to find the reason and verify the result?',
        ])
    if any(x in text for x in ('python developer','backend developer','software developer','fastapi','django','flask','rest api')):
        add([
            'How would you design a REST API endpoint in Python to create and retrieve records? Explain validation, status codes and error handling.',
            'Explain the difference between a list, tuple, set and dictionary in Python. Give a situation where you would use each.',
            'How would you connect a Python application to a SQL database and prevent SQL injection?',
            'How would you debug a slow API endpoint? Which measurements and tools would you check first?',
            'Describe how you would write unit tests for a Python function and test an API endpoint.',
        ])
    if any(x in text for x in ('machine learning','data scientist','ml engineer','scikit-learn','tensorflow','pytorch')):
        add([
            'You are given a labelled dataset for a classification problem. How would you split the data, build a baseline and select evaluation metrics?',
            'What is data leakage? Give an example of how it can produce an unrealistically high model score.',
            'How would you handle missing values, categorical features and class imbalance in a machine-learning pipeline?',
            'If a model performs well on training data but poorly on unseen data, how would you investigate and improve it?',
        ])
    if any(x in text for x in ('frontend developer','javascript','react','html','css','user interface','ui developer')):
        add([
            'How would you make a responsive page that works on mobile, tablet and desktop?',
            'How do you manage form validation and display useful error messages in JavaScript?',
            'How would you investigate a page that loads slowly or behaves differently across browsers?',
        ])
    if any(x in text for x in ('devops','cloud engineer','aws','azure','docker','kubernetes')):
        add([
            'How would you package an application with Docker and configure environment-specific settings safely?',
            'How would you investigate a deployment that works locally but fails in the cloud?',
            'What monitoring, logging and rollback steps would you include in a production deployment?',
        ])

    # Add a practical question for each advertised skill, using concrete prompts.
    skill_prompts={
        'python':'How would you use Python to automate a repetitive task relevant to this role? Describe the steps and error handling.',
        'sql':'Write or explain a SQL query to join two related tables and summarize the result. How would you check for duplicate rows?',
        'excel':'How would you use Excel formulas, PivotTables or lookup functions to summarize a large business dataset?',
        'power bi':'How would you model data and create a Power BI dashboard for the main KPIs in this role?',
        'statistics':'Which statistical method would you use to check whether a change in a business metric is meaningful, and why?',
        'pandas':'How would you use pandas to clean, transform and summarize a dataset? Which operations would you apply?',
        'numpy':'When would you use NumPy arrays instead of regular Python lists in a data-processing task?',
        'machine learning':'How would you choose a baseline model and evaluate whether it generalizes to new data?',
        'fastapi':'How would you build and validate a request endpoint in FastAPI, including response schemas and error handling?',
        'django':'How would you structure a Django application with models, views and authentication for this role?',
        'flask':'How would you structure a Flask API and validate incoming request data?',
        'javascript':'How would you use JavaScript to fetch data from an API and handle loading, success and error states?',
        'react':'How would you manage component state and API data in a React screen for this role?',
        'docker':'How would you build a Docker image for this application and keep secrets out of the image?',
        'aws':'Which AWS services would you choose to deploy this application and store its data, and why?',
        'git':'Describe a safe Git workflow for implementing a feature, reviewing changes and resolving a merge conflict.',
    }
    for skill in skills_list:
        key=skill.lower()
        if key in skill_prompts:
            add([skill_prompts[key]])
        elif len(questions)<10:
            add([f'The job lists {skill} as a requirement. Describe a realistic task where you would use it, the steps you would take and how you would verify the result.'])

    # Always include one role-specific project question, then cap the practice set.
    add([f'Describe a project or task that best proves you can perform the main responsibilities of the {job_title} role. What did you personally deliver and what was the result?'])
    return questions[:12]

def evaluate_answer(question:str,answer:str)->dict:
    words=answer.split();signals=['example','because','result','impact','approach','measured','implemented','learned']
    matched=[x for x in signals if x in answer.lower()]
    score=min(100,round((min(len(words),120)/120*55)+(len(matched)/len(signals)*45),1))
    return {'practice_score':score,'word_count':len(words),'strengths':['Answer includes concrete reasoning.' if matched else 'Try to explain your reasoning with a concrete example.'],'improvements':['Use a STAR structure: Situation, Task, Action, Result.','Mention your own contribution and a measurable outcome where possible.'],'note':'Automated practice feedback is approximate and should not be used as a hiring decision.'}
