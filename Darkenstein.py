#!/usr/bin/env python3
"""Darkenstein 3D v1.0.0 — 32-language paid-edition patch. No license bypass."""
import argparse, hashlib, json, os, shutil, sys, tempfile
from pathlib import Path
from assets import Assets, verify, parse_xml, sha
from native import patch_native
from preferences import normalize_vanilla_preferences
from progress import Progress
from extended import extend_resources, extend_catalog, patch_native_32, LANGUAGES
HERE=Path(__file__).resolve().parent
MANIFEST=json.loads((HERE/'manifest.json').read_text(encoding='utf-8'))
DATA='Darkenstein3D_Data'
RES=DATA+'/resources.assets'
GM=DATA+'/globalgamemanagers'
DLL='GameAssembly.dll'
MD=DATA+'/il2cpp_data/Metadata/global-metadata.dat'
PACK={'French':'fr.json','German':'de.json'}
BACKUP='.darkenstein-multilingual-1.0.0-backup'

def check(ok,msg):
    if not ok: raise RuntimeError(msg)

def digest(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest() if hasattr(hashlib,'file_digest') else digest_310(f)

def digest_310(f):
    h=hashlib.sha256()
    while True:
        data=f.read(4*1024*1024)
        if not data: return h.hexdigest()
        h.update(data)

def staged(dest,writer,expected):
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd, name=tempfile.mkstemp(prefix='.'+dest.name+'.patch-',dir=dest.parent)
    os.close(fd); tmp=Path(name)
    try:
        writer(tmp)
        with tmp.open('rb+') as f: f.flush(); os.fsync(f.fileno())
        check(digest(tmp)==expected,f'Output verification failed: {dest.name}')
        os.replace(tmp,dest)
    finally:
        tmp.unlink(missing_ok=True)

def records():
    return {**MANIFEST['files'],**{DATA+'/'+k:v for k,v in MANIFEST['scenes'].items()}}

def preflight(game, progress):
    progress.show("checking",0,len(records())+1,0,20)
    check((game/MD).is_file() and digest(game/MD)==MANIFEST['metadata'],'Unsupported metadata build. No files were modified.')
    states={}
    progress.show("checking",1,len(records())+1,0,20)
    for i,(rel,rec) in enumerate(records().items(),2):
        p=game/rel; check(p.is_file(),f'Missing file: {rel}')
        current=digest(p); backup=game/BACKUP/rel
        check(current in (rec['original'],rec['patched'],rec.get('skip'),*rec.get('legacy',[])),f'Unknown file version: {rel}. No files were modified.')
        if backup.exists(): check(backup.is_file() and digest(backup)==rec['original'],f'Invalid backup: {rel}')
        if current!=rec['original']:
            check(backup.is_file(),f'Original backup missing: {rel}')
        states[rel]=current
        progress.show("checking",i,len(records())+1,0,20)
    return states

def build(game,states,progress):
    progress.show("preparing",0,4,20,40)
    def original(rel):
        rec=records()[rel]
        return (game/rel if states[rel]==rec['original'] else game/BACKUP/rel).read_bytes()
    original_res=original(RES); original_dll=original(DLL); md=(game/MD).read_bytes()
    res,ids=extend_resources(original_res,HERE/'translations')
    progress.show("preparing",1,4,20,40)
    targets={RES:res,GM:extend_catalog(original(GM),ids)}
    progress.show("preparing",2,4,20,40)
    targets[DLL]=patch_native_32(original_dll,md)
    progress.show("preparing",3,4,20,40)
    for rel,data in targets.items(): check(sha(data)==records()[rel]['patched'],f'Unexpected rebuilt file: {rel}')
    result={(rel,records()[rel]['patched']):data for rel,data in targets.items()}
    # The previous paid-edition v1.0.0 hashes are accepted for seamless upgrade and rollback.
    legacy={}
    if states[RES] in records()[RES].get('legacy',[]):
        a=Assets(original_res); replacements={}
        for name,file in PACK.items():
            mapping=json.loads((HERE/'translations'/file).read_text(encoding='utf-8')); verify(a.source,mapping); replacements[name]=a.xml(mapping)
        legacy[RES]=a.rebuild(replacements)
    if states[DLL] in records()[DLL].get('legacy',[]): legacy[DLL]=patch_native(original_dll,md)
    for rel,data in legacy.items():
        h=sha(data); check(h in records()[rel]['legacy'],f'Unexpected legacy output: {rel}')
        result[(rel,h)]=data
    for rel,rec in records().items():
        if 'skip' not in rec: continue
        for base in [targets[rel] if rel in targets else original(rel)]+([legacy[rel]] if rel in legacy else []):
            data=bytearray(base)
            for off,old,new in rec['skip_edits']:
                before=bytes.fromhex(old); after=bytes.fromhex(new)
                check(data[off:off+len(before)]==before,f'Unexpected skip intro bytes: {rel}:{off}')
                data[off:off+len(before)]=after
            h=sha(data);check(h in (rec['skip'],*rec.get('legacy',[])),f'Unexpected skip intro output: {rel}')
            result[(rel,h)]=bytes(data)
    progress.show("preparing",4,4,20,40)
    return result

def backup_files(game,states,progress):
    needed=[(rel,r) for rel,r in records().items() if (r['original']!=r['patched'] or 'skip' in r) and not (game/BACKUP/rel).exists()]
    need=sum(r['size'] for _,r in needed)+max((r['size'] for r in records().values()),default=0)+128*1024*1024
    check(shutil.disk_usage(game).free>=need,f'Insufficient disk space: {need} bytes required for safe backup and staging.')
    progress.show("backing_up",0,len(needed),40,65)
    for i,(rel,r) in enumerate(needed,1):
        check(states[rel]==r['original'],f'Cannot back up non-original file: {rel}')
        source=game/rel; dest=game/BACKUP/rel
        staged(dest,lambda p: shutil.copyfile(source,p),r['original'])
        progress.show("backing_up",i,len(needed),40,65)

def write_state(game,rel,rec,desired,targets):
    p=game/rel; orig=game/BACKUP/rel
    if desired==rec['original']:
        staged(p,lambda t:shutil.copyfile(orig,t),desired); return
    if (rel,desired) in targets:
        staged(p,lambda t:t.write_bytes(targets[(rel,desired)]),desired); return
    def writer(t):
        shutil.copyfile(orig,t)
        with t.open('r+b') as f:
            for off,old,new in rec['edits']:
                before=bytes.fromhex(old); after=bytes.fromhex(new)
                f.seek(off); check(f.read(len(before))==before,f'Unexpected scene bytes: {rel}:{off}')
                f.seek(off); f.write(after)
    staged(p,writer,desired)

def apply(game,restore=False,check_only=False,skip_intro=False,progress=None):
    progress=progress or Progress()
    game=game.resolve(); states=preflight(game,progress); targets=build(game,states,progress)
    if check_only:
        progress.show("checking",1,1,40,100); return
    if not restore: backup_files(game,states,progress)
    def desired_state(rec): return rec['original'] if restore else rec.get('skip',rec['patched']) if skip_intro else rec['patched']
    pending=[(rel,rec,desired_state(rec)) for rel,rec in records().items() if states[rel]!=desired_state(rec)]
    completed=[]
    stage="restoring" if restore else "applying"
    start=40 if restore else 65
    progress.show(stage,0,len(pending),start,95)
    try:
        for i,(rel,rec,desired) in enumerate(pending,1):
            check(digest(game/rel)==states[rel],f'File changed during operation: {rel}')
            write_state(game,rel,rec,desired,targets); completed.append((rel,rec))
            progress.show(stage,i,len(pending),start,95)
        if restore:
            progress.show("preferences",0,1,95,100)
            normalize_vanilla_preferences(game/BACKUP)
            progress.show("preferences",1,1,95,100)
        else:
            progress.show(stage,len(pending),len(pending),95,100)
    except BaseException:
        errors=[]
        for rel,rec in reversed(completed):
            try: write_state(game,rel,rec,states[rel],targets)
            except BaseException as e: errors.append(f'{rel}: {e}')
        if errors: print('Rollback requires manual recovery: '+'; '.join(errors),file=sys.stderr)
        raise

def main():
    p=argparse.ArgumentParser(description='Darkenstein 3D — v1.0.0 (32 languages)')
    p.add_argument('--game',type=Path,required=True); p.add_argument('--restore',action='store_true'); p.add_argument('--check',action='store_true'); p.add_argument('--quiet',action='store_true'); p.add_argument('--skip-intro',action='store_true'); p.add_argument('--progress',action='store_true'); p.add_argument('--ui-lang',default='en'); args=p.parse_args()
    apply(args.game,args.restore,args.check,args.skip_intro,Progress(args.ui_lang,args.progress))
    if not args.quiet: print('Original files restored.' if args.restore else 'Build verified.' if args.check else 'Patch installed.')
if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e: print(f'Error: {e}',file=sys.stderr); sys.exit(1)
