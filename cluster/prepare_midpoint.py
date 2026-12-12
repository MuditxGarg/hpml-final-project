"""Freeze the independent midpoint allocation using the pre-outcome three-way cohort and traces."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil

from controller_study import read, write, sha, verify_bundle


def prepare(study):
    previous, root, out, bundle = (Path(study[k]) for k in ('previous_bundle','root','curated_output','bundle'))
    verify_bundle(previous)
    if bundle.exists():
        raise FileExistsError(bundle)
    bundle.mkdir(parents=True)
    for name in ('source','cluster','cohort'):
        shutil.copytree(previous/name,bundle/name)
    for name in ('prompts.json','background-prompts.json','lengths.json'):
        shutil.copy2(previous/name,bundle/name)
    layout = read(previous/'arrivals.json')
    s,m,c = [1,0], 'midpoint-cap', [0,0]
    orders = [[s,m,c],[m,c,s],[c,s,m]]
    orders += [list(reversed(v)) for v in orders]
    for block, order in zip(layout['blocks'].values(),orders,strict=True):
        block['order']=order
    write(bundle/'arrivals.json',layout)
    write(bundle/'policies.json',[dict(kind='mixture',name=m,shares={'1:0+cap@1536':1.})])
    shutil.copy2(out/'design.md',bundle/'design.md')
    protocol=read(previous/'protocol.json')
    protocol.update(design_sha256=sha(bundle/'design.md'),selection_alpha=.05/3)
    write(bundle/'protocol.json',protocol)
    study_parent = read(Path(study['parent_study']))
    parent_runtime = read(Path(study_parent['root'])/'attempt-1/execution.json')
    write(bundle/'provenance.json',dict(frozen_utc=datetime.now(timezone.utc).isoformat(),
          parent_bundle_sha256=sha(previous/'SHA256.json'),parent_target_comparisons_started=parent_runtime['comparison_started'],
          parent_stage=parent_runtime['stages'][-1]['name'],screen_sha256=sha(out.parent/'midpoint-screen.json'),
          cohort_sha256=sha(bundle/'cohort/plan.json'),source=layout['source']))
    shutil.copy2(Path(__file__),bundle/'cluster/prepare_midpoint.py')
    write(bundle/'SHA256.json',{str(p.relative_to(bundle)):sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()})
    verify_bundle(bundle)
    for p in bundle.rglob('*'):
        if p.is_file():
            p.chmod(0o444)
    for n in ('SHA256.json','protocol.json','provenance.json','policies.json'):
        shutil.copy2(bundle/n,out/n)
    write(out/'cell-orders.json',{k:v['order'] for k,v in layout['blocks'].items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    prepare(read(parser.parse_args().study))
