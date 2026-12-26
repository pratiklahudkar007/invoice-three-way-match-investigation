"""Deterministic invoice triage. Monetary values are integer cents; all data fictional."""
from collections import defaultdict
from dataclasses import dataclass,asdict
import random,re,statistics

@dataclass(frozen=True)
class PO:
    po_id:str
    supplier:str
    item:str
    qty:int
    unit_cents:int
    received:int

@dataclass(frozen=True)
class Invoice:
    invoice_id:str
    po_id:str
    supplier:str
    reference:str
    qty:int
    unit_cents:int
    day:int
    label:str  # Synthetic evaluation only, never accessed by detection.

def fixture(seed=2712,n=450):
    rng=random.Random(seed);pos=[];invoices=[]
    modes=['clean']*14+['split']*5+['duplicate','price','receipt','supplier','overorder','unknown']
    for i in range(n):
        pid=f'PO-{i+1:05}'; vendor=f'V-{rng.randrange(1,36):03}'
        qty=rng.randint(10,90); price=rng.randint(500,25000)
        mode=rng.choice(modes); received=qty if mode!='receipt' else qty-rng.randint(1,qty-1)
        pos.append(PO(pid,vendor,f'ITEM-{rng.randrange(1,21):02}',qty,price,received))
        ref=f'INV{i+1:06}'; day=rng.randint(1,45)
        def add(q,p,v,r,lab,po=pid,d=day):
            invoices.append(Invoice(f'CASE-{len(invoices)+1:05}',po,v,r,q,p,d,lab))
        if mode=='split':
            cut=rng.randint(1,qty-1)
            add(cut,price,vendor,ref+'A','clean')
            add(qty-cut,price,vendor,ref+'B','clean',d=day+2)
        elif mode=='duplicate':
            add(qty,price,vendor,ref,'clean')
            add(qty,price,vendor,ref[:3]+'-'+ref[3:],'duplicate',d=day+1)
        elif mode=='price': add(qty,price+rng.randint(100,800),vendor,ref,mode)
        elif mode=='receipt': add(qty,price,vendor,ref,mode)
        elif mode=='supplier': add(qty,price,'V-999',ref,mode)
        elif mode=='overorder': add(qty+rng.randint(1,15),price,vendor,ref,mode)
        elif mode=='unknown': add(qty,price,vendor,ref,mode,po='MISSING-'+pid)
        else: add(qty,price,vendor,ref,'clean')
    return pos,invoices

def normalized(ref):
    return re.sub(r'[^A-Z0-9]','',ref.upper())

def evaluate(pos,invoices,price_tolerance_bps=100):
    if not 0<=price_tolerance_bps<=500: raise ValueError('Tolerance 0–500 bps')
    lookup={p.po_id:p for p in pos}; seen={}; consumed=defaultdict(int); result=[]
    for x in sorted(invoices,key=lambda i:(i.day,i.invoice_id)):
        p=lookup.get(x.po_id); prior=consumed[x.po_id]; reasons=[]
        key=(x.supplier,normalized(x.reference))
        duplicate=seen.get(key)
        if duplicate: reasons.append('DUPLICATE_REFERENCE')
        else: seen[key]=x.invoice_id
        if p is None: reasons.append('UNKNOWN_PO')
        else:
            if x.supplier!=p.supplier: reasons.append('SUPPLIER_MISMATCH')
            if abs(x.unit_cents-p.unit_cents)*10000>p.unit_cents*price_tolerance_bps:
                reasons.append('UNIT_PRICE_VARIANCE')
            if prior+x.qty>p.qty: reasons.append('ORDER_QUANTITY_EXCEEDED')
            if prior+x.qty>p.received: reasons.append('RECEIPT_QUANTITY_EXCEEDED')
        # Conservative reserved volume only for clean cases: flags do not consume receipt.
        if not reasons: consumed[x.po_id]+=x.qty
        # Amount-only comparator uses unit price and quantity vs full PO; incorrect for split invoices.
        amount_only=p is None or abs(x.qty*x.unit_cents-p.qty*p.unit_cents)*10000>p.qty*p.unit_cents*price_tolerance_bps
        result.append(dict(invoice_id=x.invoice_id,po_id=x.po_id,supplier=x.supplier,reference=x.reference,
          quantity=x.qty,unit_cents=x.unit_cents,amount_cents=x.qty*x.unit_cents,day=x.day,
          reasons=reasons,prior_reserved=prior,receipt_qty=p.received if p else None,order_qty=p.qty if p else None,
          order_unit_cents=p.unit_cents if p else None,expected_supplier=p.supplier if p else None,
          duplicate_of=duplicate,amount_only=amount_only,priority='High' if any(r in reasons for r in ('DUPLICATE_REFERENCE','SUPPLIER_MISMATCH','UNKNOWN_PO')) else 'Review' if reasons else 'Clear'))
    return result

def benchmark(pos,invoices,tolerance=100):
    labels={i.invoice_id:i.label!='clean' for i in invoices}; rows=evaluate(pos,invoices,tolerance)
    def metrics(fn):
        tp=fp=tn=miss=0
        for r in rows:
            actual=labels[r['invoice_id']]; predicted=fn(r)
            tp+=actual and predicted; fp+=not actual and predicted
            tn+=not actual and not predicted; miss+=actual and not predicted
        return dict(tp=tp,fp=fp,tn=tn,fn=miss,precision=round(tp/max(1,tp+fp),4),recall=round(tp/max(1,tp+miss),4))
    return dict(orders=len(pos),invoices=len(rows),injected_positive=sum(labels.values()),
        flagged=sum(bool(r['reasons']) for r in rows),value_flagged_cents=sum(r['amount_cents'] for r in rows if r['reasons']),
        match=metrics(lambda r:bool(r['reasons'])),amount_only=metrics(lambda r:r['amount_only']),
        reason_counts={k:sum(k in r['reasons'] for r in rows) for k in sorted({k for r in rows for k in r['reasons']})},
        tolerance_bps=tolerance)
