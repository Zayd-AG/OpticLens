"""Read-only SHA-256 audit of accepted artifacts and new Phase 6 run outputs."""
from __future__ import annotations

import hashlib
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

def sha(path: Path) -> str:
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        while block:=stream.read(1024*1024):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--outputs',type=Path,required=True)
    args=parser.parse_args()
    root=args.root.resolve()
    out=args.outputs.resolve()
    prior=json.loads((out/'PHASE5_ACCEPTANCE_MANIFEST.json').read_text())
    supplemental=json.loads((out/'PHASE6_SUPPLEMENTAL_INTEGRITY.json').read_text())
    checks={
      'phase3_4_evaluations':[(root/key,value) for key,value in prior['existing_evaluation_sha256'].items()],
      'screenshots':[(out/key,value) for key,value in prior['screenshots_sha256'].items()],
      'supplemental_phase5b':[(root/'data/phase6'/key,value) for key,value in supplemental['supplemental_artifact_sha256'].items()],
      'accepted_archive':[(out/'PHASE5_ACCEPTED_SOURCE.zip',supplemental['phase5_archive_sha256'])],
      'phase5b_final':[(root/'data/phase5b/fresh_evaluation_v2.json',supplemental['phase5b_final_sha256'])],
      'phase5b_development':[(root/'data/phase5b/fresh_evaluation.json',supplemental['phase5b_development_sha256'])]
    }
    result={'checked_at':datetime.now(timezone.utc).isoformat(),'accepted_checks':{},
            'new_phase6_artifacts':{},'phase6_documents':{}}
    for group,files in checks.items():
        rows=[]
        for path,expected in files:
            actual=sha(path) if path.exists() else None
            rows.append({'path':str(path),'expected':expected,'actual':actual,'match':actual==expected})
        result['accepted_checks'][group]={'count':len(rows),'mismatches':[r for r in rows if not r['match']]}
    for path in sorted((root/'data/phase6').rglob('*')):
        if not path.is_file() or path.suffix in ('.db-wal','.db-shm'):
            continue
        result['new_phase6_artifacts'][str(path.relative_to(root))]=sha(path)
    for name in ('PHASE6_REPORT.md','PHASE6_BENCHMARK_FREEZE.md','PHASE6_PERFORMANCE_FREEZE.md','ENGINEERING_LOG.md','ARCHITECTURE.md','IMPLEMENTATION.md'):
        path=root/'docs'/name
        result['phase6_documents'][str(path.relative_to(root))]=sha(path)
    result['phase6_documents']['AGENTS.md']=sha(root/'AGENTS.md')
    result['phase6_documents']['README.md']=sha(root/'README.md')
    result['all_accepted_match']=all(not group['mismatches'] for group in result['accepted_checks'].values())
    destination=out/'PHASE6_INTEGRITY.json'
    destination.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'accepted_counts':{k:v['count'] for k,v in result['accepted_checks'].items()},
          'accepted_mismatches':{k:v['mismatches'] for k,v in result['accepted_checks'].items() if v['mismatches']},
          'phase6_artifact_count':len(result['new_phase6_artifacts'])},default=str))


if __name__=='__main__':
    main()
