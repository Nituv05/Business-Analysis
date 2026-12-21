"""Exploratory static-data cross-tabs; no temporal or causal interpretation."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

R=Path(__file__).resolve().parents[2]
d=pd.read_csv(R/'data/raw/Bank Customer Churn Prediction.csv')

def cross(cols):
    rows=[]
    for key,g in d.groupby(cols,dropna=False,sort=True):
        key=key if isinstance(key,tuple) else (key,)
        rows.append({**dict(zip(cols,[int(x) if isinstance(x,np.integer) else x for x in key])),
                     'n':len(g),'churn':int(g.churn.sum()),'rate':float(g.churn.mean())})
    return rows

def cmh(exposure, stratifier, exposed, comparison):
    tables=[]
    for _,g in d.groupby(stratifier):
        t=pd.crosstab(g[exposure],g.churn).reindex(index=[exposed,comparison],columns=[1,0],fill_value=0).to_numpy(dtype=float)
        tables.append(t)
    terms=[]; variances=[]; numerators=[];denominators=[]
    for t in tables:
        a,b,c,e=t.ravel(); n=a+b+c+e
        terms.append(a-(a+b)*(a+c)/n)
        variances.append((a+b)*(c+e)*(a+c)*(b+e)/(n*n*(n-1)))
        numerators.append(a*e/n);denominators.append(b*c/n)
    x=sum(terms)**2/sum(variances)
    return {'chi2':float(x),'df':1,'p':float(chi2.sf(x,1)),
            'pooled_odds_ratio':float(sum(numerators)/sum(denominators)),
            'strata':len(tables),'caveat':'exploratory; common-effect assumption not verified'}

def card_interaction():
    tables=[]
    for status in [0,1]:
        g=d[d.active_member.eq(status)]
        tables.append(pd.crosstab(g.credit_card,g.churn).reindex(index=[1,0],columns=[1,0],fill_value=0).to_numpy(dtype=float))
    odds=[]; variances=[]
    for t in tables:
        a,b,c,e=t.ravel()
        odds.append(a*e/(b*c));variances.append(sum(1/x for x in [a,b,c,e]))
    z=(np.log(odds[0])-np.log(odds[1]))/np.sqrt(sum(variances))
    return {'inactive_odds_ratio':float(odds[0]),'active_odds_ratio':float(odds[1]),
            'wald_z':float(z),'p_two_sided_unadjusted':float(2*norm.sf(abs(z))),
            'caveat':'exploratory comparison, selected after inspection; no multiplicity adjustment'}

result={'caveat':'observational static data, no timing or causal attribution; exploratory results',
        'country_product':cross(['country','products_number']),
        'country_member':cross(['country','active_member']),
        'card_member':cross(['credit_card','active_member']),
        'country_gender':cross(['country','gender']),
        'female_vs_male_by_country':cmh('gender','country','Female','Male'),
        'card_vs_no_card_by_member':cmh('credit_card','active_member',1,0),
        'card_by_member_interaction':card_interaction()}
out=R/'reports/pitch/NOVA_multidimensional_results.json'
out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False,indent=2))
