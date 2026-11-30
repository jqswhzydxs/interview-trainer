"""Explicit input-only FSRS experiments. No database/online strategy flags."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.review.offline_report import freeze, compare, write


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    baseline=sub.add_parser('freeze')
    baseline.add_argument('--legacy-backup',type=Path,required=True)
    baseline.add_argument('--rating-dataset',type=Path,required=True)
    baseline.add_argument('--fixed-profile',choices=['legacy-fixed-v1'],default='legacy-fixed-v1')
    baseline.add_argument('--shadow-mapping',choices=['fixed-rating-shadow-v1'],default='fixed-rating-shadow-v1')
    baseline.add_argument('--as-of',required=True)
    baseline.add_argument('--window-start',required=True)
    baseline.add_argument('--window-days',type=int,default=30)
    baseline.add_argument('--output',type=Path,required=True)
    candidate=sub.add_parser('compare')
    candidate.add_argument('--baseline',type=Path,required=True)
    candidate.add_argument('--config',type=Path,required=True)
    candidate.add_argument('--warmup',type=int,default=2)
    candidate.add_argument('--repeats',type=int,default=10)
    candidate.add_argument('--order',choices=['alternating'],default='alternating')
    candidate.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    started=datetime.now(timezone.utc).isoformat(); t0=time.perf_counter()
    try:
        if args.action=='freeze':
            result=freeze(args.legacy_backup,args.rating_dataset,args.as_of,args.window_start,args.window_days,args.output)
        else:
            result=compare(args.baseline,args.config,args.output,args.warmup,args.repeats)
        print(json.dumps(dict(status='ok',action=args.action,output=str(args.output),snapshot_hash=result['snapshot_hash'])))
        return 0
    except (ValueError,OSError,KeyError,TypeError) as error:
        print(type(error).__name__+': '+str(error),file=sys.stderr)
        return 1
    finally:
        # Launcher owns command/stdout/stderr capture; CLI never modifies an existing bundle.
        print(json.dumps(dict(started_at=started,wall_seconds=time.perf_counter()-t0)),file=sys.stderr)


if __name__=='__main__':
    sys.exit(main())
