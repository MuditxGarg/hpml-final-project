"""Lightweight serial Slurm coordinator for one explicitly authorized finite series."""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import time

ACTIVE={'PENDING','RUNNING','COMPLETING','CONFIGURING','SUSPENDED','RESIZING','REQUEUED'}

def can_submit(jobs,used):return len(jobs)<3 and used+7200<=21600

def successful(row):return row['State']=='COMPLETED' and row['ExitCode']=='0:0'

def save(path,data):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2)+'\n');temp.replace(path)

def account(job):
    output=subprocess.check_output(['sacct','-j',str(job),'--format=JobID,State,ElapsedRaw,AllocTRES,ExitCode','-P'],text=True)
    rows=output.strip().splitlines()
    for line in rows[1:]:
        row=dict(zip(rows[0].split('|'),line.split('|')))
        if row['JobID']==str(job):return row
    return None

def main(root):
    from deadline_series import next_branch
    path=root/'series-state.json'
    with (root/'.coordinator.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if path.exists():raise RuntimeError('Series already launched; inspect state, never resubmit automatically')
        state=dict(status='starting',jobs=[],allocated_seconds=0,max_gpu_seconds=21600,max_jobs=3,started=time.time())
        save(path,state)
        decisions=[];deadline=time.time()+36*3600
        try:
            for stage in [1,2,3]:
                if not can_submit(state['jobs'],state['allocated_seconds']):
                    state['status']='stopped_budget';break
                mode='standard' if stage<3 else next_branch(decisions)
                raw=subprocess.check_output(['sbatch','--parsable',str(root/'run_deadline_series.sbatch'),str(stage),mode],cwd=root,text=True).strip()
                job=int(raw.split(';')[0])
                entry=dict(stage=stage,mode=mode,job_id=job,status='submitted')
                state['jobs'].append(entry);state['status']='waiting';save(path,state)
                print('SUBMITTED',job,'stage',stage,mode,flush=True)
                while time.time()<deadline:
                    row=account(job)
                    if row is not None and row['State'].split('+')[0] not in ACTIVE and row['State']!='':break
                    time.sleep(30)
                else:
                    state['status']='coordinator_wait_limit';break
                entry.update(accounting=row,elapsed_s=int(row['ElapsedRaw']),status=row['State'])
                state['allocated_seconds']+=entry['elapsed_s'];save(path,state)
                if not successful(row):state['status']='stopped_job_failure';break
                decision=json.loads((root/f'results/job-{job}/collection/decision.json').read_text())
                entry['decision']=decision;decisions.append(decision);save(path,state)
                if not decision.get('continue_series'):
                    state['status']='stopped_invalid_regime_or_incomplete';break
            else:state['status']='complete'
        except Exception as exc:
            state.update(status='coordinator_error',error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            state['updated']=time.time();save(path,state)
            print('SERIES_STATUS',state['status'],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();main(a.root.resolve())
