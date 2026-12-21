"""Exploratory, reproducible robustness analysis of the static churn extract."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[2]
df = pd.read_csv(ROOT / 'data/raw/Bank Customer Churn Prediction.csv')
df['one_inactive'] = (df.products_number.eq(1) & df.active_member.eq(0)).astype(int)
df['multi_product'] = df.products_number.ge(3).astype(int)
df['zero_balance'] = df.balance.eq(0).astype(int)

def interval(success, total):
    z=1.959963984540054; p=success/total; den=1+z*z/total
    center=(p+z*z/(2*total))/den
    half=z*np.sqrt(p*(1-p)/total+z*z/(4*total*total))/den
    return [float(center-half),float(center+half)]

def result(data):
    rows=[]
    for key,grp in data.groupby('one_inactive'):
        n=len(grp); k=int(grp.churn.sum())
        rows.append({'group':int(key),'n':n,'churned':k,'rate':k/n,'wilson95':interval(k,n)})
    table=pd.crosstab(data.one_inactive,data.churn).reindex(index=[0,1],columns=[0,1],fill_value=0)
    statistic,p,_,_=chi2_contingency(table,correction=False)
    return {'groups':rows,'gap_pp':100*(rows[1]['rate']-rows[0]['rate']), 'chi2':float(statistic),'p':float(p)}

# This split is for sensitivity only: full-cohort EDA preceded it; it is not a new holdout.
train,check=train_test_split(df,test_size=.30,random_state=20261221,stratify=df.churn)
results={'provenance':'static original data; exploratory subgroup selected after full data inspection; no causal claim',
         'cohort_rule':'products_number == 1 and active_member == 0',
         'all':result(df),'sensitivity_70pct':result(train),'sensitivity_30pct':result(check),
         'exclude_germany':result(df[df.country.ne('Germany')]),
         'only_one_two_products':result(df[df.products_number.isin([1,2])]),
         'no_zero_balance':result(df[df.balance.gt(0)])}
out=ROOT/'reports/pitch/NOVA_sensitivity_results.json'
out.write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding='utf8')
print(json.dumps(results,indent=2,ensure_ascii=False))
