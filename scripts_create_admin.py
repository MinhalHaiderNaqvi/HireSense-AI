import getpass
from app.db.session import Base, engine, SessionLocal
from app.models import User
from app.core.security import hash_password
Base.metadata.create_all(bind=engine)
db=SessionLocal()
try:
    email=input('Admin email: ').strip().lower()
    name=input('Admin name: ').strip() or 'HireSense Administrator'
    password=getpass.getpass('Admin password (minimum 12 characters): ')
    if len(password)<12: raise SystemExit('Password must be at least 12 characters.')
    existing=db.query(User).filter(User.email==email).first()
    if existing:
        existing.role='admin';existing.is_active=True;existing.is_verified=True;existing.hashed_password=hash_password(password)
    else:
        db.add(User(name=name,email=email,hashed_password=hash_password(password),role='admin',is_active=True,is_verified=True))
    db.commit();print('Admin account created/updated successfully.')
finally: db.close()
