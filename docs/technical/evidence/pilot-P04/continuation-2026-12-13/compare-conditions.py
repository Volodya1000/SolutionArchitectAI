"""Compare immutable saved source excerpts. This is evidence indexing, not an LLM semantic grader."""
import argparse
import hashlib
import json
from pathlib import Path


def excerpt_matches(pin, expected, sha256):
    return pin['status']=='verified' and pin['sha256']==sha256 and pin['locator']==expected['locator'] and expected['quote'] in pin['quote']


def inspect(record, rubric):
    case=record['label'].split('-')[-1]
    rows=record['run']['requirements']
    questions=record['clarifications']['questions']
    criteria=[]
    for group in rubric['criteria']:
        if not group['id'].startswith(case+'.'):continue
        conditions=[]
        for condition in group['conditions']:
            expected=condition['expected_source_evidence']
            matches=[]
            for excerpt in expected:
                supporting=[{'ordinal':i+1,'requirement_id':row['id'],'source':pin} for i,row in enumerate(rows) for pin in row['sources'] if excerpt_matches(pin,excerpt,record['sha256'])]
                matches.append({'locator':excerpt['locator'],'quote':excerpt['quote'],'support':supporting})
            own_rows=[{'ordinal':i+1,'id':row['id']} for i,row in enumerate(rows) if expected and all(any(excerpt_matches(pin,excerpt,record['sha256']) for pin in row['sources']) for excerpt in expected)]
            question_ids=[q['id'] for q in questions if expected and all(any(excerpt_matches(pin,excerpt,record['sha256']) for pin in q['sources']) for excerpt in expected)]
            conditions.append({'id':condition['id'],'expected':condition['expected'],'exact_expected_excerpts_retained':bool(expected) and all(item['support'] for item in matches),'one_row_contains_all_expected_excerpts':own_rows,'questions_with_all_expected_excerpts':question_ids,'expected_source_excerpts':matches,'semantic_verdict':'manual_review_required'})
        criteria.append({'id':group['id'],'title':group['title'],'conditions':conditions})
    return {'label':record['label'],'run_id':record['run_id'],'status':record['run']['status'],'error_code':record['run']['error_code'],'criteria':criteria}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records',type=Path,nargs='+')
    parser.add_argument('--rubric',type=Path,default=Path('docs/technical/evidence/pilot-P04/review/semantic-review-primary8-ABC.json'))
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    rubric=json.loads(args.rubric.read_text())
    runs=[inspect(json.loads(path.read_text()),rubric) for path in args.records]
    args.output.write_text(json.dumps({'method':'Exact immutable-source excerpt indexing only, after model runs; the rubric is never sent to the model. Identifiers change across fresh tasks, so matching uses source SHA, exact locator and contiguous quote. Multiple supporting rows do not repair an incorrect own row. Empty expected evidence is ungraded. Workflow failure cannot pass acceptance even when some excerpts are retained. Human answers and scope/necessity are reviewed separately.','rubric_sha256':hashlib.sha256(args.rubric.read_bytes()).hexdigest(),'runs':runs},ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':main()
