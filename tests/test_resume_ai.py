from app.services.resume_ai import analyze_resume, find_skills, match_score, evaluate_answer

SAMPLE = '''Professional Summary: Python developer and data analyst. Skills: Python, SQL, FastAPI, Git, pandas, machine learning. Experience: Built REST API services and data analysis projects. Education: MCA. Projects: Resume screening platform. Certifications: Python.'''

def test_skill_extraction_is_case_insensitive():
    assert {'python', 'sql', 'fastapi'} <= find_skills('PYTHON, Sql and FastAPI')

def test_resume_analysis_returns_explainable_breakdown():
    result = analyze_resume(SAMPLE, 'Python SQL Django')
    assert 0 <= result['ats_score'] <= 100
    assert set(result['score_breakdown']) == {'skills_coverage','section_completeness','resume_length','target_skill_match'}
    assert 'django' in result['missing_skills']
    assert result['score_note'].startswith('This is an indicative resume-readiness assessment')

def test_matching_is_bounded_and_nonzero_for_related_text():
    score = match_score(SAMPLE, 'Python developer role requiring Python, SQL and FastAPI')
    assert 0 <= score <= 100
    assert score > 0

def test_interview_feedback_is_bounded():
    result = evaluate_answer('Describe a project', 'I implemented a project because the approach improved the result and impact.')
    assert 0 <= result['practice_score'] <= 100
