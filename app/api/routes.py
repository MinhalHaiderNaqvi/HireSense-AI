from datetime import datetime, timedelta
from pathlib import Path
import zipfile
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import StreamingResponse
import csv, io, hashlib, secrets, smtplib, logging
from email.message import EmailMessage
from sqlalchemy.orm import Session
from sqlalchemy import select, func, or_
from pydantic import BaseModel, Field
from app.db.session import get_db
from app.models.entities import (User, Job, ResumeAnalysis, Application, CandidateProfile, RecruiterProfile,
    SavedJob, Interview, Notification, AuditLog, PasswordResetToken)
from app.schemas.contracts import RegisterIn, LoginIn, JobCreate
from app.core.security import hash_password, verify_password, create_access_token, get_current_user, require_role
from app.services.resume_ai import extract_text, analyze_resume, match_score, interview_questions, find_skills, evaluate_answer
from app.core.config import settings

router = APIRouter(prefix='/api')

class ProfileIn(BaseModel):
    phone: str = ''; location: str = ''; headline: str = ''; summary: str = ''; education: str = ''
    experience_years: float = 0; skills: list[str] = []; links: dict = {}
class RecruiterIn(BaseModel):
    company_name: str = ''; website: str = ''; industry: str = ''; description: str = ''
class ApplyIn(BaseModel):
    resume_id: int | None = None
class StatusIn(BaseModel):
    status: str
    note: str = ''
class InterviewIn(BaseModel):
    scheduled_at: datetime
    meeting_link: str = ''
    notes: str = ''
class AnswerIn(BaseModel):
    question: str = Field(min_length=5)
    answer: str = Field(min_length=10)
class CompareIn(BaseModel):
    application_ids: list[int] = Field(min_length=2, max_length=5)
class JobExtendedIn(BaseModel):
    title: str = Field(min_length=3, max_length=180); company: str; location: str = 'Remote'
    description: str = Field(min_length=30); required_skills: list[str] = []
    employment_type: str = 'Full-time'; experience_level: str = 'Any'
    salary_min: int | None = None; salary_max: int | None = None


def audit(db, actor, action, entity='', entity_id='', details=''):
    db.add(AuditLog(actor_id=actor.id if actor else None, action=action, entity_type=entity, entity_id=str(entity_id), details=details))

def notify(db, user_id, title, message):
    db.add(Notification(user_id=user_id, title=title, message=message))

def user_dict(u):
    return {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'is_active':u.is_active,'is_verified':u.is_verified}
def job_dict(j):
    return {'id':j.id,'title':j.title,'company':j.company,'location':j.location,'description':j.description,
      'required_skills':[s.strip() for s in (j.required_skills or '').split(',') if s.strip()],
      'employment_type':j.employment_type,'experience_level':j.experience_level,'salary_min':j.salary_min,'salary_max':j.salary_max,
      'created_at':j.created_at.isoformat(),'recruiter_id':j.recruiter_id,'moderation_status':j.moderation_status}

@router.post('/auth/register')
def register(data: RegisterIn, db: Session = Depends(get_db)):
    if data.role not in {'candidate','recruiter'}: raise HTTPException(400,'Role must be candidate or recruiter')
    if len(data.password) < 10: raise HTTPException(400,'Password must contain at least 10 characters')
    if db.scalar(select(User).where(User.email == data.email)): raise HTTPException(409,'Email already registered')
    u=User(name=data.name,email=data.email,hashed_password=hash_password(data.password),role=data.role)
    db.add(u); db.flush()
    if u.role=='candidate': db.add(CandidateProfile(user_id=u.id))
    else: db.add(RecruiterProfile(user_id=u.id))
    audit(db,u,'account.registered','user',u.id); db.commit(); db.refresh(u)
    return user_dict(u)

@router.post('/auth/login')
def login(data: LoginIn, db: Session = Depends(get_db)):
    u=db.scalar(select(User).where(User.email==data.email))
    if not u or not verify_password(data.password,u.hashed_password): raise HTTPException(401,'Incorrect email or password')
    if not u.is_active: raise HTTPException(403,'Account is disabled. Contact administrator.')
    return {'access_token':create_access_token(u.id,u.role),'token_type':'bearer','role':u.role,'user':user_dict(u)}

class ForgotPasswordIn(BaseModel):
    email: str = Field(min_length=5, max_length=255)

class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=32, max_length=200)
    new_password: str = Field(min_length=10, max_length=128)

def send_password_reset_email(email: str, reset_url: str):
    msg = EmailMessage()
    msg['Subject'] = 'Reset your HireSense AI password'
    msg['From'] = settings.smtp_from_email
    msg['To'] = email
    msg.set_content(f"We received a request to reset your HireSense AI password.\n\nOpen this secure link within 30 minutes:\n{reset_url}\n\nIf you did not request this, ignore this email.")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        server.login(settings.smtp_username.strip(), settings.smtp_password.replace(" ", ""))
        server.send_message(msg)

@router.post('/auth/forgot-password')
def forgot_password(data: ForgotPasswordIn, db: Session = Depends(get_db)):
    # Always return the same public response to avoid revealing whether an account exists.
    response = {'message': 'If an account exists for that email, password reset instructions have been sent.'}
    user = db.scalar(select(User).where(func.lower(User.email) == data.email.strip().lower(), User.is_active == True))
    if not user:
        return response
    now = datetime.utcnow()
    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)).delete(synchronize_session=False)
    raw_token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash, expires_at=now + timedelta(minutes=30)))
    db.commit()
    reset_url = f"{settings.frontend_base_url.rstrip('/')}/?reset_token={raw_token}#auth"

    # In local development, always return a clickable reset URL so the developer
    # can complete password recovery even when Gmail/SMTP is unavailable.
    # Never expose this URL in production.
    if settings.app_env.lower() != 'production':
        response['development_reset_url'] = reset_url

    # Local development: deliberately skip SMTP and return the one-time reset URL
    # in the API response. This keeps password recovery usable without Gmail setup.
    # Production: send the reset URL by email; never expose it in the API response.
    if settings.app_env.lower() == 'production':
        if not (settings.smtp_host and settings.smtp_username and settings.smtp_password and settings.smtp_from_email):
            raise HTTPException(503, 'Password recovery email is not configured. Contact the administrator.')
        try:
            send_password_reset_email(user.email, reset_url)
        except Exception:
            logging.exception("HireSense password-reset email delivery failed")
            raise HTTPException(503, 'Password reset email could not be sent. Please try again later.')
    else:
        logging.info("Development mode: SMTP skipped; local password-reset URL returned in API response.")
    return response

@router.post('/auth/reset-password')
def reset_password(data: ResetPasswordIn, db: Session = Depends(get_db)):
    digest = hashlib.sha256(data.token.encode()).hexdigest()
    record = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == digest))
    now = datetime.utcnow()
    if not record or record.used_at is not None or record.expires_at <= now:
        raise HTTPException(400, 'This password reset link is invalid or has expired. Request a new one.')
    user = db.get(User, record.user_id)
    if not user or not user.is_active:
        raise HTTPException(400, 'This password reset link is invalid or has expired. Request a new one.')
    user.hashed_password = hash_password(data.new_password)
    record.used_at = now
    # Invalidate every other outstanding reset link for this account.
    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user.id, PasswordResetToken.id != record.id).delete(synchronize_session=False)
    audit(db, user, 'account.password_reset', 'user', user.id)
    db.commit()
    return {'message': 'Password updated successfully. Please sign in with your new password.'}

@router.get('/me')
def me(user: User=Depends(get_current_user)): return user_dict(user)

@router.get('/jobs')
def list_jobs(q:str='', location:str='', employment_type:str='', skill:str='', db:Session=Depends(get_db)):
    stmt=select(Job).where(Job.is_active==True, Job.moderation_status=='approved')
    if q: stmt=stmt.where(or_(Job.title.ilike(f'%{q}%'),Job.company.ilike(f'%{q}%'),Job.description.ilike(f'%{q}%')))
    if location: stmt=stmt.where(Job.location.ilike(f'%{location}%'))
    if employment_type: stmt=stmt.where(Job.employment_type==employment_type)
    if skill: stmt=stmt.where(Job.required_skills.ilike(f'%{skill}%'))
    return [job_dict(j) for j in db.scalars(stmt.order_by(Job.created_at.desc())).all()]

@router.post('/jobs')
def create_job(data:JobExtendedIn, db:Session=Depends(get_db), user:User=Depends(require_role('recruiter'))):
    profile=db.scalar(select(RecruiterProfile).where(RecruiterProfile.user_id==user.id))
    if not profile or profile.verification_status != 'verified': raise HTTPException(403,'Recruiter verification is required before publishing jobs')
    j=Job(recruiter_id=user.id,title=data.title,company=data.company,location=data.location,description=data.description,
      required_skills=', '.join(data.required_skills),employment_type=data.employment_type,experience_level=data.experience_level,
      salary_min=data.salary_min,salary_max=data.salary_max, moderation_status='pending')
    db.add(j); db.flush(); audit(db,user,'job.created','job',j.id); db.commit(); db.refresh(j)
    return {'id':j.id,'message':'Job posted successfully','job':job_dict(j)}

@router.put('/jobs/{job_id}')
def update_job(job_id:int,data:JobExtendedIn,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    j=db.get(Job,job_id)
    if not j or j.recruiter_id!=user.id: raise HTTPException(404,'Job not found')
    profile=db.scalar(select(RecruiterProfile).where(RecruiterProfile.user_id==user.id))
    if not profile or profile.verification_status != 'verified': raise HTTPException(403,'Verified recruiter account required')
    j.title=data.title;j.company=data.company;j.location=data.location;j.description=data.description;j.required_skills=', '.join(data.required_skills)
    j.employment_type=data.employment_type;j.experience_level=data.experience_level;j.salary_min=data.salary_min;j.salary_max=data.salary_max
    audit(db,user,'job.updated','job',j.id);db.commit();return {'message':'Job updated'}

@router.delete('/jobs/{job_id}')
def delete_job(job_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    j=db.get(Job,job_id)
    if not j or j.recruiter_id!=user.id: raise HTTPException(404,'Job not found')
    j.is_active=False;audit(db,user,'job.deactivated','job',j.id);db.commit();return {'message':'Job deactivated'}

@router.get('/recruiter/jobs')
def recruiter_jobs(db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    return [job_dict(j) for j in db.scalars(select(Job).where(Job.recruiter_id==user.id).order_by(Job.created_at.desc())).all()]

@router.get('/profile')
def get_profile(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    if user.role=='candidate':
        p=db.scalar(select(CandidateProfile).where(CandidateProfile.user_id==user.id))
        return {'user':user_dict(user),'profile':({'phone':p.phone,'location':p.location,'headline':p.headline,'summary':p.summary,'education':p.education,'experience_years':p.experience_years,'skills':p.skills or [],'links':p.links or {}} if p else {})}
    p=db.scalar(select(RecruiterProfile).where(RecruiterProfile.user_id==user.id))
    return {'user':user_dict(user),'profile':({'company_name':p.company_name,'website':p.website,'industry':p.industry,'description':p.description,'verification_status':p.verification_status} if p else {})}

@router.put('/profile/candidate')
def save_candidate_profile(data:ProfileIn,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    p=db.scalar(select(CandidateProfile).where(CandidateProfile.user_id==user.id))
    if not p: p=CandidateProfile(user_id=user.id);db.add(p)
    for k,v in data.model_dump().items(): setattr(p,k,v)
    audit(db,user,'candidate.profile.updated','profile',p.id);db.commit();return {'message':'Profile saved'}

@router.put('/profile/recruiter')
def save_recruiter_profile(data:RecruiterIn,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    p=db.scalar(select(RecruiterProfile).where(RecruiterProfile.user_id==user.id))
    if not p: p=RecruiterProfile(user_id=user.id);db.add(p)
    for k,v in data.model_dump().items(): setattr(p,k,v)
    p.verification_status='pending';audit(db,user,'recruiter.profile.updated','profile',p.id);db.commit();return {'message':'Company profile saved; verification pending'}

@router.post('/resumes/analyze')
async def analyze_uploaded_resume(file:UploadFile=File(...), version_label:str=Form('Current'), user:User=Depends(require_role('candidate')),db:Session=Depends(get_db)):
    safe_name=Path(file.filename or '').name
    suffix=Path(safe_name).suffix.lower()
    if not safe_name or suffix not in {'.pdf','.docx'}: raise HTTPException(400,'Upload a PDF or DOCX resume')
    content=await file.read(settings.max_upload_bytes + 1)
    if len(content)>settings.max_upload_bytes: raise HTTPException(413,f'Maximum file size is {settings.max_upload_bytes // (1024*1024)} MB')
    # Validate file signatures instead of trusting the client-provided extension/MIME type.
    if suffix=='.pdf' and not content.startswith(b'%PDF-'): raise HTTPException(400,'File content is not a valid PDF')
    if suffix=='.docx':
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if '[Content_Types].xml' not in archive.namelist() or 'word/document.xml' not in archive.namelist(): raise ValueError('Not a DOCX document')
        except Exception: raise HTTPException(400,'File content is not a valid DOCX')
    try: text=extract_text(safe_name,content)
    except ValueError as e: raise HTTPException(400,str(e))
    result=analyze_resume(text)
    db.query(ResumeAnalysis).filter(ResumeAnalysis.candidate_id==user.id).update({'is_current':False})
    r=ResumeAnalysis(candidate_id=user.id,filename=safe_name,extracted_text=text,ats_score=result['ats_score'],skills_found=', '.join(result['skills_found']),missing_skills=', '.join(result['missing_skills']),version_label=version_label,is_current=True)
    db.add(r);db.flush();audit(db,user,'resume.analyzed','resume',r.id);db.commit()
    return {'analysis_id':r.id,'version_label':r.version_label,**result}

@router.get('/resumes')
def resumes(db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    rows=db.scalars(select(ResumeAnalysis).where(ResumeAnalysis.candidate_id==user.id).order_by(ResumeAnalysis.created_at.desc())).all()
    return [{'id':r.id,'filename':r.filename,'version_label':r.version_label,'ats_score':r.ats_score,'skills_found':r.skills_found.split(', ') if r.skills_found else [],'is_current':r.is_current,'created_at':r.created_at.isoformat()} for r in rows]

@router.post('/resumes/{resume_id}/set-current')
def set_current_resume(resume_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    r=db.get(ResumeAnalysis,resume_id)
    if not r or r.candidate_id!=user.id: raise HTTPException(404,'Resume version not found')
    db.query(ResumeAnalysis).filter(ResumeAnalysis.candidate_id==user.id).update({'is_current':False});r.is_current=True;db.commit();return {'message':'Current resume updated'}

@router.get('/resumes/{resume_id}/report')
def resume_report(resume_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    r=db.get(ResumeAnalysis,resume_id)
    if not r or r.candidate_id!=user.id: raise HTTPException(404,'Resume not found')
    result=analyze_resume(r.extracted_text)
    return {'analysis_id':r.id,'filename':r.filename,'ats_score':r.ats_score,**result}

@router.post('/jobs/{job_id}/recommendations')
def recommend(job_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    j=db.get(Job,job_id);r=db.scalar(select(ResumeAnalysis).where(ResumeAnalysis.candidate_id==user.id,ResumeAnalysis.is_current==True).order_by(ResumeAnalysis.created_at.desc()))
    if not j or not j.is_active: raise HTTPException(404,'Job not found')
    if not r: raise HTTPException(400,'Upload and analyze a resume first')
    target=f'{j.title} {j.description} {j.required_skills}';score=match_score(r.extracted_text,target);analysis=analyze_resume(r.extracted_text,target)
    return {'job_id':j.id,'job_title':j.title,'match_score':score,'skills_found':analysis['skills_found'],'missing_skills':analysis['missing_skills'],'explanation':'Hybrid text similarity plus explicit skill overlap. If sentence embeddings are enabled and available, contextual embeddings are used; otherwise TF-IDF is used. Decision support only; manually review every application.'}

@router.get('/recommendations')
def recommendations(db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    r=db.scalar(select(ResumeAnalysis).where(ResumeAnalysis.candidate_id==user.id,ResumeAnalysis.is_current==True).order_by(ResumeAnalysis.created_at.desc()))
    if not r: raise HTTPException(400,'Upload a resume first')
    out=[]
    for j in db.scalars(select(Job).where(Job.is_active==True,Job.moderation_status=='approved')).all():
        score=match_score(r.extracted_text,f'{j.title} {j.description} {j.required_skills}')
        out.append({**job_dict(j),'match_score':score})
    return sorted(out,key=lambda x:x['match_score'],reverse=True)[:20]

@router.get('/skill-gap/{job_id}')
def skill_gap(job_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    j=db.get(Job,job_id);r=db.scalar(select(ResumeAnalysis).where(ResumeAnalysis.candidate_id==user.id,ResumeAnalysis.is_current==True).order_by(ResumeAnalysis.created_at.desc()))
    if not j or not r: raise HTTPException(404,'Job or current resume not found')
    have=find_skills(r.extracted_text);need=find_skills(j.required_skills+' '+j.description);missing=sorted(need-have)
    return {'job_title':j.title,'matched_skills':sorted(have&need),'missing_skills':[{'skill':s,'priority':'high' if s in j.required_skills.lower() else 'medium','learning_action':f'Build a small portfolio project demonstrating {s}.'} for s in missing]}

@router.get('/resume/improvements')
def resume_improvements(db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    r=db.scalar(select(ResumeAnalysis).where(ResumeAnalysis.candidate_id==user.id,ResumeAnalysis.is_current==True).order_by(ResumeAnalysis.created_at.desc()))
    if not r: raise HTTPException(400,'Upload a resume first')
    a=analyze_resume(r.extracted_text)
    tips=list(a['suggestions'])
    tips += ['Use quantified outcomes where truthful, such as time saved, revenue supported or error reduction.','Tailor the professional summary to each role without adding skills or experience you do not have.']
    return {'ats_score':a['ats_score'],'suggestions':tips,'word_count':a['word_count'],'note':'Suggestions are rule-based writing guidance. Verify every change is accurate.'}

@router.get('/interviews/questions')
def get_questions(job_id:int,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    j=db.get(Job,job_id)
    if not j or (j.recruiter_id != user.id and j.moderation_status != 'approved'): raise HTTPException(404,'Job not found')
    skills=[s.strip() for s in j.required_skills.split(',') if s.strip()]
    return {'job_title':j.title,'questions':interview_questions(j.title,skills)}

@router.post('/applications/{job_id}')
def apply_job(job_id:int,data:ApplyIn,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    j=db.get(Job,job_id)
    if not j or not j.is_active or j.moderation_status!='approved': raise HTTPException(404,'Job unavailable')
    if db.scalar(select(Application).where(Application.job_id==job_id,Application.candidate_id==user.id)): raise HTTPException(409,'Already applied to this job')
    r=db.get(ResumeAnalysis,data.resume_id) if data.resume_id else db.scalar(select(ResumeAnalysis).where(ResumeAnalysis.candidate_id==user.id,ResumeAnalysis.is_current==True))
    if not r or r.candidate_id!=user.id: raise HTTPException(400,'Select or upload a resume before applying')
    score=match_score(r.extracted_text,j.title+' '+j.description+' '+j.required_skills)
    a=Application(job_id=job_id,candidate_id=user.id,resume_analysis_id=r.id,match_score=score)
    db.add(a);db.flush();notify(db,j.recruiter_id,'New application',f'{user.name} applied for {j.title}.');audit(db,user,'application.submitted','application',a.id);db.commit();return {'id':a.id,'status':a.status,'match_score':score}

@router.get('/applications/mine')
def my_applications(db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    rows=db.scalars(select(Application).where(Application.candidate_id==user.id).order_by(Application.created_at.desc())).all();out=[]
    for a in rows:
        j=db.get(Job,a.job_id);out.append({'id':a.id,'job':job_dict(j) if j else None,'status':a.status,'match_score':a.match_score,'created_at':a.created_at.isoformat()})
    return out

@router.post('/saved-jobs/{job_id}')
def save_job(job_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    if not db.get(Job,job_id): raise HTTPException(404,'Job not found')
    if not db.scalar(select(SavedJob).where(SavedJob.candidate_id==user.id,SavedJob.job_id==job_id)): db.add(SavedJob(candidate_id=user.id,job_id=job_id));db.commit()
    return {'message':'Job saved'}
@router.delete('/saved-jobs/{job_id}')
def unsave_job(job_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    x=db.scalar(select(SavedJob).where(SavedJob.candidate_id==user.id,SavedJob.job_id==job_id))
    if x: db.delete(x);db.commit()
    return {'message':'Job removed from saved list'}
@router.get('/saved-jobs')
def saved_jobs(db:Session=Depends(get_db),user:User=Depends(require_role('candidate'))):
    rows=db.scalars(select(SavedJob).where(SavedJob.candidate_id==user.id)).all();return [job_dict(db.get(Job,x.job_id)) for x in rows if db.get(Job,x.job_id)]

@router.get('/recruiter/applications')
def recruiter_applications(job_id:int|None=None,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    jobs=db.scalars(select(Job).where(Job.recruiter_id==user.id)).all();ids=[j.id for j in jobs]
    stmt=select(Application).where(Application.job_id.in_(ids)) if ids else select(Application).where(Application.id==-1)
    if job_id: stmt=stmt.where(Application.job_id==job_id)
    out=[]
    for a in db.scalars(stmt.order_by(Application.match_score.desc().nullslast(),Application.created_at.desc())).all():
        c=db.get(User,a.candidate_id);j=db.get(Job,a.job_id);r=db.get(ResumeAnalysis,a.resume_analysis_id) if a.resume_analysis_id else None
        out.append({'id':a.id,'candidate':user_dict(c),'job':job_dict(j),'status':a.status,'match_score':a.match_score,'resume_skills':r.skills_found.split(', ') if r and r.skills_found else [],'created_at':a.created_at.isoformat()})
    return out

@router.patch('/recruiter/applications/{application_id}')
def update_application(application_id:int,data:StatusIn,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    allowed={'submitted','reviewing','shortlisted','interview','rejected','hired'}
    if data.status not in allowed: raise HTTPException(400,'Invalid application status')
    a=db.get(Application,application_id);j=db.get(Job,a.job_id) if a else None
    if not a or not j or j.recruiter_id!=user.id: raise HTTPException(404,'Application not found')
    a.status=data.status;a.recruiter_note=data.note;a.updated_at=datetime.utcnow();notify(db,a.candidate_id,'Application status updated',f'Your application for {j.title} is now {data.status}.');audit(db,user,'application.status_changed','application',a.id,data.status);db.commit();return {'message':'Application updated'}

@router.post('/recruiter/applications/{application_id}/interviews')
def schedule_interview(application_id:int,data:InterviewIn,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    a=db.get(Application,application_id);j=db.get(Job,a.job_id) if a else None
    if not a or not j or j.recruiter_id!=user.id: raise HTTPException(404,'Application not found')
    i=Interview(application_id=a.id,scheduled_at=data.scheduled_at,meeting_link=data.meeting_link,notes=data.notes);a.status='interview'
    db.add(i);notify(db,a.candidate_id,'Interview scheduled',f'Interview for {j.title} scheduled at {data.scheduled_at.isoformat()}');audit(db,user,'interview.scheduled','interview',i.id);db.commit();return {'message':'Interview scheduled','id':i.id}

@router.get('/notifications')
def notifications(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return [{'id':n.id,'title':n.title,'message':n.message,'is_read':n.is_read,'created_at':n.created_at.isoformat()} for n in db.scalars(select(Notification).where(Notification.user_id==user.id).order_by(Notification.created_at.desc()).limit(100)).all()]
@router.post('/notifications/{notification_id}/read')
def mark_notification(notification_id:int,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    n=db.get(Notification,notification_id)
    if not n or n.user_id!=user.id: raise HTTPException(404,'Notification not found')
    n.is_read=True;db.commit();return {'message':'Marked as read'}

@router.get('/analytics/recruiter')
def recruiter_analytics(db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    jobs=db.scalars(select(Job).where(Job.recruiter_id==user.id)).all();ids=[j.id for j in jobs]
    apps=db.scalars(select(Application).where(Application.job_id.in_(ids))).all() if ids else []
    return {'total_jobs':len(jobs),'active_jobs':sum(j.is_active for j in jobs),'total_applications':len(apps),'shortlisted':sum(a.status=='shortlisted' for a in apps),'interviews':sum(a.status=='interview' for a in apps),'hired':sum(a.status=='hired' for a in apps),'status_breakdown':{s:sum(a.status==s for a in apps) for s in ['submitted','reviewing','shortlisted','interview','rejected','hired']}}

@router.get('/admin/overview')
def admin_overview(db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    return {'users':db.scalar(select(func.count(User.id))) or 0,'candidates':db.scalar(select(func.count(User.id)).where(User.role=='candidate')) or 0,'recruiters':db.scalar(select(func.count(User.id)).where(User.role=='recruiter')) or 0,'jobs':db.scalar(select(func.count(Job.id))) or 0,'applications':db.scalar(select(func.count(Application.id))) or 0,'pending_recruiters':db.scalar(select(func.count(RecruiterProfile.id)).where(RecruiterProfile.verification_status=='pending')) or 0}
@router.get('/admin/users')
def admin_users(db:Session=Depends(get_db),user:User=Depends(require_role('admin'))): return [user_dict(u) for u in db.scalars(select(User).order_by(User.created_at.desc())).all()]
@router.patch('/admin/users/{user_id}/active')
def admin_user_active(user_id:int,active:bool,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    target=db.get(User,user_id)
    if not target: raise HTTPException(404,'User not found')
    target.is_active=active;audit(db,user,'admin.user_active_changed','user',target.id,str(active));db.commit();return {'message':'User updated'}
@router.get('/admin/recruiters/pending')
def pending_recruiters(db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    rows=db.scalars(select(RecruiterProfile).where(RecruiterProfile.verification_status=='pending')).all()
    return [{'user':user_dict(db.get(User,p.user_id)),'company_name':p.company_name,'website':p.website,'industry':p.industry} for p in rows]
@router.patch('/admin/recruiters/{user_id}/verify')
def verify_recruiter(user_id:int,approved:bool,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    p=db.scalar(select(RecruiterProfile).where(RecruiterProfile.user_id==user_id))
    if not p: raise HTTPException(404,'Recruiter profile not found')
    p.verification_status='verified' if approved else 'rejected';u=db.get(User,user_id);u.is_verified=approved;notify(db,user_id,'Recruiter verification',f'Your company verification was {p.verification_status}.');audit(db,user,'admin.recruiter_verification','recruiter',user_id,p.verification_status);db.commit();return {'message':p.verification_status}
@router.get('/admin/jobs')
def admin_jobs(db:Session=Depends(get_db),user:User=Depends(require_role('admin'))): return [job_dict(j) for j in db.scalars(select(Job).order_by(Job.created_at.desc())).all()]
@router.patch('/admin/jobs/{job_id}/moderate')
def moderate_job(job_id:int,approved:bool,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    j=db.get(Job,job_id)
    if not j: raise HTTPException(404,'Job not found')
    j.moderation_status='approved' if approved else 'rejected';j.is_active=approved;audit(db,user,'admin.job_moderated','job',job_id,j.moderation_status);db.commit();return {'message':j.moderation_status}
@router.get('/admin/audit-logs')
def audit_logs(db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    return [{'id':a.id,'actor_id':a.actor_id,'action':a.action,'entity_type':a.entity_type,'entity_id':a.entity_id,'details':a.details,'created_at':a.created_at.isoformat()} for a in db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(500)).all()]

@router.get('/health/summary')
def health_summary(): return {'status':'ok','modules':['auth','profiles','jobs','applications','resume-ai','recommendations','skill-gap','interviews','notifications','analytics','admin']}

@router.post('/interviews/evaluate')
def evaluate_mock_answer(data:AnswerIn,user:User=Depends(require_role('candidate'))):
    return evaluate_answer(data.question,data.answer)

@router.get('/reports/recruiter.csv')
def recruiter_report(db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    jobs=db.scalars(select(Job).where(Job.recruiter_id==user.id)).all();ids=[j.id for j in jobs]
    apps=db.scalars(select(Application).where(Application.job_id.in_(ids))).all() if ids else []
    stream=io.StringIO();writer=csv.writer(stream);writer.writerow(['Application ID','Candidate ID','Job ID','Job title','Status','Match score','Applied at'])
    for a in apps:
        j=db.get(Job,a.job_id);writer.writerow([a.id,a.candidate_id,a.job_id,j.title if j else '',a.status,a.match_score,a.created_at.isoformat()])
    stream.seek(0);return StreamingResponse(iter([stream.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=hiresense_hiring_report.csv'})

@router.post('/recruiter/applications/compare')
def compare_applicants(data:CompareIn,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    result=[]
    for aid in data.application_ids:
        a=db.get(Application,aid);j=db.get(Job,a.job_id) if a else None
        if not a or not j or j.recruiter_id!=user.id: raise HTTPException(404,'One or more applications were not found for your account')
        c=db.get(User,a.candidate_id);r=db.get(ResumeAnalysis,a.resume_analysis_id) if a.resume_analysis_id else None
        result.append({'application_id':a.id,'candidate_name':c.name,'candidate_email':c.email,'job_title':j.title,'match_score':a.match_score,'status':a.status,'skills':r.skills_found.split(', ') if r and r.skills_found else []})
    return {'comparison':result,'note':'Comparison is based on extracted resume skills and job match estimates. Human review is required.'}

@router.get('/recruiter/applications/{application_id}/screening')
def recruiter_resume_screening(application_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('recruiter'))):
    a=db.get(Application,application_id);j=db.get(Job,a.job_id) if a else None
    if not a or not j or j.recruiter_id!=user.id: raise HTTPException(404,'Application not found')
    r=db.get(ResumeAnalysis,a.resume_analysis_id) if a.resume_analysis_id else None
    if not r: raise HTTPException(404,'Resume not attached to this application')
    analysis=analyze_resume(r.extracted_text,j.title+' '+j.description+' '+j.required_skills)
    return {'candidate_id':a.candidate_id,'job_title':j.title,'ats_score':r.ats_score,'match_score':a.match_score,**analysis}
