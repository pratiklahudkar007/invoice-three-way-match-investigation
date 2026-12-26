"""Local-only portfolio demo. No actual payments; reviewer decisions are illustrative."""
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime,timezone
import os,sqlite3
from fastapi import FastAPI,HTTPException,Query
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from typing import Literal
from engine import fixture,evaluate,benchmark

ROOT=Path(__file__).parent
def create_app(db_path=None):
    path=str(db_path or os.getenv('INVOICE_DB',str(ROOT/'reviews.sqlite3')))
    pos,invoices=fixture(); rows=evaluate(pos,invoices); by_id={r['invoice_id']:r for r in rows}
    app=FastAPI(title='Invoice Evidence Desk',version='1.0')
    @contextmanager
    def db():
        c=sqlite3.connect(path,timeout=10);c.row_factory=sqlite3.Row
        try:
            with c: yield c
        finally:c.close()
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS review (case_id TEXT PRIMARY KEY,status TEXT NOT NULL,version INTEGER NOT NULL,note TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY,case_id TEXT NOT NULL,version INTEGER NOT NULL, status TEXT NOT NULL,note TEXT NOT NULL,at TEXT NOT NULL)')
    class Decision(BaseModel):
        version:int=Field(ge=0)
        status:Literal['Needs evidence','Escalated','Resolved']
        note:str=Field(min_length=8,max_length=500)
    def combined(row,review):
        return {**row,'status':review['status'] if review else 'Open','version':review['version'] if review else 0,'note':review['note'] if review else ''}
    @app.get('/')
    def home(): return FileResponse(ROOT/'index.html')
    @app.get('/ui.js')
    def js(): return FileResponse(ROOT/'ui.js',media_type='text/javascript')
    @app.get('/style.css')
    def css(): return FileResponse(ROOT/'style.css',media_type='text/css')
    @app.get('/api/summary')
    def summary():
        with db() as c: reviews={r['case_id']:r['status'] for r in c.execute('SELECT * FROM review')}
        return {**benchmark(pos,invoices),'open':sum(bool(r['reasons']) and reviews.get(r['invoice_id'])!='Resolved' for r in rows),'reviewed':len(reviews)}
    @app.get('/api/queue')
    def queue(reason:str='',status:str='',q:str='',limit:int=Query(100,ge=1,le=200),offset:int=Query(0,ge=0)):
        with db() as c: reviews={r['case_id']:r for r in c.execute('SELECT * FROM review')}
        result=[combined(r,reviews.get(r['invoice_id'])) for r in rows if r['reasons']]
        result=[r for r in result if (not reason or reason in r['reasons']) and (not status or status==r['status']) and
          (not q or q.lower() in ' '.join(str(r[k]) for k in ('invoice_id','po_id','supplier','reference')).lower())]
        result.sort(key=lambda r:(r['priority']!='High',-r['amount_cents'],r['invoice_id']))
        return {'total':len(result),'rows':result[offset:offset+limit]}
    @app.get('/api/cases/{case_id}')
    def detail(case_id:str):
        r=by_id.get(case_id)
        if not r: raise HTTPException(404,'Unknown invoice')
        with db() as c:
            review=c.execute('SELECT * FROM review WHERE case_id=?',(case_id,)).fetchone()
            events=[dict(e) for e in c.execute('SELECT version,status,note,at FROM events WHERE case_id=? ORDER BY id',(case_id,))]
        return {**combined(r,review),'history':events}
    @app.post('/api/cases/{case_id}/decision')
    def decide(case_id:str,decision:Decision):
        r=by_id.get(case_id)
        if not r: raise HTTPException(404,'Unknown invoice')
        if not r['reasons']: raise HTTPException(422,'Only exceptions can be disposed')
        note=decision.note.strip()
        if len(note)<8: raise HTTPException(422,'Write a meaningful evidence note')
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            prior=c.execute('SELECT * FROM review WHERE case_id=?',(case_id,)).fetchone()
            version=prior['version'] if prior else 0
            if version!=decision.version: raise HTTPException(409,'Stale version; reload case')
            if prior and prior['status']=='Resolved': raise HTTPException(409,'Resolved case is closed')
            next_version=version+1
            c.execute('INSERT INTO review VALUES(?,?,?,?) ON CONFLICT(case_id) DO UPDATE SET status=excluded.status,version=excluded.version,note=excluded.note',(case_id,decision.status,next_version,note))
            c.execute('INSERT INTO events(case_id,version,status,note,at) VALUES(?,?,?,?,?)',(case_id,next_version,decision.status,note,datetime.now(timezone.utc).isoformat()))
        return detail(case_id)
    @app.get('/api/evaluation')
    def evaluation(tolerance_bps:int=Query(100,ge=0,le=500)):
        return benchmark(pos,invoices,tolerance_bps)
    return app
if __name__=='__main__':
    import uvicorn
    uvicorn.run(create_app(),host='127.0.0.1',port=8000)
