"""Exploratory multi-feature screening of static churn labels, reproducible."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

ROOT=Path(__file__).resolve().parents[2]
d=pd.read_csv(ROOT/'data/raw/Bank Customer Churn Prediction.csv')
# These categories are analytic groupings, not verified temporal events.
groupings={
    'products':d.products_number.astype(str),
    'member_flag':d.active_member.astype(str),
    'country':d.country,
    'card':d.credit_card.astype(str),
    'gender':d.gender,
    'age_band':pd.cut(d.age,[0,29,39,49,59,120],labels=['<30','30-39','40-49','50-59','60+']),
    'tenure':pd.cut(d.tenure,[-1,2,5,10],labels=['0-2','3-5','6-10']),
    'balance_zero':d.balance.eq(0).map({True:'zero',False:'positive'}),
    'credit_score_band':pd.cut(d.credit_score,[0,579,669,739,850],labels=['<=579','580-669','670-739','740+']),
    'salary_quartile':pd.qcut(d.estimated_salary,4,labels=['Q1','Q2','Q3','Q4']),
}
tests=[]; profiles=[]
for name,groups in groupings.items():
    tab=pd.crosstab(groups,d.churn)
    stat,p,df,expected=chi2_contingency(tab,correction=False)
    tests.append({'feature':name,'chi2':stat,'df':df,'p':p,'cramers_v':np.sqrt(stat/len(d)),
                  'minimum_expected':expected.min()})
    for label,g in d.groupby(groups,observed=True):
        profiles.append({'feature':name,'category':str(label),'n':len(g),'churned':int(g.churn.sum()),
                         'rate':g.churn.mean(),'share_all_churn':g.churn.sum()/d.churn.sum()})
pvals=[x['p'] for x in tests]
order=np.argsort(pvals); ranked=np.asarray(pvals)[order]; m=len(pvals)
corrected=np.minimum.accumulate((ranked*m/np.arange(1,m+1))[::-1])[::-1]
adj=np.empty(m);adj[order]=np.minimum(corrected,1.0);reject=adj<=.05
for row,q,r in zip(tests,adj,reject):row['fdr_bh_p']=q;row['fdr_significant']=bool(r)
out=ROOT/'reports/pitch/NOVA_eda_screening_results.json'
out.write_text(json.dumps({'n':len(d),'exploratory':True,'caution':'groupings were chosen after data review; BH corrects these ten tests only; no causation',
                           'tests':tests,'profiles':profiles},indent=2,default=float),encoding='utf8')
print(pd.DataFrame(tests).sort_values('fdr_bh_p').to_string(index=False))
print(pd.DataFrame(profiles).query("feature in ['credit_score_band','salary_quartile','tenure']").to_string(index=False))
