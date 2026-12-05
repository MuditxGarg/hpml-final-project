# Cluster runs (Insomnia)

`cluster/latte_job.sbatch` runs one GPU session of a sustained calibration or a matched run on Columbia's Insomnia cluster. A matched run usually needs several sessions: each job either starts the run or resumes it at its next unfinished cell, using the cell-level resume described in [matched real-answer comparison](matched-real-answers.md#resuming-an-interrupted-run). The batch script installs the environment and starts the model server. `tcr_pipeline_full/tcr_pipeline/cluster_job.py` does the rest, and is tested against the fake server.

## Layout on the cluster

Everything lives in one scratch directory, `LATTE_ROOT` (for example `/insomnia001/depts/edu/users/<UNI>/latte`). Nothing is installed in the home directory.

| Path | Content |
|---|---|
| `wheelhouse/` | Linux Python 3.11 wheels for `cluster/requirements-offline.lock` (vLLM 0.32.0 built for CUDA 12.9, matching the node driver) plus `uv` |
| `model/` | Qwen3-1.7B files at revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e` |
| `repo/` | a clean checkout of this repository at the commit of the run |
| `inputs/` | the frozen plan, gold answers, prompts, calibration and policies |
| `args/NAME.args` | the task arguments of one run, one per line |
| `runs/NAME/` | the run or calibration directory |
| `sessions/job-ID/` | per job: `hardware.json` and `session.json`; `job-ID-server.log` is the server log |

## What one job does

1. Requests one A6000 explicitly (`--gres=gpu:A6000:1`), because the partition also holds L40, L40S, H100 and R6000 nodes, and a calibration is valid only on the GPU type it was measured on.
2. Builds a virtual environment on node-local `/tmp` from the wheelhouse only (`uv`, offline, `uv pip check`), so jobs never download packages and never put thousands of small files on the shared file system.
3. Places the model in a node-local Hugging Face cache, offline, and keeps compile caches on node-local disk.
4. Starts `vllm serve` on a free port with the same flags as the laptop server: BF16, `--max-model-len 5120`, `--gpu-memory-utilization 0.85`, prefix caching, `--max-num-seqs 128` and seed 20261104. `LATTE_KV_BYTES` pins the KV cache by bytes, and `LATTE_EXPECT_KV` makes the job refuse a server that reports another size.
5. Runs `cluster_job.py`, which:
   - waits for `/health`, and fails at once if the server process exits;
   - reads the KV cache size from the server log, and refuses to run when the GPU is not an RTX A6000 (`LATTE_EXPECT_GPU` changes the name);
   - writes `hardware.json` for the session: node, GPU and its UUID, driver, versions, server command, KV size and Slurm job id;
   - starts the task, or resumes it, with a deadline set to the job's end time minus 10 minutes, so no cell starts unless it can finish;
   - forwards SIGTERM to the harness, so a time limit or `scancel` is recorded as `interrupted` and the cell in progress is discarded on resume.
6. Stops the server and removes the node-local files.

A calibration is never resumed or overwritten. It runs in one job (about 30 minutes on the laptop). A matched run whose directory already holds a complete run is left untouched.

## Submitting

```sh
sbatch --export=ALL,LATTE_ROOT=$ROOT,LATTE_TASK=calibrate,LATTE_OUT=runs/calibration-a6000-seed1042,LATTE_ARGS_FILE=$ROOT/args/calibration.args \
  $ROOT/repo/cluster/latte_job.sbatch
sbatch --export=ALL,LATTE_ROOT=$ROOT,LATTE_TASK=matched,LATTE_OUT=runs/NAME,LATTE_ARGS_FILE=$ROOT/args/NAME.args,LATTE_EXPECT_KV=TOKENS \
  $ROOT/repo/cluster/latte_job.sbatch
```

Matched runs on the cluster add `--deadline-scope block` to their arguments, so a job never starts a block it cannot finish. A block split across two jobs runs on two servers, often on two nodes, and the cells before the split would have no control on their own server. Submit the next session of a run only after the previous one has ended (`--dependency=afterany:JOBID`), so two sessions never write the same run. Results are scored on the laptop after copying `runs/NAME` back.

## Cluster rules this follows

- No work on the login node beyond file copies and `sbatch`: installs and runs happen inside jobs.
- Account `edu`, partition `short`, QOS `free_short`: at most 12 hours per job and 2 GPUs per user. Requeue is disabled.
- Scratch storage is not backed up: copy every finished run back.

## Google Cloud VMs (A100, L4)

`cluster/gcp_vm_session.sh` is the startup script of a single-GPU spot VM. It follows the same flow as one Insomnia job and runs on every boot.

1. Read the run settings from the instance metadata (see the header of the script).
2. Check out the pinned commit and copy the inputs from the bucket.
3. Install the same lock once on the boot disk.
4. Download the model at the pinned revision and check its hashes.
5. Start vLLM with the KV cache pinned to 55,664 tokens.
6. Run `cluster_job.py`:
   - first the calibration;
   - then the matched run on the rates that this calibration selected (`latte-task calibrate+matched`).

**Code for the VM.** The repository is private, so a VM cannot clone it from GitHub without credentials. Pass the code as a git bundle in the run's bucket and set the metadata key `latte-repo-bundle` to its path. No token or key is stored on the VM. From a clean checkout that contains the commit of the run:

```sh
git bundle create repo.bundle HEAD main
gcloud storage cp repo.bundle gs://<bucket>/code/repo.bundle
```

Without the key the VM clones from GitHub. A VM whose disk already holds the pinned commit still restarts without either.

The VM copies `runs/` and `sessions/` to `gs://<bucket>/runs/<name>/` every 30 minutes and at the end. Then it powers itself off.

**Restarts (for example after a spot preemption stops the VM):**
- a complete calibration is kept;
- an unfinished one is renamed `*.unfinished-<time>` and repeated;
- the matched run resumes at its next unfinished cell.

No cell starts after `latte-end-epoch`. That time is set below the VM's maximum run duration, so the VM never bills past it.

`tests/test_gcp_vm_session.py` checks this control flow with local stand-ins for the metadata server, the GPU tools, gcloud and `cluster_job.py`.

## Limitations

- GPU nodes are shared with other jobs. Other jobs can use the CPUs, memory bandwidth and network of the same node, which the laptop runs did not have. The hardware record names the node of every session, and the power-state check compares every cell with the control of its own session.
- Each session builds a fresh environment and server, so a run spans several server processes. Resume handles this through segments with their own controls.
