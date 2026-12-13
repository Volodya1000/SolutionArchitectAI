"""Read saved outcomes only. Mechanical evidence checks do not grade model semantics."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


def audit(record):
    run=record['run']
    fragments={item['fragment_id']:item for item in record['parsed']['fragments']}
    invalid=[]
    rows=[]
    pins=0
    for ordinal,item in enumerate(run['requirements'],1):
        for source in item['sources']:
            pins+=1
            fragment=fragments.get(source['fragment_id'])
            valid=(source['file_id']==record['version']['file_id'] and source['version_id']==record['version']['version_id'] and source['sha256']==record['sha256'] and source['status']=='verified' and fragment is not None and source['locator']==fragment['locator'] and bool(source['quote']) and source['quote'] in fragment['text'])
            if not valid: invalid.append({'requirement_id':item['id'],'source':source})
        exact=item['original_text']==item['normalized_text']=='\n'.join(s['quote'] for s in item['sources'])
        rows.append({'ordinal':ordinal,'id':item['id'],'category':item['category'],'verbatim_own_sources':exact,'text':item['normalized_text'],'sources':item['sources']})
    stages=defaultdict(lambda:{'calls':0,'input_tokens':0,'output_tokens':0,'missing_usage_calls':0,'transport_seconds':0,'pacing_seconds':0,'errors':Counter()})
    for event in record['trace']:
        stage=stages[event['schema']]
        stage['calls']+=1
        stage['input_tokens']+=event.get('input_tokens') or 0
        stage['output_tokens']+=event.get('output_tokens') or 0
        stage['missing_usage_calls']+=int(event.get('input_tokens') is None or event.get('output_tokens') is None)
        stage['transport_seconds']+=event['seconds']
        stage['pacing_seconds']+=event.get('pacing_seconds',0)
        if event.get('error_type'):stage['errors'][event.get('reason','unknown')]+=1
    return {'label':record['label'],'input_sha256':record['sha256'],'run_id':record['run_id'],'status':run['status'],'error_code':run['error_code'],'wall_seconds':record['seconds'],'requests':run['requests'],'trace_calls':len(record['trace']),'network_failures':run['network_failures'],'corrections':run['corrections'],'coverage':run['coverage'],'requirements':len(rows),'source_pins':pins,'invalid_source_pins':invalid,'non_verbatim_rows':[row['id'] for row in rows if not row['verbatim_own_sources']],'questions':record['clarifications']['questions'],'stages':dict(stages),'rows':rows}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records',type=Path,nargs='+')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    results=[]
    for path in args.records:
        data=path.read_bytes()
        record=json.loads(data)
        if 'run' not in record:raise RuntimeError(f'Analysis is not terminal: {path}')
        result=audit(record)
        result.update(artifact=str(path),artifact_sha256=hashlib.sha256(data).hexdigest())
        results.append(result)
    args.output.write_text(json.dumps({'method':'Saved outcomes only; exact identity/locator/substring and verbatim own-row checks. Token usage is provider-reported where available. Missing usage is unknown. No semantic acceptance or speedup follows from mechanical coverage or early termination.','runs':results},ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':main()
