"""Atlas entry point for Windows launchers and the local Codex status command."""
import sys, argparse, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import monitor,atlas
from history import collect

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    action=parser.add_mutually_exclusive_group(required=True)
    for option in ['open','start','stop','login','report','background','snapshot','health']:
        action.add_argument('--'+option,action='store_true')
    parser.add_argument('--hours',type=float,default=24)
    parser.add_argument('--folders',action='store_true')
    parser.add_argument('--project')
    args=parser.parse_args()
    paused=monitor.STATE/'paused'
    if args.login and paused.exists():
        raise SystemExit(0)
    if args.report:
        if not 0<args.hours<=87600:parser.error('Hours must be positive and at most 87600.')
        data=collect()
        if args.project:
            data['sessions']=[s for s in data['sessions'] if s['project'].casefold()==args.project.casefold()]
            if not data['sessions']:parser.error('No matching folder in the index.')
            ids={s['id'] for s in data['sessions']}
            data['links']=[l for l in data['links'] if l['sender'] in ids or l['receiver'] in ids]
        print(json.dumps(monitor.metrics(data,args.hours,args.folders),ensure_ascii=False,indent=2))
    elif args.health:print('Running' if monitor.current() else 'Stopped')
    elif args.background:atlas.serve()
    elif args.snapshot:atlas.snapshot()
    elif args.stop:
        monitor.STATE.mkdir(parents=True,exist_ok=True)
        paused.touch()
        monitor.stop()
        if sys.platform=='win32':
            import mobile_access
            mobile_access.stop()
    else:
        if not args.login:
            paused.unlink(missing_ok=True)
        monitor.launch(args.open)
        if sys.platform=='win32':
            import mobile_access
            mobile_access.start()
